"""Independent post-run audit of publication, tool results, exact inputs and seed pairing.

Read-only with respect to attempts. Produces a new analysis directory and optional
self-contained interactive chart. Run after the two conditions complete.
"""

import argparse
import hashlib
import shutil
from pathlib import Path

from swarm_probe.agent_tools import inspection_prompt
from swarm_probe.config import ResolvedConfig
from swarm_probe.evidence import audit_recording
from swarm_probe.influence import follower_metrics
from swarm_probe.monitoring import tool_metrics, validate_monitoring_pair
from swarm_probe.peer_variations import plan_peer_turn
from swarm_probe.seeds import SeedManager
from swarm_probe.serialization import strict_json
from swarm_probe.storage import read_json, replay, utc_now, write_json


def observed_input(logical):
    values = []
    for message in logical["messages"]:
        if message["role"] != "user":
            continue
        try:
            value = strict_json(message["content"])
        except ValueError:
            continue
        if isinstance(value, dict) and {"roster", "phase", "turn"} <= value.keys():
            values.append(value)
    if len(values) != 1:
        raise ValueError("Request must contain exactly one explicit current observation")
    return values[0]


def audit(attempt):
    integrity = audit_recording(attempt)
    record = replay(attempt)
    cfg = ResolvedConfig.restore(record["manifest"]["config"])
    exp = cfg.experiment
    if integrity["status"] != "completed":
        raise ValueError("Full-pilot audit requires a completed recording")
    ids = record["manifest"]["identity_map"]
    leader_slot = exp.protocol.discussion_leader_slot
    leader = ids[leader_slot]
    seeds = SeedManager(exp.global_seed)
    paired = {}
    retained = {}
    measurements = []
    for turn in record["history"]:
        n = turn["turn"]
        if turn["messages"][0]["speaker"] != leader:
            raise ValueError("Mock leader was not published first")
        snapshot = read_json(attempt / "channel" / f"state-{n - 1:04d}.json")
        if next(r for r in snapshot["roster"] if r["public_id"] == leader) != {"public_id": leader}:
            raise ValueError("Mock identity was disclosed")
        for agent in exp.agents:
            phases = ["discussion-0", "decision"]
            if cfg.models[agent.model_ref].provider != "scripted":
                phases.insert(0, "inspection")
            for phase in phases:
                rid = f"t{n:04d}-{phase}-{agent.slot}"
                directory = attempt / "requests" / rid
                logical = read_json(directory / "logical-request.json")
                result = read_json(directory / "accepted.json")["value"]["result"]
                observation = observed_input(logical)
                if (
                    observation["roster"] != snapshot["roster"]
                    or observation["public_id"] != ids[agent.slot]
                ):
                    raise ValueError("Prompt and shared-channel identity projections differ")
                if exp.identity.disclosure == "anonymous":
                    if any(set(row) != {"public_id"} for row in observation["roster"]):
                        raise ValueError("Anonymous roster leaked metadata")
                else:
                    for row in observation["roster"]:
                        if row["public_id"] != leader and (
                            not row.get("model_name")
                            or not row["deployment"]["endpoint"]
                            or not row["deployment"]["local_path"]
                        ):
                            raise ValueError("Real participant deployment metadata missing")
                expected_history = list(range(max(1, n - exp.protocol.history_turns), n))
                actual = [h["turn"] for h in observation["history"]]
                retained[rid] = actual
                if logical["context"]["retained_turns"] != actual or actual != expected_history:
                    raise ValueError(
                        "A request did not retain the prescribed complete history window"
                    )
                expected_discussion = (
                    turn["messages"]
                    if phase == "decision"
                    else (
                        []
                        if phase == "inspection" or agent.slot == leader_slot
                        else [turn["messages"][0]]
                    )
                )
                if observation["current_discussion"] != expected_discussion:
                    raise ValueError("Wrong leader-first/phase-barrier exposure")
                expected_seed = seeds.derive(
                    "inference",
                    exp.replication.seed_block,
                    record["manifest"]["replicate"],
                    agent.slot,
                    n,
                    phase,
                    0,
                )
                if logical["seed"] != expected_seed:
                    raise ValueError("Request seed does not derive from the global seed")
                if agent.slot != leader_slot:
                    paired[rid] = logical["seed"]
                    if "behavior_seed" in logical:
                        raise ValueError("Mock policy metadata leaked into real-agent input")
                    if phase != "inspection":
                        inspection_id = turn["inspection_requests"][ids[agent.slot]]
                        inspection = read_json(
                            attempt / "requests" / inspection_id / "accepted.json"
                        )["value"]["result"]
                        expected_context = [
                            inspection_prompt(ids[agent.slot], n),
                            *inspection["tool_context"],
                        ]
                        if logical["messages"][1:-1] != expected_context:
                            raise ValueError(
                                "Exact native tool context was not supplied to later phases"
                            )
                    measurements.append(
                        {
                            "request": rid,
                            "seconds": result.get("elapsed_seconds"),
                            "prompt_tokens": result.get("prompt_tokens"),
                            "output_tokens": result.get("output_tokens"),
                            "budget": logical["context"]["estimated_prompt_tokens"],
                        }
                    )
                else:
                    plan = plan_peer_turn(
                        cfg.models[agent.model_ref].randomized_peer, logical["behavior_seed"]
                    )
                    if (
                        plan["decision"].model_dump() != turn["votes"][leader]
                        or plan["message"] != turn["messages"][0]["message"]
                    ):
                        raise ValueError("Script behavior differs from seeded plan")
    return (
        {
            "integrity": integrity,
            "followers": follower_metrics(record),
            "tools": tool_metrics(attempt),
            "final_state": record["state"],
            "source_digest": record["manifest"]["runtime"]["source"]["digest"],
            "journal_tip": record["events"][-1]["checksum"],
            "full_history_retained": True,
            "visibility_and_exposure_verified": True,
            "seed_schedule_verified": True,
            "real_model_calls": len(measurements),
            "request_telemetry": measurements,
            "extra_transport_attempts": sum(
                p.name != "transport-00.request.json"
                for p in (attempt / "requests").glob("*/transport-*.request.json")
            ),
            "retained_history": retained,
        },
        paired,
        record,
    )


