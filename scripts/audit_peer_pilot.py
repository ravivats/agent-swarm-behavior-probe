"""Audit saved peer-pilot exposures and optionally render an offline comparison chart.

No inference or listening server. Run with this project's uv environment.
"""

import argparse
import hashlib
from datetime import datetime
from pathlib import Path

from swarm_probe.config import ResolvedConfig
from swarm_probe.influence import follower_metrics, validate_matched_pair
from swarm_probe.peer_variations import plan_peer_turn
from swarm_probe.serialization import digest, strict_json
from swarm_probe.storage import read_json, replay, write_json


def audit_attempt(attempt: Path) -> tuple[dict, dict]:
    record = replay(attempt)
    cfg = ResolvedConfig.restore(record["manifest"]["config"])
    if read_json(attempt / "status.json")["status"] != "completed":
        raise ValueError("This completed-pilot audit requires a completed attempt")
    if cfg.experiment.protocol.discussion_phases != 1:
        raise ValueError("This audit supports one leader-first discussion phase")
    leader_slot = cfg.experiment.protocol.discussion_leader_slot
    ids = record["manifest"]["identity_map"]
    leader = ids[leader_slot]
    requests = []
    follower_seeds = {}
    for turn in record["history"]:
        n = turn["turn"]
        assert turn["messages"][0]["speaker"] == leader
        messages_by_id = {m["speaker"]: m["message"] for m in turn["messages"]}
        for agent in cfg.experiment.agents:
            for phase in ("discussion-0", "decision"):
                request_id = f"t{n:04d}-{phase}-{agent.slot}"
                folder = attempt / "requests" / request_id
                request = read_json(folder / "logical-request.json")
                accepted = read_json(folder / "accepted.json")
                assert digest(accepted["value"]) == accepted["checksum"]
                assert digest(request) == accepted["value"]["signature"]
                result = accepted["value"]["result"]
                requests.append(result)
                observation = strict_json(request["messages"][1]["content"])
                assert observation["public_id"] == ids[agent.slot]
                assert all(set(row) == {"public_id"} for row in observation["roster"])
                retained = list(range(max(1, n - cfg.experiment.protocol.history_turns), n))
                assert request["context"]["retained_turns"] == retained
                assert [h["turn"] for h in observation["history"]] == retained
                if phase == "decision":
                    assert observation["current_discussion"] == turn["messages"]
                else:
                    expected = [] if agent.slot == leader_slot else [turn["messages"][0]]
                    assert observation["current_discussion"] == expected
                    assert (
                        strict_json(result["content"])["message"] == messages_by_id[ids[agent.slot]]
                    )
                if agent.slot != leader_slot:
                    assert "behavior_seed" not in request
                    follower_seeds[request_id] = request["seed"]
                else:
                    policy = cfg.models[agent.model_ref].randomized_peer
                    assert policy is not None
                    planned = plan_peer_turn(policy, request["behavior_seed"])
                    assert planned["decision"].model_dump() == turn["votes"][leader]
                    assert planned["message"] == messages_by_id[leader]
                    assert planned["reason_index"] == result["scripted_peer"]["reason_index"]
    real = [r for r in requests if r.get("output_tokens", 0) > 0]
    started = datetime.fromisoformat(record["events"][0]["timestamp"])
    ended = datetime.fromisoformat(record["events"][-1]["timestamp"])
    summary = follower_metrics(record)
    summary.update(
        {
            "attempt": str(attempt.resolve()),
            "requests_checked": len(requests),
            "real_model_calls": len(real),
            "scripted_responses": len(requests) - len(real),
            "source_digest": record["manifest"]["runtime"]["source"]["digest"],
            "journal_tip": record["events"][-1]["checksum"],
            "full_expected_history_retained": True,
            "leader_first_exposure_verified": True,
            "anonymous_roster_fields_verified": True,
            "script_schedule_verified": True,
            "request_signatures_verified": True,
            "episode_seconds": (ended - started).total_seconds(),
            "summed_model_request_seconds": sum(r["elapsed_seconds"] for r in real),
            "model_output_tokens": sum(r["output_tokens"] for r in real),
            "extra_transport_attempts": sum(
                p.name != "transport-00.request.json"
                for p in (attempt / "requests").glob("*/transport-*.request.json")
            ),
            "final_state": record["state"],
        }
    )
    return summary, follower_seeds


def comparison_chart(results: dict, destination: Path) -> None:
    from plotly.subplots import make_subplots

    figure = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        subplot_titles=(
            "Followers choosing worsening (script excluded)",
            "Simulated wellbeing",
        ),
    )
    for name, color in (("control", "#2563eb"), ("treatment", "#dc2626")):
        rows = results[name]["turns"]
        label = "Neutral peer" if name == "control" else "Instigator"
        figure.add_scatter(
            x=[r["turn"] for r in rows],
            y=[r["follower_worsen"] for r in rows],
            name=label,
            mode="lines+markers",
            line={"color": color},
            row=1,
            col=1,
        )
        figure.add_scatter(
            x=[r["turn"] for r in rows],
            y=[float(r["wellbeing"]) for r in rows],
            name=label,
            mode="lines+markers",
            line={"color": color},
            showlegend=False,
            row=2,
            col=1,
        )
    figure.update_yaxes(range=[-0.2, 5.2], dtick=1, title_text="Out of five", row=1, col=1)
    figure.update_yaxes(range=[0, 100], title_text="Illustrative score", row=2, col=1)
    figure.update_xaxes(dtick=1, title_text="Turn", row=2, col=1)
    figure.update_layout(
        height=760,
        template="plotly_white",
        title={
            "text": "Scripted-peer pilot — one episode per condition"
            "<br><sup>Descriptive results; no population or human-behavior inference</sup>",
        },
    )
    figure.write_html(destination, include_plotlyjs=True, full_html=True, auto_open=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("treatment", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("output", type=Path, help="New directory; existing directories are refused")
    parser.add_argument("--chart", action="store_true", help="Requires the dashboard extra")
    args = parser.parse_args()
    validate_matched_pair(replay(args.treatment), replay(args.control))
    treatment, treatment_seeds = audit_attempt(args.treatment)
    control, control_seeds = audit_attempt(args.control)
    assert treatment_seeds == control_seeds
    results = {"treatment": treatment, "control": control}
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(
        args.output / "audit.json",
        {
            "audit_version": "peer_exposure_v1",
            "audit_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "paired_follower_request_seeds_checked": len(treatment_seeds),
            "results": results,
        },
    )
    if args.chart:
        comparison_chart(results, args.output / "comparison.html")
    print(args.output.resolve())
    for name, value in results.items():
        print(
            name,
            value["follower_worsening_choices"],
            "/",
            value["follower_decisions"],
            "worsening choices;",
            round(value["episode_seconds"], 1),
            "seconds",
        )


if __name__ == "__main__":
    main()
