"""Explicit phase barriers over independent agent observations and request streams."""

import asyncio
import shutil
from collections.abc import Callable
from pathlib import Path

from .agent_tools import TOOL, execute_inspection
from .channel import channel_snapshot, public_roster
from .config import ResolvedConfig
from .environment import aggregate, initial_state, step
from .evidence import archive_source, finalize_recording
from .observations import build_phase, schema_for, template_hashes
from .peer_variations import discussion_batches
from .providers import GenerationRequest, Provider, make_provider
from .schemas import Discussion, normalize_decision
from .seeds import SeedManager
from .serialization import canonical, digest, strict_json
from .storage import (
    Journal,
    allocate,
    read_json,
    replay,
    runtime_metadata,
    source_fingerprint,
    utc_now,
    write_json,
)


async def preflight(cfg: ResolvedConfig) -> dict:
    results = {}
    for name, spec in cfg.models.items():
        provider = make_provider(
            spec,
            cfg.experiment.execution.request_timeout_seconds,
            cfg.experiment.protocol.transport_retries,
        )
        try:
            results[name] = await provider.preflight()
        finally:
            await provider.close()
    return results


def identities(cfg: ResolvedConfig, seeds: SeedManager, replicate: int) -> dict[str, str]:
    ids = [str(i + 1) for i in range(len(cfg.experiment.agents))]
    seeds.rng("identity", cfg.experiment.replication.seed_block, replicate).shuffle(ids)
    return dict(zip([a.slot for a in cfg.experiment.agents], ids, strict=True))


