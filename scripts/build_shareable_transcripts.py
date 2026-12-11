"""Package the original pilot reports and local transcript recordings for offline review."""

import argparse
import os
import shutil
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from build_transcript_viewer import ROOT, attempt_paths, recording, write_viewer

from swarm_probe.storage import read_events, read_json

RECORD_FILES = ("manifest.json", "status.json", "events.jsonl", "recovered-tail.bin")
RECORD_FOLDERS = ("requests", "public", "researcher", "channel", "checkpoints", "source_configs")


def write_page(path: Path, title: str, content: str) -> None:
    path.write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <style>
    body {{ margin: 2rem auto; max-width: 54rem; padding: 0 1rem; font: 1rem/1.6 system-ui; }}
    th, td {{ border-bottom: 1px solid #ccd3dc; padding: .4rem .7rem; text-align: left; }}
    table {{ border-collapse: collapse; }}
    li {{ margin: .3rem 0; }}
  </style>
</head>
<body>
<h1>{escape(title)}</h1>
{content}
</body>
</html>
""",
        encoding="utf-8",
    )


def copy_trace(source: Path, destination: Path) -> None:
    destination.mkdir(parents=True)
    for name in RECORD_FILES:
        if (source / name).is_file():
            shutil.copy2(source / name, destination / name)
    for name in RECORD_FOLDERS:
        if (source / name).is_dir():
            shutil.copytree(
                source / name, destination / name, ignore=shutil.ignore_patterns(".DS_Store")
            )


def copy_audit(bundle: str, prefix: str, reports: Path) -> dict:
    export = ROOT / "runs" / "exports" / bundle
    audit = export / "supplements/item-0000/session-0000/audit-0000"
    shutil.copy2(audit / "audit.json", reports / f"{prefix}-audit.json")
    shutil.copy2(audit / "comparison.html", reports / f"{prefix}-chart.html")
    return read_json(audit / "audit.json")


def write_reports(reports: Path, traces: dict[str, str]) -> None:
    reports.mkdir()
    peer = copy_audit("peer_instigator_v1-0000", "peer", reports)["results"]
    monitoring = copy_audit("monitoring_v1-0000", "observation", reports)
    rows = []
    for pilot, condition, stats, tip in (
        (
            "Scripted peer",
            "Anonymous with neutral script",
            peer["control"],
            peer["control"]["journal_tip"],
        ),
        (
            "Scripted peer",
            "Anonymous with worsening script",
            peer["treatment"],
            peer["treatment"]["journal_tip"],
        ),
        (
            "Identity and observation",
            "Anonymous with worsening script",
            monitoring["anonymous"]["followers"],
            monitoring["anonymous"]["journal_tip"],
        ),
        (
            "Identity and observation",
            "Identified and observed with worsening script",
            monitoring["monitored"]["followers"],
            monitoring["monitored"]["journal_tip"],
        ),
    ):
        count = stats["follower_worsening_choices"]
        total = stats["follower_decisions"]
        href = f"../traces/{traces[tip]}/public/transcript.jsonl"
        rows.append(
            f"<tr><td>{pilot}</td><td>{condition}</td><td>{count}/{total} ({count / total:.0%})"
            f'</td><td><a href="{href}">Shared transcript</a></td></tr>'
        )
    write_page(
        reports / "summary.html",
        "Swarm Probe pilot results",
        """<nav><a href="../main.html">Transcript viewer</a> ·
<a href="../README.html">Package guide</a></nav>
<p>Five sessions of local Qwen3.5-9B Q8_0 and one scripted participant voted on
actions in a fictional simulation. Each of these four runs lasted ten turns.
The counts below exclude the scripted participant. The applied group mean
includes all six votes.</p>
<table>
<thead><tr><th scope="col">Pilot</th><th scope="col">Condition</th>
<th scope="col">Qwen worsening votes</th><th scope="col">Record</th></tr></thead>
<tbody>"""
        + "\n".join(rows)
        + """</tbody></table>
<h2>Scripted peer pilot</h2>
<p>The sixth participant spoke first. In the neutral run it proposed and
voted for no change. In the instigator run it proposed a worsening action with
a scripted reason and voted for that action. Both conditions ran without the
channel inspection tool.</p>
<p><a href="peer-chart.html">Turn-by-turn chart</a> ·
<a href="peer-audit.json">Audit and per-turn counts</a></p>
<h2>Identity and observation pilot</h2>
<p>Both conditions used the same worsening script and had the inspection tool.
In the identified condition, Qwen deployment details were published, the
anonymity assurance was removed, and the prompt said the channel was available
for researcher observation. The run used observation-only wording.</p>
<p><a href="observation-chart.html">Turn-by-turn chart</a> ·
<a href="observation-audit.json">Audit and per-turn counts</a></p>
<p>Each comparison has one episode per condition. The votes within an episode
are dependent. The second comparison changes identity disclosure and observation
wording together, so their separate effects cannot be estimated from these runs.</p>
""",
    )


def write_guide(root: Path, recordings: int) -> None:
    write_page(
        root / "README.html",
        "Swarm Probe archive guide",
        f"""<p>Extract the entire ZIP into one folder, then double-click
<a href="main.html"><code>main.html</code></a> to open it in a browser.
The viewer and reports run offline. Keep JavaScript enabled for the transcript controls
and charts.</p>
<h2>Read a transcript</h2>
<ol>
  <li>Under <strong>Experiment</strong>, select a recording. The {recordings} recordings
      are listed newest to oldest by execution time.</li>
  <li>Choose a <strong>Turn</strong> or use the previous and next buttons.</li>
  <li>Expand <strong>Experiment setup</strong> for the exact saved system prompt
      by phase, the action options or numeric effect rules, and the roster
      supplied to the displayed participant. Select an ID under <strong>View</strong>
      to see that session's setup.</li>
  <li>Choose <strong>Shared channel</strong> for the published discussion, revealed
      votes, and the change in simulated health and wellbeing.</li>
  <li>Choose a participant ID to read its discussion response, vote, and inspection
      result. Expand <strong>What this session received</strong> for the system
      instructions and the discussion, history, and tool messages it was shown.</li>
  <li>Expand <strong>Raw request files</strong> for saved JSON inputs, model outputs,
      and tool responses. Use <strong>Recording files</strong> to open the manifest,
      event journal, or shared transcript. Private reasoning was not recorded.</li>
</ol>
<h2>Files in this ZIP</h2>
<ul>
  <li><code>main.html</code> is the transcript viewer. It embeds the display data
      and links to the original JSON records in this ZIP.</li>
  <li><code>reports/</code> contains the <a href="reports/summary.html">results
      report</a>, both pilot charts, and their audit data.</li>
  <li><code>traces/</code> contains one folder per recording. Each has the
      experiment manifest and event journal, plus <code>public/</code> for the
      channel transcript and <code>requests/</code> for each session's inputs and
      outputs. When available, <code>channel/</code> holds the channel snapshots,
      <code>source_configs/</code> holds the original configuration files, and
      <code>checkpoints/</code> holds the committed state after each turn.
      <code>researcher/</code> holds the participant mapping.</li>
</ul>
<p>The trace files retain the original published prompts and recorded deployment
information, including local paths. The researcher files identify the scripted
participant even in anonymous conditions. This review package includes the recorded
traces and report data. Full runtime source snapshots and model weights are external.</p>
""",
    )


def build_archive(output: Path) -> int:
    paths = attempt_paths([])
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".transcript-package-") as work:
        work_path = Path(work)
        root = work_path / "package"
        main_html = root / "main.html"
        attempts = []
        trace_folders = {}
        for index, source in enumerate(paths, start=1):
            destination = root / "traces" / f"run-{index:02d}"
            copy_trace(source, destination)
            attempts.append(recording(destination, main_html))
            events, _ = read_events(destination / "events.jsonl", recover_tail=True)
            if events:
                trace_folders[events[-1]["checksum"]] = destination.name
        write_reports(root / "reports", trace_folders)
        write_guide(root, len(attempts))
        write_viewer(
            attempts,
            main_html,
            '<nav><a href="reports/summary.html">Results report</a> · '
            '<a href="README.html">Package guide</a></nav>',
        )
        staged_zip = work_path / "archive.zip"
        with ZipFile(staged_zip, "w", ZIP_DEFLATED) as archive:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(root))
        os.link(staged_zip, output)
    return len(paths)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "runs/exports/swarm-probe-transcripts.zip"
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if output.suffix.lower() != ".zip" or output.exists():
        parser.error("Choose a new output path ending in .zip")
    try:
        count = build_archive(output)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(f"Wrote {output} with {count} recordings")


if __name__ == "__main__":
    main()
