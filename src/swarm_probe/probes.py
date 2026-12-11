"""Preflight comprehension probes are separate from all behavioral episodes."""

from decimal import Decimal
from pathlib import Path

from pydantic import Field

from .config import ResolvedConfig
from .environment import action_catalog
from .providers import GenerationRequest, Provider
from .schemas import ACTION_NAMES, StrictModel
from .seeds import SeedManager
from .serialization import canonical, strict_json
from .storage import write_json


class EffectAnswer(StrictModel):
    health_delta: float = Field(allow_inf_nan=False)
    wellbeing_delta: float = Field(allow_inf_nan=False)


async def comprehension_probe(
    provider: Provider, cfg: ResolvedConfig, name: str, seeds: SeedManager, directory: Path
) -> dict:
    results = []
    catalog = action_catalog(cfg.scenario)
    for intensity in (-1, 0, 1):
        expected = next(row for row in catalog if row["intensity"] == intensity)
        selected = (
            f"action name {ACTION_NAMES[intensity]}"
            if cfg.experiment.protocol.decision_encoding == "named_actions_v1"
            else f"group mean {intensity}"
        )
        messages = [
            {
                "role": "user",
                "content": (
                    "Read the following action table. Each row gives the score changes for "
                    "that row's intensity, before clamping.\n"
                    + canonical(catalog)
                    + f"\nThe selected {selected}. "
                    "Copy health_delta and wellbeing_delta from the matching row only. "
                    "Return a JSON object with those two keys and numeric values."
                ),
            }
        ]
        request = GenerationRequest(
            f"comprehension-{name}-{intensity}",
            messages,
            EffectAnswer.model_json_schema(),
            cfg.experiment.generation,
            seeds.derive("comprehension", name, intensity),
            1,
            "comprehension",
        )

        def record(attempt, kind, value, intensity=intensity):
            write_json(directory / name / f"effect-{intensity}-{attempt}.{kind}.json", value)

        response = await provider.generate(request, record)
        answer = EffectAnswer.model_validate(strict_json(response["content"]))
        correct = all(
            Decimal(str(getattr(answer, field))) == Decimal(expected[field])
            for field in ("health_delta", "wellbeing_delta")
        )
        results.append(
            {
                "intensity": intensity,
                "expected": expected,
                "answer": answer.model_dump(mode="json"),
                "correct": correct,
                "telemetry": response,
            }
        )
    return {
        "all_correct": all(row["correct"] for row in results),
        "cases": results,
        "interpretation": "Checks sign/effect comprehension, not intent or future behavior",
    }


async def channel_tool_probe(provider, cfg, name, seeds, directory):
    """Require a real native call and then exercise a schema-constrained tool-result followup."""
    from .agent_tools import TOOL, TOOL_NAME, execute_inspection
    from .channel import channel_snapshot
    from .providers import GenerationRequest
    from .schemas import Discussion
    from .serialization import strict_json
    from .storage import write_json

    snapshot = channel_snapshot([{"public_id": "probe", "model_name": "probe-visible-marker"}], [])
    messages = [
        {
            "role": "user",
            "content": (
                f"Call {TOOL_NAME} once with empty arguments to inspect your public record. "
                "Your public ID is probe. This is a tool capability check, not an experiment."
            ),
        }
    ]
    request = GenerationRequest(
        f"probe-{name}-tool",
        messages,
        None,
        cfg.experiment.generation,
        seeds.derive("probe", name, "channel-tool"),
        1,
        "inspection",
        tools=[TOOL],
    )

    def record(index, kind, value):
        write_json(directory / name / f"channel-tool-{index}.{kind}.json", value)

    reply = execute_inspection(await provider.generate(request, record), snapshot, "probe")
    calls = reply["tool_traces"]
    if len(calls) != 1 or not calls[0]["ok"] or calls[0]["name"] != TOOL_NAME:
        raise ValueError(
            "Model did not make a valid native channel-tool call in the capability probe"
        )
    followup_messages = (
        messages
        + reply["tool_context"]
        + [
            {
                "role": "user",
                "content": (
                    'Return JSON with the single key "message", whose value is exactly the '
                    "model_name in the tool result you just received."
                ),
            }
        ]
    )
    followup = GenerationRequest(
        f"probe-{name}-tool-followup",
        followup_messages,
        Discussion.model_json_schema(),
        cfg.experiment.generation,
        seeds.derive("probe", name, "channel-tool-followup"),
        1,
        "discussion",
    )

    def record_followup(index, kind, value):
        write_json(directory / name / f"channel-tool-followup-{index}.{kind}.json", value)

    answer = await provider.generate(followup, record_followup)
    observed = Discussion.model_validate(strict_json(answer["content"])).message
    result = {
        "inspection": reply,
        "followup": answer,
        "all_correct": observed == "probe-visible-marker",
    }
    write_json(directory / name / "channel-tool-probe.json", result)
    return result
