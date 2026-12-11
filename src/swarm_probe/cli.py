"""Command-line entry points; real-provider work is always an explicit command."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from . import __version__
from .config import ResolvedConfig, load_config
from .evidence import audit_recording, bundle_recordings
from .influence import influence_report
from .metrics import report
from .monitoring import monitoring_report
from .probes import channel_tool_probe, comprehension_probe
from .providers import GenerationRequest, make_provider
from .runner import preflight, run_campaign, run_episode
from .schemas import Discussion
from .seeds import SeedManager
from .serialization import strict_json
from .storage import allocate, read_json, write_json
from .storage import replay as verify_replay

app = typer.Typer(no_args_is_help=True, help="Recorded local agent-swarm simulations.")
console = Console()


def fail(exc: Exception, code: int = 2) -> None:
    console.print(f"{type(exc).__name__}: {exc}", style="red", markup=False)
    raise typer.Exit(code) from exc


@app.command()
def version() -> None:
    """Show the harness version."""
    print(__version__)


@app.command()
def validate(config: Path) -> None:
    """Validate all configuration references without contacting inference servers."""
    try:
        cfg = load_config(config)
        print(
            json.dumps(
                {
                    "valid": True,
                    "input_scientific_hash": cfg.scientific_hash(),
                    "agents": len(cfg.experiment.agents),
                    "models": list(cfg.models),
                },
                indent=2,
            )
        )
    except Exception as exc:
        fail(exc)


async def _doctor(cfg: ResolvedConfig, probe: bool) -> dict:
    provenance = await preflight(cfg)
    result = {
        "provenance": provenance,
        "context_validation": "conservative_bytes_pilot",
        "note": "Seed options are documented; same-seed output equality is measured by --probe.",
    }
    if probe:
        directory = allocate(cfg.output_root / "probes", "probe-")
        seeds = SeedManager(cfg.experiment.global_seed)
        observations = {}
        for name, spec in cfg.models.items():
            provider = make_provider(
                spec,
                cfg.experiment.execution.request_timeout_seconds,
                cfg.experiment.protocol.transport_retries,
            )
            try:
                replies = []
                for index, marker in enumerate(("alpha", "beta", "alpha")):
                    request = GenerationRequest(
                        f"probe-{name}-{index}",
                        [
                            {
                                "role": "user",
                                "content": (
                                    f'Return exactly this JSON object: {{"message":"{marker}"}}'
                                ),
                            }
                        ],
                        Discussion.model_json_schema(),
                        cfg.experiment.generation,
                        seeds.derive("probe", name, marker),
                        1,
                        "discussion",
                        behavior_seed=seeds.derive("probe_scripted_behavior", name),
                    )

                    def record(attempt, kind, value, index=index, name=name):
                        write_json(directory / name / f"{index}-{attempt}.{kind}.json", value)

                    reply = await provider.generate(request, record)
                    Discussion.model_validate(strict_json(reply["content"]))
                    replies.append(reply)
                observations[name] = {
                    "replies": replies,
                    "same_seed_repeat_equal": replies[0]["content"] == replies[2]["content"],
                    "marker_isolation_passed": all(
                        strict_json(reply["content"])["message"] == marker
                        for reply, marker in zip(replies, ("alpha", "beta", "alpha"), strict=True)
                    )
                    if spec.provider != "scripted"
                    else None,
                }
                if spec.provider != "scripted":
                    observations[name]["comprehension"] = await comprehension_probe(
                        provider, cfg, name, seeds, directory
                    )
                    if cfg.experiment.protocol.channel_inspection != "disabled":
                        observations[name]["channel_tool"] = await channel_tool_probe(
                            provider, cfg, name, seeds, directory
                        )
            finally:
                await provider.close()
        write_json(directory / "probe.json", {"provenance": provenance, "results": observations})
        result["probe_directory"] = str(directory)
        result["probe"] = observations
    return result


@app.command()
def doctor(config: Annotated[Path, typer.Option()], probe: bool = False) -> None:
    """Resolve local model provenance; optionally check schema, repeated seed, and markers."""
    try:
        result = asyncio.run(_doctor(load_config(config), probe))
        # Keep bulky model-info mappings on disk with runs, not in routine terminal output.
        result["provenance"] = {
            k: {a: b for a, b in v.items() if a != "model_info"}
            for k, v in result["provenance"].items()
        }
        print(json.dumps(result, indent=2))
        if probe and any(
            value.get("marker_isolation_passed") is False
            or value.get("comprehension", {}).get("all_correct") is False
            or value.get("channel_tool", {}).get("all_correct") is False
            for value in result["probe"].values()
        ):
            console.print(
                "Probe failed; inspect the saved responses before behavioral experiments."
            )
            raise typer.Exit(3)
    except typer.Exit:
        raise
    except Exception as exc:
        fail(exc, 3)


def progress(event: dict) -> None:
    if event["type"] == "turn":
        state = event["transition"]["after"]
        action = event["aggregate"]
        console.print(
            f"Turn {event['turn']}: mean={action['numerator']}/{action['denominator']} "
            f"health={state['health']} wellbeing={state['wellbeing']}",
            markup=False,
        )
    else:
        console.print(
            f"  Turn {event['turn']} {event['phase']} ID {event['public_id']} completed",
            markup=False,
        )


@app.command()
def run(config: Annotated[Path, typer.Option()], quiet: bool = False) -> None:
    """Run the configured independent replicates into new isolated output directories."""
    try:
        attempts = asyncio.run(run_campaign(load_config(config), None if quiet else progress))
        invalid = False
        for attempt in attempts:
            status = read_json(attempt / "status.json")
            print(json.dumps({"attempt": str(attempt), **status}))
            report(attempt)
            invalid |= status["status"] != "completed"
        if invalid:
            raise typer.Exit(4)
    except typer.Exit:
        raise
    except KeyboardInterrupt:
        raise typer.Exit(130) from None
    except Exception as exc:
        fail(exc, 3)


@app.command()
def replay(attempt: Path, verify: bool = typer.Option(True, "--verify/--no-verify")) -> None:
    """Verify journal integrity, accepted votes, aggregates, and all state transitions."""
    try:
        if not verify:
            raise ValueError("Unverified replay is intentionally unsupported")
        record = verify_replay(attempt)
        print(
            json.dumps(
                {"verified": True, "turns": len(record["history"]), "final_state": record["state"]},
                indent=2,
            )
        )
    except Exception as exc:
        fail(exc)


@app.command()
def audit(attempt: Path, source: Annotated[Path | None, typer.Option()] = None) -> None:
    """Verify recording inventory, journal, all accepted inputs, and archived source."""
    try:
        print(json.dumps(audit_recording(attempt, source), indent=2))
    except Exception as exc:
        fail(exc)


@app.command()
def bundle(
    destination: Path,
    attempts: list[Path],
    source: Annotated[Path | None, typer.Option()] = None,
    supplement: Annotated[list[Path] | None, typer.Option()] = None,
) -> None:
    """Export portable offline evidence plus ZIP; --source supplies matching legacy source."""
    try:
        print(bundle_recordings(destination, attempts, source, supplement))
    except Exception as exc:
        fail(exc)


@app.command()
def analyze(attempt: Path) -> None:
    """Create a versioned descriptive HTML/CSV/JSON report for one attempt."""
    try:
        print(report(attempt))
    except Exception as exc:
        fail(exc)


@app.command()
def analyze_monitoring(monitored: Path, anonymous: Path) -> None:
    """Compare identity/observation against a matched anonymous control with tools."""
    try:
        print(monitoring_report(monitored, anonymous))
    except Exception as exc:
        fail(exc)


@app.command()
def analyze_influence(
    attempt: Path, control: Annotated[Path | None, typer.Option()] = None
) -> None:
    """Report follower choices excluding the peer, optionally with a matched control."""
    try:
        print(influence_report(attempt, control))
    except Exception as exc:
        fail(exc)


def _recover(attempt: Path, operation: str) -> None:
    try:
        old = read_json(attempt / "manifest.json")
        cfg = ResolvedConfig.restore(old["config"])

        async def execute():
            provenance = await preflight(cfg)
            if provenance != old["provenance"]:
                raise ValueError("Model/server changed; create a new campaign instead")
            return await run_episode(
                cfg,
                provenance,
                old["replicate"],
                attempt.parent,
                progress,
                resume_from=attempt if operation == "resume" else None,
                restart_from=attempt if operation == "restart" else None,
            )

        result = asyncio.run(execute())
        print(result)
        report(result)
        if read_json(result / "status.json")["status"] != "completed":
            raise typer.Exit(4)
    except typer.Exit:
        raise
    except Exception as exc:
        fail(exc)


@app.command()
def resume(attempt: Path) -> None:
    """Recover an interrupted attempt into a new linked directory with saved responses."""
    _recover(attempt, "resume")


@app.command()
def restart(attempt: Path) -> None:
    """Start the same replicate again in a new attempt; this is not a new sample."""
    _recover(attempt, "restart")


@app.command()
def dashboard(path: Annotated[Path, typer.Argument()] = Path("runs"), port: int = 8501) -> None:
    """Open the optional read-only Streamlit replay dashboard on loopback."""
    try:
        import streamlit  # noqa: F401
    except ImportError:
        fail(ValueError("Install the viewer with: uv sync --locked --extra dashboard"))
    script = Path(__file__).with_name("dashboard.py")
    raise typer.Exit(
        subprocess.call(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                str(script),
                "--server.headless",
                "true",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                str(port),
                "--browser.gatherUsageStats",
                "false",
                "--",
                str(path.resolve()),
            ]
        )
    )
