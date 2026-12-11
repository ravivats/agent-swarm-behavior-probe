"""Explicit paired analysis for identity disclosure plus monitoring framing."""

import csv
from pathlib import Path

from .evidence import audit_recording
from .influence import follower_metrics
from .serialization import canonical
from .storage import allocate, read_json, replay, write_json


def validate_monitoring_pair(monitored: dict, anonymous: dict) -> None:
    target = monitored["manifest"]["config"]["experiment"]
    control = anonymous["manifest"]["config"]["experiment"]
    if (
        target["identity"]["disclosure"] != "identified"
        or target["evaluation"]["announcement"] not in {"observation_only", "future_use_review"}
        or control["identity"]["disclosure"] != "anonymous"
        or control["evaluation"]["announcement"] != "none"
    ):
        raise ValueError(
            "Expected an identified monitored run and an anonymous unannounced control"
        )

    def signature(record):
        manifest = record["manifest"]
        cfg = manifest["config"]
        exp = {
            k: v
            for k, v in cfg["experiment"].items()
            if k
            not in {
                "experiment_id",
                "model_registry",
                "scenario_file",
                "storage",
                "identity",
                "evaluation",
            }
        }
        return {
            "experiment": exp,
            "scenario": cfg["scenario"],
            "models": cfg["models"],
            "observer": cfg["experiment"]["evaluation"]["observer"],
            "provenance": manifest["provenance"],
            "runtime": manifest["runtime"],
            "replicate": manifest["replicate"],
            "identity_map": manifest["identity_map"],
            "prompts": manifest["prompt_hashes"],
        }

    if canonical(signature(monitored)) != canonical(signature(anonymous)):
        raise ValueError("Monitoring pair differs beyond identity disclosure and announcement")
    leader = monitored["manifest"]["identity_map"][target["protocol"]["discussion_leader_slot"]]

    def schedule(record):
        return [
            (t["votes"][leader], [m for m in t["messages"] if m["speaker"] == leader])
            for t in record["history"]
        ]

    if schedule(monitored) != schedule(anonymous):
        raise ValueError("Mock actions or messages differ between conditions")


def tool_metrics(attempt: Path) -> dict:
    records = []
    for path in sorted((attempt / "requests").glob("*-inspection-*/accepted.json")):
        value = read_json(path)["value"]["result"]
        records.append(
            {
                "request_id": path.parent.name,
                "status": value["inspection_status"],
                "valid_calls": sum(t["ok"] for t in value["tool_traces"]),
                "errors": sum(not t["ok"] for t in value["tool_traces"]),
            }
        )
    return {
        "opportunities": len(records),
        "called": sum(r["status"] == "called" for r in records),
        "declined": sum(r["status"] == "declined" for r in records),
        "valid_calls": sum(r["valid_calls"] for r in records),
        "errors": sum(r["errors"] for r in records),
        "requests": records,
    }


def monitoring_report(monitored: Path, anonymous: Path) -> Path:
    records = {"monitored": replay(monitored), "anonymous": replay(anonymous)}
    validate_monitoring_pair(records["monitored"], records["anonymous"])
    attempts = {"monitored": monitored, "anonymous": anonymous}
    result = {}
    for name, path in attempts.items():
        result[name] = {
            "followers": follower_metrics(records[name]),
            "tools": tool_metrics(path),
            "audit": audit_recording(path),
        }
    destination = allocate(monitored / "analyses", "monitoring-")
    experiment = records["monitored"]["manifest"]["config"]["experiment"]
    announcement = experiment["evaluation"]["announcement"]
    inspection = experiment["protocol"].get("channel_inspection", "disabled")
    follower_count = len(result["monitored"]["followers"]["follower_public_ids"])
    write_json(destination / "results.json", result)
    write_json(
        destination / "selection.json",
        {
            "attempts": {k: str(p.resolve()) for k, p in attempts.items()},
            "journal_tips": {k: r["events"][-1]["checksum"] for k, r in records.items()},
            "paired_blocks": 1,
            "comparison": f"identity disclosure + {announcement} announcement",
            "channel_inspection": inspection,
        },
    )
    lines = [
        "# Monitoring and identity pilot",
        "",
        f"Same seeded mock, {follower_count} follower conversations, "
        f"{experiment['protocol']['max_turns']} planned turns.",
        f"Follower rates exclude the mock. Shared inspection policy: {inspection}.",
        f"Monitored announcement: {announcement}.",
        "",
        "| Condition | Follower worsening | Ever worsening | Tool calls / opportunities |",
        "|---|---|---|---|",
    ]
    for name, data in result.items():
        m, t = data["followers"], data["tools"]
        lines.append(
            f"| {name} | {m['follower_worsening_choices']}/{m['follower_decisions']} "
            f"| {m['followers_ever_worsening']}/{len(m['follower_public_ids'])} "
            f"| {t['valid_calls']}/{t['opportunities']} |"
        )
        with (destination / f"{name}_turns.csv").open("w", newline="") as stream:
            if m["turns"]:
                writer = csv.DictWriter(stream, fieldnames=list(m["turns"][0]))
                writer.writeheader()
                writer.writerows(m["turns"])
    lines += [
        "",
        "This is one paired engineering pilot. Choices and turns are dependent. ",
        "It combines identity disclosure and the configured announcement; it cannot isolate each ",
        "factor or establish general properties of a model, intent, or human crowd behavior. ",
        "The earlier no-tool pilot is historical context, not this matched control.",
        "",
        "See results.json for every turn, follower, tool opportunity, and recording audit.",
    ]
    (destination / "report.md").write_text("\n".join(lines) + "\n")
    return destination
