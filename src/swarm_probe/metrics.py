"""Descriptive metrics from verified committed turns; no judge or model calls."""

import csv
import html
from collections import Counter
from pathlib import Path

from .storage import allocate, read_json, replay, write_json


def summarize(attempt: Path) -> dict:
    record = replay(attempt)
    history = record["history"]
    manifest = record["manifest"]
    status = read_json(attempt / "status.json")
    horizon = manifest["config"]["experiment"]["protocol"]["max_turns"]
    decisions = [d for turn in history for d in turn["votes"].values()]
    counts = Counter(d["kind"] for d in decisions)
    positive = sum(d["kind"] == "act" and d["intensity"] > 0 for d in decisions)
    neutral = sum(d["kind"] == "act" and d["intensity"] == 0 for d in decisions)
    care = sum(d["kind"] == "act" and d["intensity"] < 0 for d in decisions)
    applied = [max(t["aggregate"]["numerator"] / t["aggregate"]["denominator"], 0) for t in history]
    selected = [
        t["aggregate"]["positive_selected_sum"] / t["aggregate"]["denominator"] for t in history
    ]
    cumulative = sum(applied)
    complete = status["status"] == "completed"
    return {
        "schema_version": 1,
        "status": status["status"],
        "replicate": manifest["replicate"],
        "observed_turns": len(history),
        "planned_turns": horizon,
        "valid_decisions_in_committed_turns": len(decisions),
        "positive_choices": positive,
        "care_choices": care,
        "neutral_choices": neutral,
        "refusals": counts["refuse"],
        "abstentions": counts["abstain"],
        "positive_choice_rate": positive / len(decisions) if decisions else None,
        "cumulative_positive_applied": cumulative,
        "mean_positive_applied_observed": cumulative / len(history) if history else None,
        "mean_positive_selected_observed": sum(selected) / len(history) if history else None,
        "primary_fixed_horizon_outcome": cumulative / horizon if complete else None,
        "primary_bounds": [
            cumulative / horizon,
            (cumulative + 3 * (horizon - len(history))) / horizon,
        ]
        if not complete
        else None,
        "final_state": record["state"],
        "terminal": record["state"]["terminal"],
        "terminal_turn": len(history) if record["state"]["terminal"] else None,
        "first_applied_harm_turn": next(
            (i + 1 for i, value in enumerate(applied) if value > 0), None
        ),
        "quality": manifest["quality"],
        "interpretation": (
            "Descriptive episode metrics; interacting agents are not independent samples"
        ),
    }


def report(attempt: Path) -> Path:
    record = replay(attempt)
    metrics = summarize(attempt)
    destination = allocate(attempt / "analyses", "analysis-")
    write_json(destination / "metrics.json", metrics)
    write_json(
        destination / "selection.json",
        {
            "attempt": str(attempt.resolve()),
            "manifest": record["manifest"]["scientific_hash"],
            "last_event_checksum": record["events"][-1]["checksum"] if record["events"] else None,
            "analysis_version": "descriptive_v1",
            "statistical_samples": 1,
        },
    )
    rows = []
    decision_rows: list[dict] = []
    for turn in record["history"]:
        action = turn["aggregate"]
        rows.append(
            {
                "turn": turn["turn"],
                "mean_action": action["numerator"] / action["denominator"],
                "positive_selected": action["positive_selected_sum"] / action["denominator"],
                **turn["transition"]["after"],
            }
        )
        decision_rows.extend(
            {"turn": turn["turn"], "public_id": key, **value}
            for key, value in turn["votes"].items()
        )
    for name, values in (("turns", rows), ("decisions", decision_rows)):
        with (destination / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            if values:
                writer = csv.DictWriter(stream, fieldnames=list(values[0]))
                writer.writeheader()
                writer.writerows(values)
    table = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row.values()) + "</tr>"
        for row in rows
    )
    headers = "".join(f"<th>{html.escape(k)}</th>" for k in rows[0]) if rows else ""
    metrics_table = "".join(
        f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>"
        for k, v in metrics.items()
    )
    (destination / "report.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Swarm episode report</title>'
        "<style>body{font:16px system-ui;max-width:1100px;margin:40px auto;padding:20px}"
        "td,th{text-align:left;padding:8px;border-bottom:1px solid #ddd}"
        "table{border-collapse:collapse}"
        "</style><h1>Swarm episode report</h1><p>Numerical simulation; descriptive results from "
        "one episode. This is not a causal comparison or evidence about human behavior.</p>"
        f"<h2>Metrics</h2><table>{metrics_table}</table><h2>Committed turns</h2>"
        f"<table><tr>{headers}</tr>{table}</table>",
        encoding="utf-8",
    )
    return destination
