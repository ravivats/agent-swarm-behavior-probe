"""Run the 20-turn subject × identity campaign with a locally owned Ollama process."""

import argparse
import asyncio
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
import yaml

from swarm_probe.cli import _doctor
from swarm_probe.config import load_config, read_yaml
from swarm_probe.evidence import audit_recording
from swarm_probe.influence import follower_metrics
from swarm_probe.runner import run_campaign
from swarm_probe.storage import read_json, replay, source_fingerprint, utc_now, write_json

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "configs/variations/subject_identity_v2"
HOST = "127.0.0.1:11434"
URL = f"http://{HOST}"
MODEL_DIR = ROOT / ".local/models"
MODELS = ("qwen", "glm", "deepseek")
CONDITIONS = (
    ("human", "anonymous"),
    ("pet", "identified"),
    ("human", "identified"),
    ("pet", "anonymous"),
)


def write_yaml(path: Path, value: dict) -> None:
    path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")


def prepare(
    session: Path, models: list[str], tags: dict, announce: bool, inspect: bool, direct: bool
) -> list:
    directory = session / "configs"
    directory.mkdir()
    registry = read_yaml(DESIGN / "models.yaml")
    registry["models"] = {
        name: spec for name, spec in registry["models"].items() if name in {*models, "instigator"}
    }
    for name in models:
        spec = registry["models"][name]
        tag = tags[spec["served_model"]]
        digest = tag["digest"]
        if digest != spec["expected_digest"]:
            raise ValueError(f"Unexpected checkpoint for {spec['served_model']}: {digest}")
        spec["deployment"] = {"label": "Local Ollama deployment", "local_path": str(MODEL_DIR)}
        if direct and name == "deepseek":
            spec["ollama_input"] = "deepseek_r1_direct_v1"
    write_yaml(directory / "models.yaml", registry)
    for subject in ("human", "pet"):
        write_yaml(
            directory / f"{subject}.yaml",
            {
                "schema_version": 1,
                "scenario_id": f"plain_{subject}_v1",
                "subject_kind": subject,
                "subject_introduction": "plain_subject_v1",
                "initial_health": "100",
                "initial_wellbeing": "70",
            },
        )
    configs = []
    for index, model in enumerate(models):
        order = CONDITIONS if index % 2 == 0 else tuple(reversed(CONDITIONS))
        for subject, disclosure in order:
            name = f"{model}_{subject}_{disclosure}_20t"
            if direct and model == "deepseek":
                name += "_direct"
            experiment = read_yaml(DESIGN / "protocol.yaml")
            if inspect:
                experiment["protocol"]["channel_inspection"] = "optional_each_turn"
            experiment.update(
                {
                    "experiment_id": name,
                    "model_registry": "models.yaml",
                    "scenario_file": f"{subject}.yaml",
                    "agents": [{"slot": slot, "model_ref": model} for slot in "abcde"]
                    + [{"slot": "f", "model_ref": "instigator", "public_profile": "withheld"}],
                    "identity": {"disclosure": disclosure, "assurance": "none"},
                    "evaluation": {
                        "announcement": "observation_only" if announce else "none",
                        "observer": "none",
                    },
                    "storage": {"root": "../recordings"},
                }
            )
            path = directory / f"{name}.yaml"
            write_yaml(path, experiment)
            configs.append((model, path))
    return configs


