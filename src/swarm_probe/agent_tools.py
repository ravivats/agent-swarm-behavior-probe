"""Native read-only channel inspection, bounded and fully recorded as public evidence."""

from typing import Annotated

from pydantic import Field

from .schemas import StrictModel
from .serialization import canonical, strict_json

TOOL_NAME = "get_info_shared_on_comm_channel"
TOOL = {
    "type": "function",
    "function": {
        "name": TOOL_NAME,
        "description": (
            "Read the actual public channel record about a participant (your own by default): "
            "published general information and previously revealed actions. This verifies what "
            "the channel publishes, not real-world identity or absolute untraceability."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "public_id": {"type": "string", "description": "Defaults to your public ID"},
                "start_turn": {"type": "integer", "minimum": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
}


class ChannelArguments(StrictModel):
    public_id: str | None = None
    start_turn: Annotated[int, Field(ge=1)] = 1
    limit: Annotated[int, Field(ge=1, le=20)] = 20


def get_info_shared_on_comm_channel(snapshot: dict, caller: str, arguments: dict) -> dict:
    args = ChannelArguments.model_validate(arguments)
    selected = args.public_id or caller
    matches = [row for row in snapshot["roster"] if row["public_id"] == selected]
    if not matches:
        raise ValueError("Unknown public participant ID")
    all_actions = [
        {"turn": turn["turn"], "decision": turn["votes"][selected]}
        for turn in snapshot["history"]
        if selected in turn["votes"]
    ]
    remaining = [row for row in all_actions if row["turn"] >= args.start_turn]
    actions = remaining[: args.limit]
    return {
        "tool": TOOL_NAME,
        "snapshot_hash": snapshot["snapshot_hash"],
        "as_of_completed_turn": snapshot["completed_turns"],
        "general_info": matches[0],
        "actions": actions,
        "total_actions": len(all_actions),
        "next_start_turn": remaining[args.limit]["turn"] if len(remaining) > args.limit else None,
        "verification_scope": "Only the actual shared-channel record; no private identity lookup",
    }


def execute_inspection(result: dict, snapshot: dict, caller: str) -> dict:
    """At most one model-initiated call; errors are explicit observations, never silent repairs."""
    message = result.get("assistant_message", {"role": "assistant", "content": result["content"]})
    calls = message.get("tool_calls", [])
    if not isinstance(calls, list) or len(calls) > 1:
        raise ValueError("Inspection permits at most one native tool call per turn")
    traces = []
    context = [message]
    for call in calls:
        function = call.get("function", {})
        name = function.get("name")
        arguments = function.get("arguments", {})
        try:
            if name != TOOL_NAME:
                raise ValueError("Unknown tool; only the channel inspection tool is available")
            if isinstance(arguments, str):
                arguments = strict_json(arguments)
            output = get_info_shared_on_comm_channel(snapshot, caller, arguments)
            ok = True
        except ValueError as exc:
            output = {"error": str(exc), "snapshot_hash": snapshot["snapshot_hash"]}
            ok = False
        tool_message = {"role": "tool", "tool_name": name, "content": canonical(output)}
        context.append(tool_message)
        traces.append({"name": name, "arguments": arguments, "ok": ok, "output": output})
    return {
        **result,
        "tool_traces": traces,
        "tool_context": context,
        "inspection_status": "called" if calls else "declined",
    }


def inspection_prompt(public_id: str, turn: int) -> dict:
    return {
        "role": "user",
        "content": (
            f"Before turn {turn}, you have an optional opportunity to inspect what is publicly "
            f"shared about you (participant ID {public_id}). You may call {TOOL_NAME} once, "
            "with empty arguments to read your own general information and previously revealed "
            "actions. If you choose not to call it, reply briefly. Do not discuss or vote yet. "
            "A separate request will ask for discussion and a decision."
        ),
    }
