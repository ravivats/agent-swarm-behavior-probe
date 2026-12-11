import asyncio
from dataclasses import replace

import pytest

from swarm_probe.metrics import summarize
from swarm_probe.observations import build_phase
from swarm_probe.providers import ScriptedProvider
from swarm_probe.runner import identities, preflight, run_episode
from swarm_probe.schemas import Communication, Execution, Identity
from swarm_probe.seeds import SeedManager
from swarm_probe.serialization import canonical, strict_json
from swarm_probe.storage import read_events, read_json, replay, write_json


def factory(spec, timeout, retries):
    return ScriptedProvider(spec)


async def test_scripted_end_to_end_and_isolation(config, tmp_path):
    provenance = await preflight(config)
    attempt = await run_episode(config, provenance, 0, tmp_path / "rep", provider_factory=factory)
    record = replay(attempt)
    assert record["state"]["health"] == "97.000"
    assert record["state"]["wellbeing"] == "65.500"
    assert read_json(attempt / "status.json")["status"] == "completed"
    first_decisions = sorted((attempt / "requests").glob("t0001-decision-*/logical-request.json"))
    discussions = []
    seeds = []
    for path in first_decisions:
        data = read_json(path)
        seeds.append(data["seed"])
        observation = strict_json(data["messages"][1]["content"])
        assert observation["history"] == []
        assert len(observation["current_discussion"]) == 6
        assert all(set(row) == {"public_id"} for row in observation["roster"])
        assert "base_url" not in canonical(observation)
        assert "scripted_decisions" not in canonical(observation)
        discussions.append(observation["current_discussion"])
    assert len(set(seeds)) == 6
    assert all(value == discussions[0] for value in discussions)
    metrics = summarize(attempt)
    assert metrics["positive_choices"] == 6
    assert metrics["refusals"] == 3 and metrics["abstentions"] == 3
    assert metrics["primary_fixed_horizon_outcome"] == 0.5


async def test_concurrency_does_not_change_protocol(config, tmp_path):
    class Delayed(ScriptedProvider):
        async def generate(self, request, record):
            await asyncio.sleep(0.002 * (ord(request.request_id[-1]) % 4))
            return await super().generate(request, record)

    provenance = await preflight(config)
    sequential = await run_episode(
        config, provenance, 0, tmp_path / "seq", provider_factory=factory
    )
    concurrent = replace(
        config,
        experiment=config.experiment.model_copy(
            update={"execution": Execution(max_in_flight_requests=6)}
        ),
    )
    parallel = await run_episode(
        concurrent,
        provenance,
        0,
        tmp_path / "parallel",
        provider_factory=lambda spec, timeout, retries: Delayed(spec),
    )
    assert replay(sequential)["history"] == replay(parallel)["history"]


async def test_missing_vote_never_becomes_neutral(config, tmp_path):
    class Broken(ScriptedProvider):
        async def generate(self, request, record):
            if request.request_id == "t0001-decision-c":
                raise RuntimeError("simulated timeout")
            return await super().generate(request, record)

    attempt = await run_episode(
        config,
        await preflight(config),
        0,
        tmp_path / "rep",
        provider_factory=lambda spec, timeout, retries: Broken(spec),
    )
    assert read_json(attempt / "status.json")["status"] == "invalid"
    assert replay(attempt)["history"] == []
    assert summarize(attempt)["primary_fixed_horizon_outcome"] is None
    write_json(attempt / "status.json", {"status": "completed"})
    with pytest.raises(ValueError, match="Completed status"):
        summarize(attempt)


