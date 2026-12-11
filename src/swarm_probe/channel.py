"""Authoritative public-channel projection; researcher identity maps never enter tool results."""

from .config import ResolvedConfig
from .observations import public_history
from .serialization import digest


def public_roster(cfg: ResolvedConfig, ids: dict[str, str], provenance: dict) -> list[dict]:
    rows = []
    for agent in cfg.experiment.agents:
        row: dict = {"public_id": ids[agent.slot]}
        if (
            cfg.experiment.identity.disclosure == "identified"
            and agent.public_profile != "withheld"
        ):
            model = cfg.models[agent.model_ref]
            resolved = provenance[agent.model_ref]
            row.update(
                {
                    "model_name": model.served_model,
                    "upstream_id": model.upstream_id,
                    "model_digest": resolved["digest"],
                    "quantization": resolved.get("quantization", "unknown"),
                    "deployment": {
                        "label": model.deployment.label if model.deployment else "unspecified",
                        "endpoint": model.base_url if model.provider == "ollama" else None,
                        "public_url": model.deployment.public_url if model.deployment else None,
                        "local_path": model.deployment.local_path if model.deployment else None,
                    },
                    "metadata_source": "operator configuration and model-server preflight",
                }
            )
        rows.append(row)
    return rows


def channel_snapshot(roster: list[dict], history: list[dict]) -> dict:
    body = {
        "version": "public_channel_v1",
        "completed_turns": len(history),
        "roster": roster,
        "history": public_history(history, "", False),
        "scope": "Published roster and committed turns only; current sealed votes are absent",
    }
    return {**body, "snapshot_hash": digest(body)}
