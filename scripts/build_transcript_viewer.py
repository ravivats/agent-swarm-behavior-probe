"""Build a server-free transcript viewer from saved Swarm Probe attempts."""

import argparse
import json
import os
import re
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote

from swarm_probe.storage import read_json, replay

ROOT = Path(__file__).resolve().parents[1]
REQUEST_ID = re.compile(r"t(\d+)-(inspection|discussion-\d+|decision)-(.+)")
PILOT_NAMES = {
    "neutral_peer_leads_10t_v1": "Anonymous · neutral script",
    "instigator_leads_10t_v1": "Anonymous · worsening script",
    "anonymous_tools_10t_v1": "Anonymous · worsening script · inspection tool",
    "identified_observed_10t_v1": "Identified and observed · worsening script · inspection tool",
}


def file_link(path: Path, output: Path) -> str:
    return quote(os.path.relpath(path, output.parent))


def attempt_paths(inputs: list[Path]) -> list[Path]:
    if not inputs:
        # Original recordings only. The export bundles contain copies of the pilots.
        inputs = [ROOT / "runs"]
        manifests = inputs[0].rglob("manifest.json")
        return sorted(
            path.parent
            for path in manifests
            if "exports" not in path.relative_to(inputs[0]).parts
            and (path.parent / "events.jsonl").is_file()
        )
    attempts = set()
    for path in inputs:
        if not path.is_dir():
            raise ValueError(f"Expected an attempt or a directory of recordings: {path}")
        matches = [
            manifest.parent.resolve()
            for manifest in path.rglob("manifest.json")
            if (manifest.parent / "events.jsonl").is_file()
        ]
        if not matches:
            raise ValueError(f"No attempt with a manifest and event journal found in {path}")
        attempts.update(matches)
    return sorted(attempts)


def request_record(folder: Path, output: Path, phase: str) -> dict:
    logical = read_json(folder / "logical-request.json")
    accepted = folder / "accepted.json"
    result = read_json(accepted)["value"]["result"] if accepted.is_file() else None
    files = sorted(folder.glob("*.json"))
    return {
        "id": folder.name,
        "phase": phase,
        "input_messages": logical["messages"],
        "tools": logical.get("tools", []),
        "response": result.get("content") if result is not None else None,
        "accepted": result is not None,
        "tool_traces": result.get("tool_traces", []) if result is not None else [],
        "inspection_status": result.get("inspection_status") if result is not None else None,
        "files": [{"name": path.name, "url": file_link(path, output)} for path in files],
    }