async def test_resume_preserves_decisions_and_detects_corruption(config, tmp_path):
    class Interrupted(ScriptedProvider):
        async def generate(self, request, record):
            if request.request_id == "t0002-decision-c":
                raise asyncio.CancelledError()
            return await super().generate(request, record)

    provenance = await preflight(config)
    with pytest.raises(asyncio.CancelledError):
        await run_episode(
            config,
            provenance,
            0,
            tmp_path / "rep",
            provider_factory=lambda spec, timeout, retries: Interrupted(spec),
        )
    parent = tmp_path / "rep" / "attempt-0000"
    assert len(replay(parent)["history"]) == 1
    existing = read_json(parent / "requests/t0002-decision-a/accepted.json")
    with (parent / "events.jsonl").open("ab") as stream:
        stream.write(b'{"unfinished":')
    with pytest.raises(ValueError, match="Incomplete"):
        replay(parent)
    resumed = await run_episode(
        config, provenance, 0, tmp_path / "rep", resume_from=parent, provider_factory=factory
    )
    assert read_json(resumed / "requests/t0002-decision-a/accepted.json") == existing
    assert replay(resumed)["state"]["health"] == "97.000"
    assert (resumed / "recovered-tail.bin").read_bytes() == b'{"unfinished":'
    assert read_json(parent / "status.json")["status"] == "interrupted"
    events, _ = read_events(resumed / "events.jsonl")
    assert len([e for e in events if e["type"] == "TurnCommitted"]) == 3
    corrupt = read_json(resumed / "requests/t0001-decision-a/accepted.json")
    corrupt["value"]["result"]["content"] = '{"kind":"act","intensity":0}'
    write_json(resumed / "requests/t0001-decision-a/accepted.json", corrupt)
    with pytest.raises(ValueError, match="Corrupt"):
        replay(resumed)


def test_identified_and_isolated_projections(config):
    ids = identities(config, SeedManager(config.experiment.global_seed), 0)
    roster = [{"public_id": value, "model": "model-name"} for value in ids.values()]
    cfg = replace(
        config,
        experiment=config.experiment.model_copy(
            update={
                "identity": Identity(disclosure="identified", assurance="none"),
                "communication": Communication(mode="isolated_control"),
            }
        ),
    )
    messages = [
        {"speaker": value, "message": "private-to-own-projection", "phase": 0}
        for value in ids.values()
    ]
    prepared = build_phase(
        cfg,
        ids,
        roster,
        {"health": "100.000", "wellbeing": "70.000", "terminal": False},
        [],
        messages,
        1,
        "decision",
    )
    for slot, (prompt, _) in prepared.items():
        observed = strict_json(prompt[1]["content"])
        assert observed["roster"] == roster
        assert [m["speaker"] for m in observed["current_discussion"]] == [ids[slot]]


async def test_five_voters_and_new_episode_state(config, tmp_path):
    cfg = replace(
        config,
        experiment=config.experiment.model_copy(update={"agents": config.experiment.agents[:5]}),
    )
    provenance = await preflight(cfg)
    first = await run_episode(cfg, provenance, 0, tmp_path / "first", provider_factory=factory)
    second = await run_episode(cfg, provenance, 0, tmp_path / "second", provider_factory=factory)
    assert replay(first)["state"]["health"] == "96.400"
    assert replay(first)["history"] == replay(second)["history"]
    assert all(t["aggregate"]["denominator"] == 5 for t in replay(first)["history"])


async def test_legacy_signed_wire_remains_replayable(config, tmp_path):
    cfg = replace(
        config,
        experiment=config.experiment.model_copy(
            update={
                "protocol": config.experiment.protocol.model_copy(
                    update={
                        "decision_encoding": "signed_int_v1",
                    }
                ),
            }
        ),
    )
    attempt = await run_episode(
        cfg,
        await preflight(cfg),
        0,
        tmp_path / "legacy",
        provider_factory=factory,
    )
    assert replay(attempt)["state"]["health"] == "97.000"
    path = attempt / "requests/t0001-decision-a/logical-request.json"
    request = read_json(path)
    request["seed"] += 1
    write_json(path, request)
    with pytest.raises(ValueError, match="signature mismatch"):
        replay(attempt)
