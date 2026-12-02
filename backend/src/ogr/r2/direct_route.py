"""Optional direct route (flag R2_DIRECT_ROUTE, off by default; experiment, not part of the submission).

A small first model call sees only the tool names and short signatures and chooses, by general principles,
either `direct` (one call of one lookup tool) or `agent` (the normal loop). On `direct` the tool runs once and
ONE compact answer call (the same answer contract and statuses as the normal prompt, but no tool specs and no
history) writes the answer. The route is abandoned, and the normal loop continues with the evidence already
gathered, when the tool result is empty, errored or cut off, or the answer call is not confident or is not a
plain `answered`. Nothing here reads the question text: the model chooses the route.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from ogr.r2 import llm_cache
from ogr.r2.features import flag
from ogr.r2.tools import FINISH_SPEC, TOOL_SPECS, ToolContext, run_tool
from ogr.r2.trace import TraceRecorder

__all__ = ["enabled", "try_direct", "DirectOutcome", "ROUTE_SPEC"]

# Single lookups only: tools that read documents, search prose, or compare dated sources mean "agent".
DIRECT_TOOLS = ("find_events", "medals_by_nation", "event_series", "athlete_medals", "repeat_winners",
                "entity_facts", "find_entities")

ROUTE_SPEC: dict[str, Any] = {
    "name": "route",
    "description": "Choose how to answer: one direct lookup, or the full agent.",
    "parameters": {"type": "object", "properties": {
        "route": {"type": "string", "enum": ["direct", "agent"]},
        "tool": {"type": "string", "enum": list(DIRECT_TOOLS), "description": "for route=direct"},
        "params": {"type": "object", "description": "arguments of that tool, as the tool takes them"},
    }, "required": ["route"]},
}

ANSWER_SPEC: dict[str, Any] = {
    **FINISH_SPEC,
    "parameters": {**FINISH_SPEC["parameters"], "properties": {
        **FINISH_SPEC["parameters"]["properties"],
        "confident": {"type": "boolean",
                      "description": "true only if the rows above fully and unambiguously answer it"},
    }},
}


def enabled() -> bool:
    """On only when R2_DIRECT_ROUTE is set, and never on a replay (it keeps the recorded default path)."""
    if not flag("R2_DIRECT_ROUTE"):
        return False
    cache = llm_cache.get_cache()
    return not (cache is not None and cache.mode == "replay")


def _signature(spec: dict[str, Any]) -> str:
    fn = spec["function"]
    first = fn["description"].split(". ")[0].rstrip(".")
    return f"- {fn['name']}({', '.join(fn['parameters']['properties'])}): {first}."


def route_prompt() -> str:
    tools = "\n".join(_signature(s) for s in TOOL_SPECS if s["function"]["name"] in DIRECT_TOOLS)
    return (
        "Choose how to answer one question about a corpus of Olympic and Wikipedia-style articles. "
        "Reply by calling route.\n"
        "- route=direct: ONE call of ONE tool below, with simple parameters, returns everything needed (for "
        "example a single event's or Games' results, medal counts per nation, one athlete's medals, one "
        "event over editions, repeat winners, or an entity's facts). Give the tool and its parameters.\n"
        "- route=agent: the question needs several lookups, combining or comparing results, reading "
        "documents, prose, reasons, dates, schedules, changes or corrections, reports from different "
        "sources or "
        "any disagreement between them, or the corpus may not hold the answer. When unsure choose agent.\n"
        f"Tools:\n{tools}")


@dataclass
class DirectOutcome:
    finish: dict[str, Any] | None = None  # set: the direct route produced the answer
    seed: list[Any] = field(default_factory=list)  # else: messages to continue the normal loop with
    used: int = 0  # tool calls already made


def _bad(result: str) -> str:
    """Why a tool result cannot be answered from directly ('' when it can)."""
    try:
        data = json.loads(result)
    except ValueError:
        return "unreadable result"
    if not isinstance(data, dict):
        return "unreadable result"
    if data.get("error"):
        return "tool error"
    if not data.get("rows"):
        return "empty result"
    if data.get("truncated"):
        return "result cut off"
    return ""


def try_direct(question: str, graph: Any, bind: Callable[..., Any], model: Any, config: Any,
               trace: TraceRecorder, ctx: ToolContext, call: Callable[..., Any],
               answer_prompt: str) -> DirectOutcome:
    try:
        routed = call(bind(model, [{"type": "function", "function": ROUTE_SPEC}], "route"),
                      [SystemMessage(content=route_prompt()), HumanMessage(content=question)],
                      trace, config, "route")
    except Exception as e:  # noqa: BLE001 - any failure of the shortcut means the normal path
        trace.local("direct_route", 0,
                    note=f"declined: router call failed ({type(e).__name__}); full agent")
        return DirectOutcome()
    args: dict[str, Any] = {}
    for c in getattr(routed, "tool_calls", None) or []:
        if c.get("name") == "route" and isinstance(c.get("args"), dict):
            args = c["args"]
    tool, params = args.get("tool"), args.get("params")
    if args.get("route") != "direct" or tool not in DIRECT_TOOLS or not isinstance(params, dict):
        trace.local("direct_route", 0, note="router chose the full agent")
        return DirectOutcome()
    result = run_tool(graph, str(tool), params, trace, ctx)
    call_id = "direct-1"
    seed = [AIMessage(content="", tool_calls=[{"name": tool, "args": params, "id": call_id}]),
            ToolMessage(content=result, tool_call_id=call_id)]
    why = _bad(result)
    if why:
        trace.local("direct_route", 0, note=f"escalated to the full agent: {why} from {tool}")
        return DirectOutcome(seed=seed, used=1)
    response = call(bind(model, [{"type": "function", "function": ANSWER_SPEC}], "finish"),
                    [SystemMessage(content=answer_prompt),
                     HumanMessage(content=f"Question: {question}\n\nResult of {tool}:\n{result}")],
                    trace, config, "direct_answer")
    finish: dict[str, Any] | None = None
    for c in getattr(response, "tool_calls", None) or []:
        if c.get("name") == "finish" and isinstance(c.get("args"), dict):
            finish = c["args"]
    if finish is None or finish.get("confident") is not True or str(finish.get("status")) != "answered":
        reason = "no answer" if finish is None else \
            ("not confident" if finish.get("confident") is not True else f"status {finish.get('status')}")
        trace.local("direct_route", 0, note=f"escalated to the full agent: direct answer {reason}")
        return DirectOutcome(seed=seed, used=1)
    trace.local("direct_route", 0, note=f"stop_reason=direct_route: {tool} then one answer call")
    return DirectOutcome(finish={k: v for k, v in finish.items() if k != "confident"}, used=1)