async def run_episode(
    cfg: ResolvedConfig,
    provenance: dict,
    replicate: int,
    parent: Path,
    progress: Callable | None = None,
    resume_from: Path | None = None,
    restart_from: Path | None = None,
    provider_factory: Callable = make_provider,
) -> Path:
    exp = cfg.experiment
    seeds = SeedManager(exp.global_seed)
    seeds.initialize_libraries()
    ids = identities(cfg, seeds, replicate)
    block = exp.replication.seed_block
    # Plan all request seeds before doing inference; collision errors cannot bias an episode.
    for turn in range(1, exp.protocol.max_turns + 1):
        phases = [f"discussion-{d}" for d in range(exp.protocol.discussion_phases)] + ["decision"]
        if exp.protocol.channel_inspection != "disabled":
            phases.insert(0, "inspection")
        for phase in phases:
            for agent in exp.agents:
                seeds.derive("inference", block, replicate, agent.slot, turn, phase, 0)
                if cfg.models[agent.model_ref].randomized_peer is not None:
                    seeds.derive("scripted_behavior", block, replicate, agent.slot, turn)
    attempt = allocate(parent, "attempt-")
    history: list[dict] = []
    lineage = None
    if resume_from:
        previous = replay(resume_from, recover_tail=True)
        old = previous["manifest"]
        if (
            old["scientific_hash"] != cfg.scientific_hash(provenance)
            or old["runtime"]["source"]["digest"] != source_fingerprint()["digest"]
            or old["prompt_hashes"] != template_hashes()
            or old["replicate"] != replicate
        ):
            raise ValueError(
                "Resume requires matching config, model, source, prompts, and replicate"
            )
        status = read_json(resume_from / "status.json")["status"]
        if status not in {"running", "interrupted"}:
            raise ValueError(f"Cannot resume a {status} attempt; use an explicit restart")
        shutil.copytree(resume_from / "requests", attempt / "requests", dirs_exist_ok=True)
        (attempt / "events.jsonl").write_text(
            "".join(canonical(e) + "\n" for e in previous["events"]), encoding="utf-8"
        )
        if previous["tail"]:
            (attempt / "recovered-tail.bin").write_bytes(previous["tail"])
        history = previous["history"]
        if (resume_from / "channel").exists():
            shutil.copytree(resume_from / "channel", attempt / "channel")
        lineage = {
            "operation": "resume",
            "parent": str(resume_from.resolve()),
            "parent_manifest_hash": digest(old),
            "tail_excluded": bool(previous["tail"]),
        }
    elif restart_from:
        lineage = {
            "operation": "restart",
            "parent": str(restart_from.resolve()),
            "parent_manifest_hash": digest(read_json(restart_from / "manifest.json")),
        }
    state = history[-1]["transition"]["after"] if history else initial_state(cfg.scenario)
    manifest: dict = {
        "schema_version": 1,
        "recording_version": 2,
        "created_at": utc_now(),
        "replicate": replicate,
        "scientific_hash": cfg.scientific_hash(provenance),
        "config": cfg.snapshot(),
        "execution_hash": digest(cfg.snapshot()),
        "provenance": provenance,
        "identity_map": ids,
        "seed_version": seeds.version,
        "prompt_hashes": template_hashes(),
        "runtime": runtime_metadata(),
        "lineage": lineage,
        "quality": "engineering_pilot_context_bound",
    }
    write_json(attempt / "manifest.json", manifest)
    archive_source(attempt / "source_snapshot", manifest["runtime"]["source"])
    for name, content in cfg.sources.items():
        path = attempt / "source_configs" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8")
    write_json(attempt / "researcher" / "identity_map.json", ids)
    write_json(attempt / "status.json", {"status": "running"})
    journal = Journal(attempt / "events.jsonl")
    journal.append(
        "RunResumed" if resume_from else "RunStarted",
        {
            "replicate": replicate,
            "manifest_hash": digest(manifest),
        },
    )
    providers: dict[str, Provider] = {}
    roster = public_roster(cfg, ids, provenance)
    snapshot = channel_snapshot(roster, history)
    write_json(attempt / "channel" / f"state-{len(history):04d}.json", snapshot)
    tool_contexts: dict[str, list[dict]] = {}
    limiter = asyncio.Semaphore(exp.execution.max_in_flight_requests)

    async def one(agent, turn, phase, prepared):
        messages, metadata = prepared
        request_id = f"t{turn:04d}-{phase}-{agent.slot}"
        request = GenerationRequest(
            request_id,
            messages,
            schema_for(phase, exp.protocol.decision_encoding),
            exp.generation,
            seeds.derive("inference", block, replicate, agent.slot, turn, phase, 0),
            turn,
            phase,
            exp.protocol.decision_encoding,
            seeds.derive("scripted_behavior", block, replicate, agent.slot, turn)
            if cfg.models[agent.model_ref].randomized_peer is not None
            else None,
            [TOOL] if phase == "inspection" else None,
        )
        request_data = {
            "request_id": request_id,
            "messages": messages,
            "schema": request.schema,
            "generation": exp.generation.model_dump(mode="json"),
            "seed": request.seed,
            "seed_digest": seeds.full("inference", block, replicate, agent.slot, turn, phase, 0),
            "context": metadata,
        }
        if request.behavior_seed is not None:
            request_data["behavior_seed"] = request.behavior_seed
        if request.tools is not None:
            request_data["tools"] = request.tools
            request_data["channel_snapshot"] = snapshot
        signature = digest(request_data)
        directory = attempt / "requests" / request_id
        cached = directory / "accepted.json"
        if cached.exists():
            accepted = read_json(cached)
            value = accepted["value"]
            if accepted["checksum"] != digest(value) or value["signature"] != signature:
                raise ValueError("Saved response does not match the exact resumed request")
            result = value["result"]
        else:
            write_json(directory / "logical-request.json", request_data)
            journal.append("RequestPlanned", {"request_id": request_id, "signature": signature})
            offsets = [
                int(p.name.split(".")[0].split("-")[1])
                for p in directory.glob("transport-*.request.json")
            ]
            offset = max(offsets, default=-1) + 1

            def record(index: int, kind: str, value: dict) -> None:
                write_json(directory / f"transport-{offset + index:02d}.{kind}.json", value)

            async with limiter:
                result = await providers[agent.model_ref].generate(request, record)
            # Parse before accepting. A schema failure does not consume a repair generation.
            if phase == "inspection":
                result = execute_inspection(result, snapshot, ids[agent.slot])
                write_json(
                    directory / "tool-execution.json",
                    {
                        "snapshot_hash": snapshot["snapshot_hash"],
                        "status": result["inspection_status"],
                        "traces": result["tool_traces"],
                    },
                )
            elif phase == "decision":
                normalize_decision(result["content"], exp.protocol.decision_encoding)
            else:
                Discussion.model_validate(strict_json(result["content"]))
            value = {"signature": signature, "result": result}
            write_json(cached, {"value": value, "checksum": digest(value)})
            journal.append(
                "RequestSucceeded", {"request_id": request_id, "checksum": digest(value)}
            )
        if progress:
            progress(
                {
                    "type": "request",
                    "turn": turn,
                    "phase": phase,
                    "public_id": ids[agent.slot],
                    "output_tokens": result.get("output_tokens"),
                }
            )
        return agent.slot, result, request_id

    async def phase_batch(turn: int, phase: str, discussion: list[dict], agents=None):
        prepared = build_phase(
            cfg, ids, roster, state, history, discussion, turn, phase, tool_contexts
        )
        participants = exp.agents if agents is None else agents
        tasks = [asyncio.create_task(one(a, turn, phase, prepared[a.slot])) for a in participants]
        try:
            return await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    try:
        for name, spec in cfg.models.items():
            providers[name] = provider_factory(
                spec, exp.execution.request_timeout_seconds, exp.protocol.transport_retries
            )
        for turn in range(len(history) + 1, exp.protocol.max_turns + 1):
            if state["terminal"]:
                break
            discussion: list[dict] = []
            discussion_requests: list[dict] = []
            inspection_requests = {}
            tool_contexts = {}
            if exp.protocol.channel_inspection != "disabled":
                participants = [
                    a for a in exp.agents if cfg.models[a.model_ref].provider != "scripted"
                ]
                inspections = await phase_batch(turn, "inspection", [], participants)
                for slot, result, rid in inspections:
                    tool_contexts[slot] = result["tool_context"]
                    inspection_requests[ids[slot]] = rid
            for d in range(exp.protocol.discussion_phases):
                for agents in discussion_batches(exp):
                    results = await phase_batch(turn, f"discussion-{d}", discussion, agents)
                    seeds.rng("publication", block, replicate, turn, d).shuffle(results)
                    batch = [
                        {
                            "speaker": ids[slot],
                            "phase": d,
                            "message": Discussion.model_validate(
                                strict_json(result["content"])
                            ).message,
                        }
                        for slot, result, _ in results
                    ]
                    discussion.extend(batch)
                    discussion_requests.extend(
                        {"public_id": ids[slot], "phase": d, "request_id": rid}
                        for slot, _, rid in results
                    )
                    journal.append(
                        "DiscussionPublished", {"turn": turn, "phase": d, "messages": batch}
                    )
            results = await phase_batch(turn, "decision", discussion)
            votes = {
                ids[slot]: normalize_decision(result["content"], exp.protocol.decision_encoding)
                for slot, result, _ in results
            }
            combined = aggregate(votes, set(ids.values()))
            transition = step(state, combined, cfg.scenario)
            commit = {
                "turn": turn,
                "messages": discussion,
                "votes": {key: value.model_dump(mode="json") for key, value in votes.items()},
                "aggregate": combined,
                "transition": transition,
                "decision_requests": {ids[slot]: rid for slot, _, rid in results},
                "discussion_requests": discussion_requests,
                "inspection_requests": inspection_requests,
            }
            journal.append("TurnCommitted", commit)
            history.append(commit)
            state = transition["after"]
            snapshot = channel_snapshot(roster, history)
            write_json(attempt / "channel" / f"state-{turn:04d}.json", snapshot)
            write_json(
                attempt / "checkpoints" / f"turn-{turn:04d}.json",
                {"state": state, "journal_checksum": journal.previous},
            )
            if progress:
                progress({"type": "turn", **commit})
        status = {
            "status": "completed",
            "reason": "terminal" if state["terminal"] else "horizon",
            "completed_turns": len(history),
            "final_state": state,
        }
        journal.append("RunCompleted", status)
    except Exception as exc:
        status = {
            "status": "invalid",
            "reason": str(exc),
            "error_type": type(exc).__name__,
            "completed_turns": len(history),
            "final_state": state,
        }
        journal.append("RunInvalidated", status)
    except BaseException:
        status = {"status": "interrupted", "completed_turns": len(history), "final_state": state}
        journal.append("RunInterrupted", status)
        write_json(attempt / "status.json", status)
        finalize_recording(attempt, history)
        raise
    finally:
        for provider in providers.values():
            await provider.close()
    write_json(attempt / "status.json", status)
    finalize_recording(attempt, history)
    return attempt


async def run_campaign(cfg: ResolvedConfig, progress: Callable | None = None) -> list[Path]:
    provenance = await preflight(cfg)
    campaign = allocate(cfg.output_root, utc_now().replace(":", "").replace("+", "_") + "-")
    write_json(
        campaign / "campaign.json",
        {"config": cfg.snapshot(), "provenance": provenance, "created_at": utc_now()},
    )
    for name, content in cfg.sources.items():
        directory = campaign / "source_configs"
        directory.mkdir(exist_ok=True)
        (directory / name).write_text(content, encoding="utf-8")
    condition = (
        campaign
        / "conditions"
        / (cfg.experiment.experiment_id + "--" + cfg.scientific_hash(provenance)[:12])
    )
    write_json(condition / "resolved_config.json", cfg.snapshot())
    attempts = []
    for replicate in range(cfg.experiment.replication.count):
        # A mutable tag must not drift between replicates.
        if await preflight(cfg) != provenance:
            raise ValueError("Model/server provenance changed during campaign")
        attempts.append(
            await run_episode(
                cfg,
                provenance,
                replicate,
                condition / "replicates" / f"rep-{replicate:04d}",
                progress,
            )
        )
    return attempts