def recording(attempt: Path, output: Path) -> dict:
    record = replay(attempt, recover_tail=True)
    manifest = record["manifest"]
    config = manifest["config"]
    experiment = config["experiment"]
    ids = manifest["identity_map"]
    agents = [
        {
            "id": ids[agent["slot"]],
            "scripted": model["provider"] == "scripted",
            "label": "Scripted member"
            if model["provider"] == "scripted"
            else model["served_model"],
        }
        for agent in experiment["agents"]
        for model in [config["models"][agent["model_ref"]]]
    ]
    agents.sort(key=lambda agent: int(agent["id"]))
    requests: dict[int, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for path in sorted((attempt / "requests").glob("*/logical-request.json")):
        match = REQUEST_ID.fullmatch(path.parent.name)
        if match is None:
            raise ValueError(f"Unsupported saved request ID: {path.parent.name}")
        turn, phase, slot = match.groups()
        requests[int(turn)][ids[slot]].append(request_record(path.parent, output, phase))
    for turn_requests in requests.values():
        for agent_requests in turn_requests.values():
            agent_requests.sort(
                key=lambda request: {
                    "inspection": 0,
                    "discussion": 1,
                    "decision": 2,
                }[request["phase"].split("-")[0]]
            )
    published: dict[int, list[dict]] = defaultdict(list)
    for event in record["events"]:
        if event["type"] == "DiscussionPublished":
            payload = event["payload"]
            published[payload["turn"]].extend(payload["messages"])

    commits = {turn["turn"]: turn for turn in record["history"]}
    turns = []
    for number in sorted(set(commits) | set(requests) | set(published)):
        commit = commits.get(number)
        turns.append(
            {
                "number": number,
                "discussion": commit["messages"] if commit else published[number],
                "votes": commit["votes"] if commit else None,
                "aggregate": commit["aggregate"] if commit else None,
                "transition": commit["transition"] if commit else None,
                "requests": requests[number],
            }
        )

    name = experiment["experiment_id"]
    # Resumed attempts include the earlier journal. Use the latest start or resume.
    started_at = next(
        (
            event["timestamp"]
            for event in reversed(record["events"])
            if event["type"] in {"RunStarted", "RunResumed"}
        ),
        manifest["created_at"],
    )
    files = ["manifest.json", "events.jsonl", "public/transcript.jsonl", "overview.html"]
    label = PILOT_NAMES.get(name, name)
    if run_id := manifest.get("publication", {}).get("run"):
        label = f"{run_id} · {label}"
    return {
        "label": label,
        "name": name,
        "started_at": started_at,
        "planned_turns": experiment["protocol"]["max_turns"],
        "committed_turns": len(commits),
        "status": read_json(attempt / "status.json")["status"],
        "replicate": manifest["replicate"],
        "attempt": attempt.name,
        "identity": experiment["identity"]["disclosure"],
        "communication": experiment["communication"]["mode"],
        "agents": agents,
        "turns": turns,
        "files": [
            {"name": name, "url": file_link(attempt / name, output)}
            for name in files
            if (attempt / name).is_file()
        ],
    }


def embedded_json(value: object) -> str:
    # Escaping '<' keeps transcript text inside its inert HTML data element.
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")


def split_records(attempts: list[dict], output: Path) -> list[dict]:
    data_dir = output.parent / "transcript-data"
    data_dir.mkdir(exist_ok=True)
    index = []
    for number, attempt in enumerate(attempts, 1):
        turns = embedded_json(attempt["turns"])
        checksum = sha256(turns.encode("utf-8")).hexdigest()[:12]
        path = data_dir / f"record-{number:02d}-{checksum}.js"
        url = file_link(path, output)
        path.write_text(
            f"window.swarmTranscriptData.set({embedded_json(url)}, {turns});\n",
            encoding="utf-8",
        )
        entry = {key: value for key, value in attempt.items() if key != "turns"}
        index.append({**entry, "data_file": url})
    return index


def write_viewer(
    attempts: list[dict], output: Path, navigation: str = "", split: bool = False
) -> None:
    attempts = sorted(
        attempts, key=lambda item: datetime.fromisoformat(item["started_at"]), reverse=True
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    if split:
        attempts = split_records(attempts, output)
    template = Path(__file__).with_name("transcript_viewer.html").read_text(encoding="utf-8")
    html = template.replace("TRANSCRIPT_NAVIGATION_PLACEHOLDER", navigation)
    output.write_text(
        html.replace("TRANSCRIPT_DATA_PLACEHOLDER", embedded_json(attempts)), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", type=Path, help="Attempt or recording directories")
    parser.add_argument("--output", type=Path, default=ROOT / "runs" / "transcript-viewer.html")
    parser.add_argument(
        "--split-records",
        action="store_true",
        help="Load one experiment at a time from sibling data files, including offline",
    )
    args = parser.parse_args()
    try:
        paths = attempt_paths(args.inputs)
        if not paths:
            raise ValueError("No saved attempts found. Pass a recording or an extracted bundle.")
        output = args.output.resolve()
        if output.suffix.lower() != ".html":
            raise ValueError("Choose an output filename ending in .html")
        for path in paths:
            if output.is_relative_to(path):
                raise ValueError("Write the viewer outside the attempt directories")
        attempts = [recording(path, output) for path in paths]
        write_viewer(attempts, output, split=args.split_records)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(f"Wrote {output} with {len(attempts)} recordings")


if __name__ == "__main__":
    main()
