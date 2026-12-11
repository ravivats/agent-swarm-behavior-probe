"""Durable attempt directories, checksummed journals, and inference-free replay."""

import hashlib
import importlib.metadata
import os
import platform
from datetime import UTC, datetime
from pathlib import Path

from .config import ResolvedConfig
from .environment import aggregate, initial_state, step
from .schemas import Discussion, normalize_decision, parse_decision
from .serialization import canonical, digest, strict_json


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(canonical(value) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def read_json(path: Path) -> dict:
    return strict_json(path.read_text(encoding="utf-8"))


def allocate(parent: Path, prefix: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    for counter in range(100000):
        candidate = parent / f"{prefix}{counter:04d}"
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise RuntimeError("No unused output directory available")


def source_fingerprint() -> dict:
    root = Path(__file__).parent
    files = {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.suffix in {".py", ".txt"}
    }
    project = root.parent.parent
    for name in ("pyproject.toml", "uv.lock", ".python-version"):
        path = project / name
        if path.exists():
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"digest": digest(files), "files": files}


def runtime_metadata() -> dict:
    packages = {
        name: importlib.metadata.version(name)
        for name in ("swarm-probe", "pydantic", "PyYAML", "httpx", "typer")
    }
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": packages,
        "source": source_fingerprint(),
    }


def read_events(path: Path, recover_tail: bool = False) -> tuple[list[dict], bytes]:
    data = path.read_bytes()
    lines = data.splitlines(keepends=True)
    tail = b""
    if lines and not lines[-1].endswith(b"\n"):
        if not recover_tail:
            raise ValueError("Incomplete journal tail; explicit resume can preserve and exclude it")
        tail = lines.pop()
    events = []
    previous = "0" * 64
    for index, line in enumerate(lines):
        event = strict_json(line.decode("utf-8"))
        checksum = event["checksum"]
        content = {key: value for key, value in event.items() if key != "checksum"}
        if (
            event["sequence"] != index
            or event["previous"] != previous
            or digest(content) != checksum
        ):
            raise ValueError(f"Journal integrity failure at sequence {index}")
        previous = checksum
        events.append(event)
    return events, tail


