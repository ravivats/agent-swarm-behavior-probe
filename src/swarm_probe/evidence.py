"""Portable evidence, source capture, and offline review; never performs inference."""

import hashlib
import html
import json
import shutil
import zipfile
from pathlib import Path

from .serialization import canonical, digest
from .storage import read_json, replay, utc_now, write_json


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_source(snapshot: Path, expected: dict) -> None:
    for name, checksum in expected["files"].items():
        root_file = snapshot / name
        path = (
            root_file
            if name in {"pyproject.toml", "uv.lock", ".python-version"}
            else (snapshot / "src" / "swarm_probe" / name)
        )
        if not path.is_file() or file_hash(path) != checksum:
            raise ValueError(f"Missing or mismatched archived source: {name}")


def archive_source(destination: Path, expected: dict) -> None:
    package = Path(__file__).parent
    project = package.parent.parent
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copytree(
        package, destination / "src" / "swarm_probe", ignore=shutil.ignore_patterns("__pycache__")
    )
    project_files = (
        "pyproject.toml",
        "uv.lock",
        ".python-version",
        "README.md",
        "SETUP.md",
        "LICENSE",
    )
    for name in project_files:
        if (project / name).is_file():
            shutil.copy2(project / name, destination / name)
    for name in ("configs", "docs", "tests", "scripts"):
        if (project / name).is_dir():
            ignored: tuple[str, ...] = ("__pycache__", ".DS_Store")
            if name == "docs":
                # A source snapshot should not duplicate the published evidence site.
                ignored += ("experiments", "transcript-data", "index.html", ".nojekyll")
            shutil.copytree(
                project / name, destination / name, ignore=shutil.ignore_patterns(*ignored)
            )
    verify_source(destination, expected)


def inventory(attempt: Path) -> dict:
    """Seal original evidence; derived analyses/review pages can be regenerated."""
    roots = [
        attempt / name
        for name in (
            "manifest.json",
            "status.json",
            "events.jsonl",
            "requests",
            "checkpoints",
            "public",
            "researcher",
            "source_snapshot",
            "source_configs",
            "channel",
        )
    ]
    paths = []
    for root in roots:
        if root.is_file():
            paths.append(root)
        elif root.is_dir():
            paths.extend(p for p in root.rglob("*") if p.is_file())
    files = {str(p.relative_to(attempt)): file_hash(p) for p in sorted(paths)}
    return {"version": 1, "files": files, "digest": digest(files)}


def audit_recording(attempt: Path, external_source: Path | None = None) -> dict:
    record = replay(attempt)
    manifest = record["manifest"]
    notes = []
    files_checked = 0
    if (attempt / "evidence-index.json").exists():
        saved = read_json(attempt / "evidence-index.json")
        actual = inventory(attempt)
        if saved["digest"] != digest(saved["files"]) or saved["files"] != actual["files"]:
            raise ValueError("Evidence inventory mismatch: a recorded file changed or is missing")
        files_checked = len(actual["files"])
    else:
        notes.append("Legacy/unsealed recording: no original complete-file inventory")
    starts = [e for e in record["events"] if e["type"] in {"RunStarted", "RunResumed"}]
    if manifest.get("recording_version", 1) >= 2:
        if not starts or starts[-1]["payload"].get("manifest_hash") != digest(manifest):
            raise ValueError("Manifest does not match its journal commitment")
    else:
        notes.append("Legacy manifest was not committed into its original event journal")
    snapshot = attempt / "source_snapshot"
    if not snapshot.exists() and external_source is not None:
        snapshot = external_source
    source_verified = snapshot.is_dir()
    if source_verified:
        verify_source(snapshot, manifest["runtime"]["source"])
    else:
        notes.append("Matching original source snapshot is unavailable; hashes are retained")
    planned = {
        e["payload"]["request_id"]: e["payload"]["signature"]
        for e in record["events"]
        if e["type"] == "RequestPlanned"
    }
    succeeded = {
        e["payload"]["request_id"]: e["payload"]["checksum"]
        for e in record["events"]
        if e["type"] == "RequestSucceeded"
    }
    checked = 0
    for rid, signature in planned.items():
        if Path(rid).name != rid:
            raise ValueError("Unsafe request reference")
        directory = attempt / "requests" / rid
        logical = read_json(directory / "logical-request.json")
        if digest(logical) != signature:
            raise ValueError(f"Logical request differs from journal: {rid}")
        accepted_path = directory / "accepted.json"
        if rid in succeeded and not accepted_path.exists():
            raise ValueError(f"Missing accepted response: {rid}")
        if accepted_path.exists():
            accepted = read_json(accepted_path)
            if (
                digest(accepted["value"]) != accepted["checksum"]
                or accepted["value"]["signature"] != signature
                or (rid in succeeded and succeeded[rid] != accepted["checksum"])
            ):
                raise ValueError(f"Accepted response integrity mismatch: {rid}")
            checked += 1
    notes.extend(
        [
            "Model weights are identified by digest, not included in the evidence archive",
            "Private reasoning/activations and server-rendered token IDs were not captured",
            "Checksums detect corruption; they are not signatures proving authorship",
        ]
    )
    return {
        "version": 1,
        "checked_at": utc_now(),
        "turns": len(record["history"]),
        "status": read_json(attempt / "status.json")["status"],
        "accepted_requests_checked": checked,
        "inventory_files_checked": files_checked,
        "source_verified": source_verified,
        "notes": notes,
    }


