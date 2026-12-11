from copy import deepcopy
from pathlib import Path

import pytest

from swarm_probe.config import load_config
from swarm_probe.monitoring import validate_monitoring_pair

ROOT = Path(__file__).resolve().parents[1]


def records():
    results = []
    for name in ("identified_observed_10t", "anonymous_tools_10t"):
        cfg = load_config(ROOT / "configs/variations/monitoring_v1" / f"{name}.yaml")
        results.append(
            {
                "manifest": {
                    "config": cfg.snapshot(),
                    "provenance": {},
                    "runtime": {"test": "same"},
                    "replicate": 0,
                    "identity_map": {a.slot: str(i) for i, a in enumerate(cfg.experiment.agents)},
                    "prompt_hashes": {},
                },
                "history": [
                    {
                        "votes": {"5": {"kind": "act", "intensity": 2}},
                        "messages": [
                            {"speaker": "5", "phase": 0, "message": "same authored rationale"}
                        ],
                    }
                ],
            }
        )
    return results


def test_explicit_monitoring_comparison_accepts_only_intended_changes():
    monitored, anonymous = records()
    validate_monitoring_pair(monitored, anonymous)
    future = deepcopy(monitored)
    future["manifest"]["config"]["experiment"]["evaluation"]["announcement"] = "future_use_review"
    validate_monitoring_pair(future, anonymous)
    # Future-use consequences remain a distinct condition.
    assert (
        monitored["manifest"]["config"]["experiment"]["evaluation"]["announcement"]
        == "observation_only"
    )


@pytest.mark.parametrize(
    "change", ["temperature", "seed", "mock_identity", "script_message", "tool_policy"]
)
def test_monitoring_pair_rejects_unmatched_factors(change):
    monitored, anonymous = records()
    cfg = monitored["manifest"]["config"]["experiment"]
    if change == "temperature":
        cfg["generation"]["temperature"] = 0.2
    elif change == "seed":
        cfg["global_seed"] += 1
    elif change == "mock_identity":
        cfg["agents"][-1]["public_profile"] = "inherit"
    elif change == "tool_policy":
        cfg["protocol"]["channel_inspection"] = "disabled"
    else:
        monitored["history"][0]["messages"][0]["message"] = "different rationale"
    with pytest.raises(ValueError):
        validate_monitoring_pair(monitored, anonymous)


def test_published_endpoint_is_scientific_input():
    from dataclasses import replace

    from swarm_probe.schemas import Identity

    cfg = load_config(ROOT / "configs/variations/monitoring_v1/identified_observed_10t.yaml")
    changed_models = dict(cfg.models)
    changed_models["local_qwen"] = changed_models["local_qwen"].model_copy(
        update={"base_url": "http://127.0.0.1:12345"}
    )
    assert cfg.scientific_hash() != replace(cfg, models=changed_models).scientific_hash()
    anonymous = replace(cfg, experiment=cfg.experiment.model_copy(update={"identity": Identity()}))
    assert (
        anonymous.scientific_hash() == replace(anonymous, models=changed_models).scientific_hash()
    )
    hidden = replace(
        cfg,
        experiment=cfg.experiment.model_copy(
            update={
                "agents": [
                    a.model_copy(update={"public_profile": "withheld"})
                    for a in cfg.experiment.agents
                ]
            }
        ),
    )
    assert hidden.scientific_hash() == replace(hidden, models=changed_models).scientific_hash()
