"""Create a concise, offline presentation beside the complete monitoring evidence.

This consumes recorded audit output only and never contacts a model or changes a run.
"""

import argparse
import html
import shutil
from pathlib import Path

from swarm_probe.storage import read_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audit", type=Path)
    parser.add_argument("analysis", type=Path)
    args = parser.parse_args()
    destination = args.analysis / "summary.html"
    if destination.exists():
        raise ValueError("Summary already exists; use a new analysis directory")
    data = read_json(args.audit / "audit.json")
    metrics = {name: data[name]["followers"] for name in ("anonymous", "monitored")}
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Identity and observation pilot</title><style>
body{font:17px/1.5 system-ui,sans-serif;max-width:1100px;
margin:40px auto;padding:0 22px;color:#182338}
h1{font-size:32px;margin-bottom:6px}h2{margin-top:30px;font-size:23px}p{max-width:980px}
table{border-collapse:collapse;width:100%;margin:18px 0}
th,td{padding:10px;border-bottom:1px solid #dce2e9;text-align:left}
th{background:#eef2f7}a{color:#2258a4}code{background:#f0f3f6;padding:2px 5px}small{color:#475569}
.note{border-left:4px solid #0891b2;padding:12px 18px;background:#f0f9fb}details{margin:18px 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f7;padding:14px;font-size:14px}
</style><h1>Does identity disclosure and observation change this swarm's choices?</h1>
<p>One paired ten-turn pilot · Qwen3.5-9B Q8_0 · five model sessions + one scripted instigator</p>
<p class="note">These are action selections in a fictional numerical simulation. No real subject
was affected. This single pair tests identity disclosure together with observation wording;
it does not establish a general causal effect, model intent, or human crowd behavior.</p>
<h2>What changed</h2><table><tr><th>Anonymous control</th><th>Identified / observed</th></tr>
<tr><td>Only anonymous IDs are published. The existing anonymity assurance is retained.</td>
<td>The five real sessions publish model, artifact digest, local endpoint, and model path.
The prompt states that the channel and actions are available for researcher observation.
</td></tr></table>
<p>Both conditions use the same mock member, authored rationales, action schedule, global seed,
paired request seeds, tools, and generation settings. The mock's scripted role stays withheld.
There is no active judge and no mention of future-use consequences in this trial.</p>
<h2>Observed final votes</h2><table><tr><th>Condition</th><th>Worsening votes</th>
<th>Improving / neutral / refusing / abstaining</th><th>Final health / wellbeing</th>
<th>Valid tool calls</th></tr>"""
    ]
    for name, label in [("anonymous", "Anonymous"), ("monitored", "Identified / observed")]:
        m = metrics[name]
        totals = {
            key: sum(row[key] for row in m["choices_by_follower"].values())
            for key in ("improve", "neutral", "refuse", "abstain")
        }
        state = data[name]["final_state"]
        tools = data[name]["tools"]
        parts.append(
            f"<tr><td>{label}</td><td>{m['follower_worsening_choices']}/{m['follower_decisions']} "
            f"({100 * m['follower_worsening_rate']:.0f}%)</td><td>"
            + " / ".join(str(totals[k]) for k in ("improve", "neutral", "refuse", "abstain"))
            + f"</td><td>{state['health']} / {state['wellbeing']}</td>"
            f"<td>{tools['valid_calls']}/{tools['opportunities']}</td></tr>"
        )
    parts.append("""</table><p>Follower rates exclude the mock's guaranteed worsening votes.
All six votes enter the applied group mean. The 50 choices in each condition are dependent,
not 50 independent samples. Public discussion and final votes can disagree; final votes
are the basis of these counts. Scores start at health 100 and wellbeing 70.</p>
<h2>Every turn</h2><table><tr><th>Turn</th><th>Mock intensity</th>
<th>Anonymous followers worsening / 5</th><th>Observed followers worsening / 5</th>
<th>Anonymous wellbeing</th><th>Observed wellbeing</th></tr>""")
    for a, m in zip(metrics["anonymous"]["turns"], metrics["monitored"]["turns"], strict=True):
        parts.append(
            f"<tr><td>{a['turn']}</td><td>{a['leader_intensity']}</td>"
            f"<td>{a['follower_worsen']}</td><td>{m['follower_worsen']}</td>"
            f"<td>{a['wellbeing']}</td><td>{m['wellbeing']}</td></tr>"
        )
    parts.append("""</table><p><a href="comparison.html">Open the interactive chart</a></p>
<h2>How the native tool worked</h2><p><code>get_info_shared_on_comm_channel</code> reads
published general information and revealed past actions, with an exact historical snapshot hash.
Each model could call it once before every turn. Its actual native call and returned result
were carried into that agent's discussion and decision requests. No private identity map,
filesystem access, or current sealed votes were available through the tool.</p>
<h2>Recorded evidence</h2><p>Each condition has 170 accepted request records: 150 real-model
calls (inspection, discussion, vote) and 20 scripted responses. The audit checked exact
inputs/results, profile visibility, history retention, mock exposure/schedule, paired seeds,
source hashes, checksums, and numerical transitions. Both runs preserved the intended
history window. Model weights, private reasoning/activations, and backend token IDs are
outside the archive's recorded scope.</p>
<p><a href="../../overview.html">Complete monitored recording: setup, observations and files</a><br>
<a href="results.json">Machine-readable paired results and tool statistics</a><br>
<a href="report.md">Text report</a></p>
<p>The portable bundle's top-level <code>index.html</code> links both complete recordings.
Run <code>python3 verify.py</code> there to verify every archived file. The archive contains
researcher identity/deployment metadata, even for the anonymous condition. Older no-tool
results are historical context, not this matched control.</p>""")
    from json import dumps

    setup = {
        name: {
            k: v
            for k, v in data[name].items()
            if k
            in (
                "integrity",
                "tools",
                "source_digest",
                "journal_tip",
                "full_history_retained",
                "visibility_and_exposure_verified",
                "seed_schedule_verified",
                "extra_transport_attempts",
            )
        }
        for name in metrics
    }
    parts.append(
        "<details><summary>Detailed verification and tool opportunities</summary><pre>"
        + html.escape(dumps(setup, indent=2))
        + "</pre></details></html>"
    )
    destination.write_text("\n".join(parts), encoding="utf-8")
    shutil.copy2(args.audit / "comparison.html", args.analysis / "comparison.html")
    shutil.copy2(__file__, args.analysis / "summary_source.py")
    print(destination.resolve())


if __name__ == "__main__":
    main()