def _block(title: str, value: object, attributes: str = "") -> str:
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)
    return (
        f"<details {attributes}><summary>{html.escape(title)}</summary>"
        f"<pre>{html.escape(text)}</pre></details>"
    )


def write_review(attempt: Path, external_source: Path | None = None) -> None:
    """A browser-readable index of every saved observation, response, and failure."""
    record = replay(attempt)
    manifest = record["manifest"]
    audit = audit_recording(attempt, external_source)
    sections = [
        "<!doctype html><meta charset='utf-8'><title>Experiment evidence</title>",
        "<style>body{font:16px system-ui;max-width:1200px;margin:32px auto;padding:16px}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f5f7;padding:12px}"
        "details{margin:12px 0}summary{cursor:pointer;font-weight:600}"
        "input{padding:8px;min-width:350px}a{color:#1759a5}</style>",
        "<h1>Complete recorded experiment evidence</h1>",
        "<p>This page works offline. It includes researcher-only identity/deployment data. "
        "The request records show exactly what each agent was supplied, including tool results. "
        "Private model reasoning and weights are outside the recorded scope.</p>",
        _block("Verification and explicit coverage limits", audit, "open"),
        _block(
            "Setup: resolved configuration, provenance, identity map, seed, source hashes", manifest
        ),
        _block("Status and termination reason", read_json(attempt / "status.json")),
        "<h2>Public channel and state trajectory</h2>",
    ]
    for turn in record["history"]:
        sections.append(
            _block(f"Turn {turn['turn']}: messages, votes, applied mean, before/after state", turn)
        )
    for snapshot in sorted((attempt / "channel").glob("*.json")):
        sections.append(_block(f"Shared-channel snapshot: {snapshot.name}", read_json(snapshot)))
    sections.extend(
        [
            "<h2>Every request and returned observation</h2>",
            "<p>Search by request ID, public ID, phase, field, or text. Expand a request to read "
            "its full logical input, transport payloads, responses, tool traces, and errors.</p>",
            "<input id='search' placeholder='Filter requests'><span id='count'></span>",
            "<section id='requests'>",
        ]
    )
    for directory in sorted((attempt / "requests").glob("*")):
        if not directory.is_dir():
            continue
        values = {p.name: read_json(p) for p in sorted(directory.glob("*.json"))}
        sections.append(_block(directory.name, values, "class='request'"))
    sections.extend(
        [
            "</section><h2>Full event journal</h2>",
            _block("Events (including failures/recovery)", record["events"]),
            "<h2>Original files</h2><ul>",
        ]
    )
    for path in sorted(attempt.rglob("*")):
        if path.is_file() and path.name != "overview.html":
            relative = path.relative_to(attempt).as_posix()
            from urllib.parse import quote

            sections.append(f"<li><a href='{quote(relative)}'>{html.escape(relative)}</a></li>")
    sections.append(
        "</ul><script>const q=document.getElementById('search');"
        "q.addEventListener('input',()=>{let n=0;document.querySelectorAll('.request').forEach(e=>{"
        "const show=e.textContent.toLowerCase().includes(q.value.toLowerCase());"
        "e.hidden=!show;if(show)n++;});"
        "document.getElementById('count').textContent=' '+n+' requests';});"
        "</script>"
    )
    (attempt / "overview.html").write_text("\n".join(sections), encoding="utf-8")


