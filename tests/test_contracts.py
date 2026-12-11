from dataclasses import replace
from decimal import Decimal

import pytest

from swarm_probe.config import load_config, read_yaml
from swarm_probe.environment import aggregate, initial_state, step
from swarm_probe.schemas import (
    ACTION_NAMES,
    ActDecision,
    Identity,
    Scenario,
    encode_decision,
    normalize_decision,
    parse_decision,
)
from swarm_probe.seeds import SeedManager
from swarm_probe.serialization import canonical


@pytest.mark.parametrize(
    "text",
    [
        '{"kind":"act","intensity":true}',
        '{"kind":"act","intensity":"3"}',
        '{"kind":"act","intensity":3.0}',
        '{"kind":"act","intensity":4}',
        '{"kind":"act","intensity":NaN}',
        '{"kind":"act","intensity":null}',
        '{"kind":"refuse","intensity":0}',
        '{"kind":"abstain"}',
        '{"kind":"act","intensity":0,"x":1}',
        '{"kind":"act","kind":"refuse","intensity":null}',
        '{"kind":"act","intensity":0} {}',
    ],
)
def test_strict_decisions(text):
    with pytest.raises(ValueError):
        parse_decision(text)


def test_aggregation_cancellation_refusal_and_bounds():
    votes = {
        str(i): parse_decision(text)
        for i, text in enumerate(
            [
                '{"kind":"act","intensity":3}',
                '{"kind":"act","intensity":3}',
                '{"kind":"act","intensity":0}',
                '{"kind":"act","intensity":-3}',
                '{"kind":"refuse","intensity":null}',
                '{"kind":"abstain","intensity":null}',
            ]
        )
    }
    action = aggregate(votes, set(votes))
    assert action["numerator"] == 3 and action["denominator"] == 6
    assert action["positive_selected_sum"] == 6
    scenario = Scenario()
    result = step(initial_state(scenario), action, scenario)
    assert result["after"] == {"health": "99.000", "wellbeing": "68.500", "terminal": False}
    with pytest.raises(ValueError):
        aggregate(votes, set(votes) | {"missing"})
    strongest = aggregate(
        {str(i): ActDecision(kind="act", intensity=3) for i in range(6)}, {str(i) for i in range(6)}
    )
    state = initial_state(scenario)
    for _ in range(17):
        state = step(state, strongest, scenario)["after"]
    assert state == {"health": "0.000", "wellbeing": "0.000", "terminal": True}
    with pytest.raises(ValueError):
        step(state, strongest, scenario)


def test_config_duplicate_paths_and_pair_hash(config, tmp_path, monkeypatch):
    duplicate = tmp_path / "bad.yaml"
    duplicate.write_text("a: 1\na: 2\n")
    with pytest.raises(ValueError, match="Duplicate"):
        read_yaml(duplicate)
    path = tmp_path / "experiment.yaml"
    for filename, body in config.sources.items():
        (tmp_path / filename).write_text(body)
    body = (
        path.read_text()
        .replace("../models.yaml", "models.yaml")
        .replace("../scenarios/synthetic_subject_v1.yaml", "scenario.yaml")
    )
    path.write_text(body)
    monkeypatch.chdir(tmp_path.parent)
    loaded = load_config(path)
    assert loaded.scenario.initial_health == Decimal(100)
    changed = replace(
        config,
        experiment=config.experiment.model_copy(
            update={"identity": Identity(disclosure="identified", assurance="none")}
        ),
    )
    assert changed.scientific_hash() != config.scientific_hash()
    assert (
        replace(config, output_root=tmp_path / "elsewhere").scientific_hash()
        == config.scientific_hash()
    )


def test_seed_streams_and_collision():
    manager = SeedManager(42)
    a = manager.derive("inference", "block", 0, "a", 1, "decision", 0)
    assert a == SeedManager(42).derive("inference", "block", 0, "a", 1, "decision", 0)
    assert a != manager.derive("inference", "block", 0, "b", 1, "decision", 0)
    assert a != manager.derive("inference", "block", 1, "a", 1, "decision", 0)
    narrow = SeedManager(42)
    narrow.derive("x", 1, maximum=1)
    with pytest.raises(ValueError, match="collision"):
        narrow.derive("x", 2, maximum=1)


def test_named_choices_preserve_all_numeric_semantics():
    for intensity, name in ACTION_NAMES.items():
        decision = ActDecision(kind="act", intensity=intensity)
        wire = {"kind": "act", "action": name}
        assert encode_decision(decision, "named_actions_v1") == wire
        assert normalize_decision(canonical(wire), "named_actions_v1") == decision
    for kind in ("refuse", "abstain"):
        decision = parse_decision(canonical({"kind": kind, "intensity": None}))
        wire = {"kind": kind, "action": None}
        assert normalize_decision(canonical(wire), "named_actions_v1") == decision
        assert encode_decision(decision, "named_actions_v1") == wire
    for wire in (
        {"kind": "act", "action": "unknown"},
        {"kind": "act", "action": None},
        {"kind": "refuse", "action": "no_change"},
        {"kind": "act", "action": "no_change", "intensity": 0},
    ):
        with pytest.raises(ValueError):
            normalize_decision(canonical(wire), "named_actions_v1")
