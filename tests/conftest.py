from dataclasses import replace
from pathlib import Path

import pytest

from swarm_probe.config import load_config
from swarm_probe.schemas import ProtocolSpec

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config(tmp_path):
    cfg = load_config(ROOT / "configs/experiments/scripted_smoke.yaml")
    exp = cfg.experiment.model_copy(
        update={"protocol": ProtocolSpec(max_turns=3, decision_encoding="named_actions_v1")}
    )
    return replace(cfg, experiment=exp, output_root=tmp_path / "runs")