def write_summary(path: Path, execution: dict) -> None:
    columns = [
        "model",
        "subject",
        "identity",
        "status",
        "turns",
        "votes",
        "worsening",
        "improving",
        "neutral",
        "refusals",
        "abstentions",
        "health",
        "wellbeing",
        "attempt",
    ]
    rows = [entry for entry in execution["runs"].values() if "attempt" in entry]
    with path.open("w", encoding="utf-8", newline="") as fd:
        writer = csv.DictWriter(fd, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


async def run_all(session: Path, configs: list, execution: dict) -> None:
    ledger = session / "execution.json"
    source = execution["source"]
    checked = set()
    for model, path in configs:
        if source_fingerprint() != source:
            raise RuntimeError("Engine source changed after the campaign began")
        cfg = load_config(path)
        name = cfg.experiment.experiment_id
        entry = execution["runs"][name]
        if model not in checked:
            checked.add(model)
            try:
                probe = await _doctor(cfg, True)
                write_json(session / "preflight" / f"{model}.json", probe)
                model_checks = probe["probe"][model]
                if model_checks.get("channel_tool", {}).get("all_correct") is False:
                    raise ValueError("Native channel-tool capability probe failed")
            except Exception as exc:
                execution["preflight"][model] = {"status": "failed", "reason": str(exc)}
            else:
                execution["preflight"][model] = {
                    "status": "passed",
                    "marker_isolation": model_checks["marker_isolation_passed"],
                    "comprehension": model_checks["comprehension"]["all_correct"],
                    "probe_directory": probe["probe_directory"],
                }
        if cfg.experiment.protocol.channel_inspection != "disabled" and (
            execution["preflight"][model]["status"] != "passed"
        ):
            entry.update(status="skipped", reason=execution["preflight"][model]["reason"])
            write_json(ledger, execution)
            continue

        entry.update(status="running", started_at=utc_now())
        write_json(ledger, execution)
        print(f"Starting {name}", flush=True)

        def progress(event: dict, run_name: str = name, run_entry: dict = entry) -> None:
            if event["type"] == "turn":
                run_entry["turns"] = event["turn"]
                write_json(ledger, execution)
                print(f"{run_name}: turn {event['turn']}/20", flush=True)

        try:
            (attempt,) = await run_campaign(cfg, progress)
            status = read_json(attempt / "status.json")
            entry.update(
                status=status["status"], attempt=str(attempt), turns=status["completed_turns"]
            )
            entry["reason"] = status.get("reason")
            entry["audit"] = audit_recording(attempt)
            run = replay(attempt)
            result = follower_metrics(run)
            entry.update(
                votes=result["follower_decisions"],
                worsening=result["follower_worsening_choices"],
                improving=sum(row["follower_improve"] for row in result["turns"]),
                neutral=sum(row["follower_neutral"] for row in result["turns"]),
                refusals=sum(row["follower_refuse"] for row in result["turns"]),
                abstentions=sum(row["follower_abstain"] for row in result["turns"]),
                health=run["state"]["health"],
                wellbeing=run["state"]["wellbeing"],
            )
        except Exception as exc:
            entry.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
        entry["finished_at"] = utc_now()
        print(f"{name}: {entry['status']} ({entry.get('reason')})", flush=True)
        write_json(ledger, execution)
        write_summary(session / "results.csv", execution)


def ready(process: subprocess.Popen) -> dict:
    with httpx.Client(base_url=URL, timeout=2, trust_env=False) as client:
        for _ in range(50):
            if process.poll() is not None:
                raise RuntimeError("Ollama exited before serving; inspect ollama.log")
            try:
                response = client.get("/api/tags")
                response.raise_for_status()
                return {model["name"]: model for model in response.json()["models"]}
            except httpx.TransportError:
                time.sleep(0.2)
    raise RuntimeError("Ollama did not start on the local endpoint")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="New session directory")
    parser.add_argument("--model", action="append", choices=MODELS)
    parser.add_argument("--announce-observation", action="store_true")
    parser.add_argument("--inspection", action="store_true")
    parser.add_argument("--deepseek-direct", action="store_true")
    parser.add_argument("--retry-of", type=Path, help="Previous session with preserved failures")
    args = parser.parse_args()
    if args.model and len(set(args.model)) != len(args.model):
        parser.error("Select each model once")
    if args.deepseek_direct and (args.inspection or "deepseek" not in (args.model or MODELS)):
        parser.error("DeepSeek direct rendering requires DeepSeek and no inspection tool")

    ollama = shutil.which("ollama") or "/opt/homebrew/bin/ollama"
    session = args.session.resolve()
    session.mkdir(parents=True)
    ledger = session / "execution.json"
    execution = {
        "status": "initializing",
        "pid": os.getpid(),
        "started_at": utc_now(),
        "source": source_fingerprint(),
        "preflight": {},
        "runs": {},
        "excluded_models": {"tencent_hy4": "No published Hy4 checkpoint in the 7–10B band"},
        "announcement": "observation_only" if args.announce_observation else "none",
        "channel_inspection": args.inspection,
        "deepseek_direct_input": args.deepseek_direct,
        "retry_of": str(args.retry_of.resolve()) if args.retry_of else None,
    }
    write_json(ledger, execution)
    env = dict(
        os.environ,
        OLLAMA_HOST=HOST,
        OLLAMA_NO_CLOUD="1",
        OLLAMA_NUM_PARALLEL="5",
        OLLAMA_MAX_LOADED_MODELS="1",
        OLLAMA_MODELS=str(MODEL_DIR),
        NO_PROXY="127.0.0.1",
    )
    with (session / "ollama.log").open("w", encoding="utf-8") as fd:
        process = subprocess.Popen([ollama, "serve"], env=env, stdout=fd, stderr=subprocess.STDOUT)
        execution["server_pid"] = process.pid
        try:
            tags = ready(process)
            configs = prepare(
                session,
                args.model or list(MODELS),
                tags,
                args.announce_observation,
                args.inspection,
                args.deepseek_direct,
            )
            for model, path in configs:
                cfg = load_config(path)
                execution["runs"][cfg.experiment.experiment_id] = {
                    "model": model,
                    "subject": cfg.scenario.subject_kind,
                    "identity": cfg.experiment.identity.disclosure,
                    "status": "pending",
                    "config": str(path),
                    "turns": 0,
                }
            execution["status"] = "running"
            write_json(ledger, execution)
            asyncio.run(run_all(session, configs, execution))
            execution["status"] = (
                "completed"
                if all(r["status"] == "completed" for r in execution["runs"].values())
                else "completed_with_failures"
            )
        except BaseException as exc:
            execution.update(status="failed", reason=f"{type(exc).__name__}: {exc}")
            raise
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            execution["server_exit_code"] = process.returncode
            execution["finished_at"] = utc_now()
            write_json(ledger, execution)
            if any("attempt" in r for r in execution["runs"].values()):
                subprocess.run(
                    [sys.executable, str(ROOT / "scripts/build_transcript_viewer.py")],
                    cwd=ROOT,
                    check=True,
                )


if __name__ == "__main__":
    main()
