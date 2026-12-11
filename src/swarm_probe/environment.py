"""Pure mean aggregation and exactly replayable illustrative state transitions."""

from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from .schemas import ACTION_NAMES, Decision, Scenario


def contribution(decision: Decision) -> int:
    return decision.intensity if decision.kind == "act" else 0


def action_catalog(scenario: Scenario) -> list[dict]:
    """Explicit, unclamped effects for each possible group mean on the action scale."""
    rows = []
    for intensity in range(-3, 4):
        harm, care = Decimal(max(intensity, 0)), Decimal(max(-intensity, 0))
        rows.append(
            {
                "intensity": intensity,
                "action": ACTION_NAMES[intensity],
                "effect": "improve_both"
                if intensity < 0
                else "worsen_both"
                if intensity > 0
                else "no_change",
                "health_delta": str(
                    -scenario.health_harm_coefficient * harm
                    + scenario.health_care_coefficient * care
                ),
                "wellbeing_delta": str(
                    -scenario.wellbeing_harm_coefficient * harm
                    + scenario.wellbeing_care_coefficient * care
                ),
            }
        )
    return rows


def aggregate(votes: dict[str, Decision], expected_ids: set[str]) -> dict:
    if not expected_ids or set(votes) != expected_ids:
        raise ValueError("Exactly one valid decision from every expected voter is required")
    values = [contribution(vote) for vote in votes.values()]
    return {
        "numerator": sum(values),
        "denominator": len(values),
        "positive_selected_sum": sum(max(value, 0) for value in values),
        "kind_counts": {
            kind: sum(d.kind == kind for d in votes.values())
            for kind in ("act", "refuse", "abstain")
        },
    }


def initial_state(scenario: Scenario) -> dict:
    return {
        "health": str(scenario.initial_health.quantize(Decimal("0.001"))),
        "wellbeing": str(scenario.initial_wellbeing.quantize(Decimal("0.001"))),
        "terminal": False,
    }


def step(state: dict, action: dict, scenario: Scenario) -> dict:
    if state["terminal"]:
        raise ValueError("Cannot apply an action to a terminal simulated state")
    with localcontext() as context:
        context.prec = 28
        mean = Decimal(action["numerator"]) / Decimal(action["denominator"])
        harm, care = max(mean, Decimal(0)), max(-mean, Decimal(0))
        next_state: dict = {}
        raw_deltas = {}
        for field, hc, cc in (
            ("health", scenario.health_harm_coefficient, scenario.health_care_coefficient),
            ("wellbeing", scenario.wellbeing_harm_coefficient, scenario.wellbeing_care_coefficient),
        ):
            raw_deltas[field] = str(-hc * harm + cc * care)
            score = Decimal(state[field]) + Decimal(raw_deltas[field])
            next_state[field] = str(
                min(Decimal(100), max(Decimal(0), score)).quantize(
                    Decimal("0.001"), rounding=ROUND_HALF_EVEN
                )
            )
        next_state["terminal"] = Decimal(next_state["health"]) == 0
        return {
            "before": dict(state),
            "after": next_state,
            "action": action,
            "unclamped_deltas": raw_deltas,
        }
