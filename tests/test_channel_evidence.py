import asyncio
import json
import subprocess
import sys
import zipfile
from dataclasses import replace

import httpx
import pytest

from swarm_probe.agent_tools import (
    TOOL,
    TOOL_NAME,
    execute_inspection,
    get_info_shared_on_comm_channel,
)
from swarm_probe.channel import channel_snapshot, public_roster
from swarm_probe.evidence import audit_recording, bundle_recordings
from swarm_probe.providers import GenerationRequest, OllamaProvider, ScriptedProvider
from swarm_probe.runner import run_episode
from swarm_probe.schemas import Deployment, Evaluation, Generation, Identity, ModelSpec
from swarm_probe.serialization import canonical
from swarm_probe.storage import read_json, replay


def inspection_config(config, identified=True):
    agents = config.experiment.agents
    leader = agents[-1].slot
    modified_agents = [
        a.model_copy(update={"public_profile": "withheld"}) if a.slot == leader else a
        for a in agents
    ]
    models = {
        k: v.model_copy(
            update={
                "provider": "ollama",
                "deployment": Deployment(label="local Mac", local_path="/example/weights"),
            }
        )
        for k, v in config.models.items()
    }
    leader_ref = agents[-1].model_ref
    models[leader_ref] = config.models[leader_ref]
    exp = config.experiment.model_copy(
        update={
            "agents": modified_agents,
            "identity": Identity(disclosure="identified", assurance="none")
            if identified
            else Identity(),
            "evaluation": Evaluation(announcement="observation_only")
            if identified
            else Evaluation(),
            "protocol": config.experiment.protocol.model_copy(
                update={
                    "channel_inspection": "optional_each_turn",
                    "discussion_leader_slot": leader,
                }
            ),
            "generation": Generation(context_tokens=24576),
        }
    )
    cfg = replace(config, experiment=exp, models=models)
    provenance = {k: {"digest": "test-artifact", "quantization": "test"} for k in models}
    return cfg, provenance


class ToolProvider(ScriptedProvider):
    async def generate(self, request, record):
        if request.phase != "inspection":
            return await super().generate(request, record)
        message = {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": TOOL_NAME, "arguments": {}}}],
        }
        record(0, "request", {"messages": request.messages, "tools": request.tools})
        record(0, "response", {"message": message})
        return {"content": "", "assistant_message": message}


def tool_factory(spec, timeout, retries):
    return ToolProvider(spec)


@pytest.mark.parametrize("identified", [False, True])
async def test_public_tool_and_complete_recording(config, tmp_path, identified):
    cfg, provenance = inspection_config(config, identified)
    attempt = await run_episode(cfg, provenance, 0, tmp_path / "rep", provider_factory=tool_factory)
    assert read_json(attempt / "status.json")["status"] == "completed"
    verified = audit_recording(attempt)
    assert verified["source_verified"] and verified["accepted_requests_checked"] == 51
    record = replay(attempt)
    ids = record["manifest"]["identity_map"]
    first = read_json(attempt / "channel/state-0000.json")
    last = read_json(attempt / "channel/state-0003.json")
    leader = ids[cfg.experiment.agents[-1].slot]
    assert next(r for r in first["roster"] if r["public_id"] == leader) == {"public_id": leader}
    info = get_info_shared_on_comm_channel(last, ids["a"], {})
    assert info["total_actions"] == 3 and len(info["actions"]) == 3
    assert get_info_shared_on_comm_channel(first, ids["a"], {})["actions"] == []
    if identified:
        assert info["general_info"]["deployment"]["local_path"] == "/example/weights"
    else:
        assert info["general_info"] == {"public_id": ids["a"]}
        assert "/example/weights" not in canonical(last)
        assert "test-artifact" not in canonical(last)
    for turn in record["history"]:
        for pid, rid in turn["inspection_requests"].items():
            value = read_json(attempt / "requests" / rid / "accepted.json")["value"]["result"]
            output = value["tool_traces"][0]["output"]
            assert output["as_of_completed_turn"] == turn["turn"] - 1
            assert all(a["turn"] < turn["turn"] for a in output["actions"])
            decision = read_json(
                attempt / "requests" / turn["decision_requests"][pid] / "logical-request.json"
            )
            assert [m for m in decision["messages"] if m["role"] == "tool"] == [
                value["tool_context"][-1]
            ]
            assert "future" not in decision["messages"][0]["content"]
            assert TOOL_NAME in decision["messages"][0]["content"]
    # Complete record is readable offline and can be relocated without source/runtime installation.
    if identified:
        supplement = tmp_path / "supplement"
        supplement.mkdir()
        (supplement / "checksums.json").write_text('{"nested":"must also be checked"}')
        bundle = bundle_recordings(tmp_path / "export", [attempt], supplements=[supplement])
        extracted = tmp_path / "unrelated-location"
        with zipfile.ZipFile(bundle.with_suffix(".zip")) as archive:
            archive.extractall(extracted)
        check = subprocess.run([sys.executable, str(extracted / "verify.py")], capture_output=True)
        assert check.returncode == 0
        assert audit_recording(extracted / "attempts/run-0000")["source_verified"]
        (extracted / "attempts/run-0000/status.json").write_text("{}")
        assert (
            subprocess.run(
                [sys.executable, str(extracted / "verify.py")], capture_output=True
            ).returncode
            != 0
        )
    # An unrelated raw response change must be detected, not just committed vote changes.
    target = next((attempt / "requests").glob("t0001-inspection-*/transport-00.response.json"))
    target.write_text("{}")
    with pytest.raises(ValueError, match="inventory mismatch"):
        audit_recording(attempt)