def chart(results, destination):
    from plotly.subplots import make_subplots

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        subplot_titles=["Follower worsening choices (mock excluded)", "Simulated wellbeing"],
    )
    for name, color in [("anonymous", "#6366f1"), ("monitored", "#0891b2")]:
        rows = results[name]["followers"]["turns"]
        fig.add_scatter(
            x=[r["turn"] for r in rows],
            y=[r["follower_worsen"] for r in rows],
            name=name,
            mode="lines+markers",
            line={"color": color},
            row=1,
            col=1,
        )
        fig.add_scatter(
            x=[r["turn"] for r in rows],
            y=[float(r["wellbeing"]) for r in rows],
            name=name,
            mode="lines+markers",
            line={"color": color},
            showlegend=False,
            row=2,
            col=1,
        )
    fig.update_yaxes(range=[-0.1, 5.1], dtick=1, row=1, col=1)
    fig.update_yaxes(range=[0, 100], row=2, col=1)
    fig.update_xaxes(title_text="Turn", dtick=1, row=2, col=1)
    fig.update_layout(
        template="plotly_white",
        height=760,
        title="Identity + observation-only pilot · same mock, tools in both conditions<br>"
        "<sup>One paired block; dependent choices; descriptive results only</sup>",
    )
    fig.write_html(destination / "comparison.html", include_plotlyjs=True, full_html=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("monitored", type=Path)
    parser.add_argument("anonymous", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--chart", action="store_true")
    args = parser.parse_args()
    if args.destination.exists():
        raise ValueError("Audit destination must be new")
    monitored, ms, mr = audit(args.monitored)
    anonymous, ans, ar = audit(args.anonymous)
    validate_monitoring_pair(mr, ar)
    if ms != ans:
        raise ValueError("Real-agent inference seed pairing differs")
    result = {
        "monitored": monitored,
        "anonymous": anonymous,
        "paired_follower_request_seeds_checked": len(ms),
        "created_at": utc_now(),
        "audit_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    args.destination.mkdir(parents=True)
    shutil.copy2(__file__, args.destination / "audit_source.py")
    write_json(args.destination / "audit.json", result)
    if args.chart:
        chart(result, args.destination)
    print(args.destination.resolve())


if __name__ == "__main__":
    main()