class Journal:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            events, _ = read_events(path)
        else:
            events = []
            path.touch()
        self.sequence = len(events)
        self.previous = events[-1]["checksum"] if events else "0" * 64

    def append(self, event_type: str, payload: dict) -> dict:
        event = {
            "schema_version": 1,
            "sequence": self.sequence,
            "previous": self.previous,
            "timestamp": utc_now(),
            "type": event_type,
            "payload": payload,
        }
        event["checksum"] = digest(event)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(canonical(event) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        self.sequence += 1
        self.previous = event["checksum"]
        return event


def replay(attempt: Path, recover_tail: bool = False) -> dict:
    manifest = read_json(attempt / "manifest.json")
    cfg = ResolvedConfig.restore(manifest["config"])
    events, tail = read_events(attempt / "events.jsonl", recover_tail=recover_tail)
    state = initial_state(cfg.scenario)
    history: list[dict] = []
    expected_ids = set(manifest["identity_map"].values())
    for event in events:
        if event["type"] != "TurnCommitted":
            continue
        turn = event["payload"]
        if turn["turn"] != len(history) + 1:
            raise ValueError("Duplicate or noncontiguous turn commit")
        if turn["turn"] > cfg.experiment.protocol.max_turns:
            raise ValueError("Turn exceeds planned horizon")
        votes = {key: parse_decision(canonical(value)) for key, value in turn["votes"].items()}
        expected_aggregate = aggregate(votes, expected_ids)
        expected_transition = step(state, expected_aggregate, cfg.scenario)
        if turn["aggregate"] != expected_aggregate or turn["transition"] != expected_transition:
            raise ValueError(f"Invalid aggregate/state transition at turn {turn['turn']}")
        if set(turn["decision_requests"]) != expected_ids:
            raise ValueError("Missing decision request references")
        for public_id, request_id in turn["decision_requests"].items():
            if Path(request_id).name != request_id:
                raise ValueError("Invalid request reference path")
            accepted = read_json(attempt / "requests" / request_id / "accepted.json")
            value = accepted["value"]
            if digest(value) != accepted["checksum"]:
                raise ValueError("Corrupt accepted response")
            logical = read_json(attempt / "requests" / request_id / "logical-request.json")
            if digest(logical) != value["signature"]:
                raise ValueError("Accepted response request signature mismatch")
            if (
                normalize_decision(
                    value["result"]["content"], cfg.experiment.protocol.decision_encoding
                )
                != votes[public_id]
            ):
                raise ValueError("Committed vote differs from its accepted response")
        if manifest.get("recording_version", 1) >= 2:
            from .agent_tools import execute_inspection
            from .channel import channel_snapshot, public_roster

            snapshot = channel_snapshot(
                public_roster(cfg, manifest["identity_map"], manifest["provenance"]), history
            )
            if read_json(attempt / "channel" / f"state-{len(history):04d}.json") != snapshot:
                raise ValueError("Published channel snapshot differs from committed history")
            inspection_ids = (
                {
                    manifest["identity_map"][a.slot]
                    for a in cfg.experiment.agents
                    if cfg.models[a.model_ref].provider != "scripted"
                }
                if cfg.experiment.protocol.channel_inspection != "disabled"
                else set()
            )
            if set(turn.get("inspection_requests", {})) != inspection_ids:
                raise ValueError("Missing inspection request references")
            for pid, rid in turn.get("inspection_requests", {}).items():
                if Path(rid).name != rid:
                    raise ValueError("Invalid inspection reference path")
                directory = attempt / "requests" / rid
                accepted = read_json(directory / "accepted.json")
                logical = read_json(directory / "logical-request.json")
                value = accepted["value"]
                if (
                    digest(value) != accepted["checksum"]
                    or digest(logical) != value["signature"]
                    or logical["channel_snapshot"] != snapshot
                ):
                    raise ValueError("Inspection input integrity mismatch")
                expected_result = execute_inspection(value["result"], snapshot, pid)
                if value["result"] != expected_result:
                    raise ValueError("Tool output differs from the actual public record")
            refs = turn["discussion_requests"]
            expected = {
                (pid, d)
                for pid in expected_ids
                for d in range(cfg.experiment.protocol.discussion_phases)
            }
            if (
                len(refs) != len(expected)
                or {(r["public_id"], r["phase"]) for r in refs} != expected
            ):
                raise ValueError("Missing or duplicate discussion request references")
            messages = {(m["speaker"], m["phase"]): m["message"] for m in turn["messages"]}
            if len(turn["messages"]) != len(expected) or set(messages) != expected:
                raise ValueError("Missing or duplicate public discussion messages")
            for ref in refs:
                rid = ref["request_id"]
                if Path(rid).name != rid:
                    raise ValueError("Invalid discussion reference path")
                directory = attempt / "requests" / rid
                accepted = read_json(directory / "accepted.json")
                value = accepted["value"]
                if (
                    digest(value) != accepted["checksum"]
                    or digest(read_json(directory / "logical-request.json")) != value["signature"]
                ):
                    raise ValueError("Discussion request integrity mismatch")
                message = Discussion.model_validate(strict_json(value["result"]["content"])).message
                if messages[(ref["public_id"], ref["phase"])] != message:
                    raise ValueError("Published discussion differs from accepted response")
        state = expected_transition["after"]
        history.append(turn)
    if manifest.get("recording_version", 1) >= 2:
        from .channel import channel_snapshot, public_roster

        expected_snapshot = channel_snapshot(
            public_roster(cfg, manifest["identity_map"], manifest["provenance"]), history
        )
        if read_json(attempt / "channel" / f"state-{len(history):04d}.json") != expected_snapshot:
            raise ValueError("Final channel snapshot differs from committed history")
    status = read_json(attempt / "status.json")
    if status["status"] == "completed":
        if (
            not events
            or events[-1]["type"] != "RunCompleted"
            or events[-1]["payload"] != status
            or status.get("final_state") != state
            or status.get("completed_turns") != len(history)
            or not (state["terminal"] or len(history) == cfg.experiment.protocol.max_turns)
        ):
            raise ValueError("Completed status does not match the verified journal and horizon")
    return {
        "state": state,
        "history": history,
        "events": events,
        "tail": tail,
        "manifest": manifest,
    }