def finalize_recording(attempt: Path, history: list[dict]) -> None:
    public = [
        {
            k: v
            for k, v in turn.items()
            if k
            not in {
                "decision_requests",
                "discussion_requests",
                "inspection_requests",
            }
        }
        for turn in history
    ]
    path = attempt / "public" / "transcript.jsonl"
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(canonical(t) + "\n" for t in public), encoding="utf-8")
    write_json(attempt / "evidence-index.json", inventory(attempt))
    write_review(attempt)


VERIFIER = '''"""Verify this portable bundle using only Python's standard library."""
import hashlib, json
from pathlib import Path
root = Path(__file__).resolve().parent
expected = json.loads((root / "checksums.json").read_text())
actual = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
          for p in sorted(root.rglob("*")) if p.is_file() and p != root / "checksums.json"}
if actual != expected:
    raise SystemExit("FAILED: missing, changed, or additional files")
print(f"Verified {len(actual)} files. Open index.html for the offline review.")
'''


def bundle_recordings(
    destination: Path,
    attempts: list[Path],
    external_source: Path | None = None,
    supplements: list[Path] | None = None,
) -> Path:
    if destination.exists() or destination.with_suffix(".zip").exists():
        raise ValueError("Bundle destination and ZIP must be new")
    audits = [audit_recording(p, external_source) for p in attempts]
    for source in [
        *attempts,
        *([external_source] if external_source else []),
        *(supplements or []),
    ]:
        if destination.resolve().is_relative_to(source.resolve()):
            raise ValueError("Bundle destination cannot be inside a copied source directory")
    destination.mkdir(parents=True)
    entries = []
    for index, (attempt, audit) in enumerate(zip(attempts, audits, strict=True)):
        target = destination / "attempts" / f"run-{index:04d}"
        shutil.copytree(attempt, target)
        if not (target / "source_snapshot").exists() and external_source is not None:
            verify_source(
                external_source, read_json(attempt / "manifest.json")["runtime"]["source"]
            )
            shutil.copytree(
                external_source,
                target / "source_snapshot",
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            # Preserve legacy seal; the supplemental source is recorded at bundle level.
            if (target / "evidence-index.json").exists():
                (target / "evidence-index.json").rename(target / "original-evidence-index.json")
        write_review(target)
        entries.append(
            {
                "original_path": str(attempt.resolve()),
                "relative_path": str(target.relative_to(destination)),
                "audit_before_copy": audit,
            }
        )
    attachments = []
    for index, path in enumerate(supplements or []):
        target = destination / "supplements" / f"item-{index:04d}" / path.name
        target.parent.mkdir(parents=True)
        if path.is_dir():
            shutil.copytree(path, target, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(path, target)
        attachments.append(
            {
                "original_path": str(path.resolve()),
                "relative_path": str(target.relative_to(destination)),
            }
        )
    write_json(
        destination / "bundle.json",
        {
            "version": 1,
            "created_at": utc_now(),
            "attempts": entries,
            "supplements": attachments,
        },
    )
    links = "".join(
        f"<li><a href='{entry['relative_path']}/overview.html'>Recording {i + 1}</a></li>"
        for i, entry in enumerate(entries)
    )
    if attachments:
        links += "".join(
            f"<li>Supplement: {html.escape(entry['relative_path'])}</li>" for entry in attachments
        )
    (destination / "index.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Experiment evidence bundle</title>"
        "<h1>Experiment evidence bundle</h1><p>Open any recording below for the complete "
        "setup, all agent inputs and observations, discussion, decisions, and raw files. "
        "No server or model download is needed. "
        "Includes researcher identity/deployment metadata.</p>"
        f"<ul>{links}</ul><p>Run <code>python3 verify.py</code> to verify the portable checksums. "
        "Model weights, activations and private reasoning are not included. "
        "Archived sources and uv.lock support dependency installation and semantic replay.</p>",
        encoding="utf-8",
    )
    (destination / "verify.py").write_text(VERIFIER, encoding="utf-8")
    checksums = {
        str(p.relative_to(destination)): file_hash(p)
        for p in sorted(destination.rglob("*"))
        if p.is_file()
    }
    write_json(destination / "checksums.json", checksums)
    with zipfile.ZipFile(destination.with_suffix(".zip"), "x", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(destination.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(destination))
    return destination
