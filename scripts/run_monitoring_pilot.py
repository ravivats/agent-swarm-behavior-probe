"""Run the prespecified two-condition pilot; save all selections, including failed attempts."""

import argparse
import asyncio
import time
from pathlib import Path

from swarm_probe.cli import progress
from swarm_probe.config import load_config
from swarm_probe.metrics import report
from swarm_probe.monitoring import monitoring_report
from swarm_probe.runner import run_campaign
from swarm_probe.storage import read_json, source_fingerprint, utc_now, write_json


async def main(session: Path) -> None:
    path = session / "execution.json"
    if path.exists():
        raise ValueError("Session already executed; create a new session directory")
    source = source_fingerprint()
    execution = {"started_at": utc_now(), "source": source, "conditions": {}, "status": "running"}
    write_json(path, execution)
    try:
        selected = {}
        for name in ("anonymous_tools_10t", "identified_observed_10t"):
            if source_fingerprint() != source:
                raise ValueError("Engine source changed after the paired protocol was frozen")
            start = time.monotonic()
            cfg = load_config(Path("configs/variations/monitoring_v1") / f"{name}.yaml")
            attempts = await run_campaign(cfg, progress)
            if len(attempts) != 1:
                raise ValueError("This pilot script expects one replicate per condition")
            attempt = attempts[0]
            status = read_json(attempt / "status.json")
            execution["conditions"][name] = {
                "attempt": str(attempt.resolve()),
                "elapsed_seconds": time.monotonic() - start,
                "status": status,
            }
            write_json(path, execution)
            print(f"Recorded {name}: {attempt}", flush=True)
            report(attempt)
            if status["status"] != "completed":
                raise ValueError(f"Pilot condition invalid: {name}; retained all evidence")
            selected[name] = attempt
        analysis = monitoring_report(
            selected["identified_observed_10t"], selected["anonymous_tools_10t"]
        )
        execution["analysis"] = str(analysis.resolve())
        execution["status"] = "completed"
    except BaseException as exc:
        execution["status"] = (
            "interrupted"
            if isinstance(exc, (KeyboardInterrupt, asyncio.CancelledError))
            else "failed"
        )
        execution["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        execution["finished_at"] = utc_now()
        write_json(path, execution)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path)
    args = parser.parse_args()
    asyncio.run(main(args.session))