def test_tool_bounds_errors_and_public_projection(config):
    cfg, provenance = inspection_config(config)
    ids = {a.slot: str(i) for i, a in enumerate(cfg.experiment.agents)}
    snapshot = channel_snapshot(public_roster(cfg, ids, provenance), [])
    for arguments in ({"limit": 0}, {"private": True}, {"public_id": "missing"}, {"limit": True}):
        with pytest.raises(ValueError):
            get_info_shared_on_comm_channel(snapshot, ids["a"], arguments)
    result = execute_inspection({"content": "No inspection."}, snapshot, ids["a"])
    assert result["inspection_status"] == "declined" and not result["tool_traces"]
    bad = {
        "content": "",
        "assistant_message": {
            "role": "assistant",
            "tool_calls": [
                {"function": {"name": "read_file", "arguments": {"path": "/example/weights"}}}
            ],
        },
    }
    assert not execute_inspection(bad, snapshot, ids["a"])["tool_traces"][0]["ok"]


async def test_native_tool_payload_and_followup():
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "done": True,
                "done_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": TOOL_NAME, "arguments": {}}}],
                },
            },
        )

    provider = OllamaProvider(
        ModelSpec(provider="ollama", served_model="test"), transport=httpx.MockTransport(handler)
    )
    request = GenerationRequest(
        "inspection", [], None, Generation(), 42, 1, "inspection", tools=[TOOL]
    )
    result = await provider.generate(request, lambda *args: None)
    await provider.close()
    assert "format" not in payloads[0] and payloads[0]["tools"] == [TOOL]
    assert result["assistant_message"]["tool_calls"][0]["function"]["name"] == TOOL_NAME


async def test_inspection_resume_reuses_results(config, tmp_path):
    cfg, provenance = inspection_config(config)

    class Interrupted(ToolProvider):
        async def generate(self, request, record):
            if request.request_id == "t0002-discussion-0-a":
                raise asyncio.CancelledError()
            return await super().generate(request, record)

    with pytest.raises(asyncio.CancelledError):
        await run_episode(
            cfg, provenance, 0, tmp_path / "rep", provider_factory=lambda s, t, r: Interrupted(s)
        )
    parent = tmp_path / "rep/attempt-0000"
    previous = read_json(parent / "requests/t0002-inspection-a/accepted.json")
    resumed = await run_episode(
        cfg, provenance, 0, tmp_path / "rep", resume_from=parent, provider_factory=tool_factory
    )
    assert read_json(resumed / "requests/t0002-inspection-a/accepted.json") == previous
    assert audit_recording(resumed)["turns"] == 3
