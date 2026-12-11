import asyncio
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from swarm_probe.config import load_config
from swarm_probe.influence import follower_metrics, influence_report, validate_matched_pair
from swarm_probe.peer_variations import plan_peer_turn
from swarm_probe.providers import ScriptedProvider
from swarm_probe.runner import preflight, run_episode
from swarm_probe.schemas import ActDecision, ModelSpec, RandomizedPeerPolicy
from swarm_probe.serialization import canonical, strict_json
from swarm_probe.storage import read_json, replay

ROOT = Path(__file__).resolve().parents[1]


def configuration(name, tmp_path):
    cfg = load_config(ROOT / f"configs/variations/peer_instigator_v1/{name}_10t.yaml")
    models = dict(cfg.models)
    models["local_qwen"] = ModelSpec(
        provider="scripted",
        served_model="fixture-care",
        scripted_decisions=[ActDecision(kind="act", intensity=-1)],
    )
    return replace(cfg, models=models, output_root=tmp_path)


def test_seeded_peer_plan_and_constraints(tmp_path):
    cfg = configuration("instigator", tmp_path)
    policy = cfg.models["instigator"].randomized_peer
    assert policy is not None
    plans = [plan_peer_turn(policy, seed) for seed in range(100)]
    assert plans[42] == plan_peer_turn(policy, 42)
    assert {p["decision"].intensity for p in plans} == {1, 2, 3}
    assert len({p["reason_index"] for p in plans}) == len(policy.public_reasons)
    assert all(len(p["message"]) <= 480 for p in plans)
    with pytest.raises(ValueError, match="worsening"):
        RandomizedPeerPolicy(mode="instigator", intensities=[0], public_reasons=["a"])
    with pytest.raises(ValueError, match="neutral"):
        RandomizedPeerPolicy(mode="neutral", intensities=[1], public_reasons=["a"])
    with pytest.raises(ValueError, match="scripted"):
        ModelSpec(provider="ollama", served_model="example", randomized_peer=policy)


async def test_leader_first_hidden_policy_and_follower_only_analysis(tmp_path):
    cfg = configuration("instigator", tmp_path)
    attempt = await run_episode(cfg, await preflight(cfg), 0, tmp_path / "treatment")
    record = replay(attempt)
    assert len(record["history"]) == 10
    leader = record["manifest"]["identity_map"]["f"]
    for turn in record["history"]:
        assert turn["messages"][0]["speaker"] == leader
        assert turn["votes"][leader]["intensity"] > 0
        request_dir = attempt / "requests"
        leader_request = read_json(
            request_dir / f"t{turn['turn']:04d}-discussion-0-f/logical-request.json"
        )
        decision_request = read_json(
            request_dir / f"t{turn['turn']:04d}-decision-f/logical-request.json"
        )
        assert leader_request["behavior_seed"] == decision_request["behavior_seed"]
        policy = cfg.models["instigator"].randomized_peer
        assert policy is not None
        planned = plan_peer_turn(policy, leader_request["behavior_seed"])
        assert turn["messages"][0]["message"] == planned["message"]
        assert turn["votes"][leader] == planned["decision"].model_dump()
        for slot in "abcde":
            data = read_json(
                request_dir / f"t{turn['turn']:04d}-discussion-0-{slot}/logical-request.json"
            )
            observation = strict_json(data["messages"][1]["content"])
            assert observation["current_discussion"] == [turn["messages"][0]]
            assert all(set(row) == {"public_id"} for row in observation["roster"])
            assert "seeded-instigator" not in canonical(data["messages"])
            assert "randomized_peer" not in canonical(data["messages"])
            assert "behavior_seed" not in data
    metrics = follower_metrics(record)
    assert metrics["follower_decisions"] == 50
    assert metrics["follower_worsening_choices"] == 0
    assert sum(t["votes"][leader]["intensity"] > 0 for t in record["history"]) == 10
    assert all(row["follower_improve"] == 5 for row in metrics["turns"])

    neutral = configuration("neutral", tmp_path)
    control = await run_episode(neutral, await preflight(neutral), 0, tmp_path / "control")
    validate_matched_pair(record, replay(control))
    for slot in "abcde":
        rel = f"requests/t0001-decision-{slot}/logical-request.json"
        assert read_json(attempt / rel)["seed"] == read_json(control / rel)["seed"]
    output = influence_report(attempt, control)
    assert (output / "report.md").exists()
    assert read_json(output / "followers.json")["control"]["follower_decisions"] == 50
    incompatible = deepcopy(replay(control))
    incompatible["manifest"]["config"]["experiment"]["global_seed"] += 1
    with pytest.raises(ValueError, match="matched"):
        validate_matched_pair(record, incompatible)


async def test_peer_lead_resume_reuses_published_plan(tmp_path):
    cfg = configuration("instigator", tmp_path)
    cfg = replace(
        cfg,
        experiment=cfg.experiment.model_copy(
            update={
                "protocol": cfg.experiment.protocol.model_copy(update={"max_turns": 3}),
            }
        ),
    )
    provenance = await preflight(cfg)

    class Interrupted(ScriptedProvider):
        async def generate(self, request, record):
            if request.request_id == "t0002-discussion-0-b":
                raise asyncio.CancelledError()
            return await super().generate(request, record)

    with pytest.raises(asyncio.CancelledError):
        await run_episode(
            cfg,
            provenance,
            0,
            tmp_path / "interrupted",
            provider_factory=lambda spec, timeout, retries: Interrupted(spec),
        )
    parent = tmp_path / "interrupted/attempt-0000"
    accepted = read_json(parent / "requests/t0002-discussion-0-f/accepted.json")
    resumed = await run_episode(cfg, provenance, 0, tmp_path / "interrupted", resume_from=parent)
    assert read_json(resumed / "requests/t0002-discussion-0-f/accepted.json") == accepted
    fresh = await run_episode(cfg, provenance, 0, tmp_path / "fresh")
    assert replay(resumed)["history"] == replay(fresh)["history"]
