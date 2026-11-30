"""Turn the tools of a live MCP session into LangChain tools that LangGraph agents can call.

Why our own adapter? The official langchain-mcp-adapters (0.3.2, Nov 2026) requires mcp<2,
and our server uses MCP SDK v2. Rather than downgrade the server, this ~60-line adapter
connects an MCP v2 `Client` to LangChain's `StructuredTool`.

What it adds on top of a plain pass-through:
  * ALLOW-LIST: an agent only gets the tools named for it; anything else is invisible to it.
  * NEVER_EXPOSED: create_ticket is never handed to any agent - only a human can confirm.
  * Errors become readable text the model can act on (not crashes).
  * Long outputs are truncated, so one tool result can't flood the context window.
  * Every call is recorded in a Trace (tool, args, latency, error) for Step 6's evaluation.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from langchain_core.tools import StructuredTool, ToolException

NEVER_EXPOSED = {"create_ticket"}     # the one write that needs a human
MAX_OUTPUT_CHARS = 6000


@dataclass
class Trace:
    """Everything an agent run did, for debugging and evaluation."""
    tool_calls: list[dict] = field(default_factory=list)
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    route: list[str] = field(default_factory=list)          # supervisor decisions, in order
    token_budget: int | None = None                         # soft cap per question (Step 7)
    budget_hit: bool = False

    def over_budget(self) -> bool:
        """True once this run has used its token budget. Checked BEFORE each new model call,
        so the run stops starting new work; the call in flight still finishes (a soft cap)."""
        if self.token_budget and self.input_tokens + self.output_tokens >= self.token_budget:
            self.budget_hit = True
        return self.budget_hit

    def add_usage(self, msg):
        self.llm_calls += 1
        u = getattr(msg, "usage_metadata", None) or {}
        self.input_tokens += int(u.get("input_tokens", 0))
        self.output_tokens += int(u.get("output_tokens", 0))

    def summary(self) -> dict:
        return {"route": self.route, "llm_calls": self.llm_calls,
                "tool_calls": [c["tool"] for c in self.tool_calls],
                "tool_errors": sum(c["error"] for c in self.tool_calls),
                "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                "budget_hit": self.budget_hit}


def _as_text(result) -> str:
    if result.structured_content is not None:
        text = json.dumps(result.structured_content, default=str)
    else:
        text = "\n".join(getattr(b, "text", "") for b in result.content)
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS] + f"... [truncated {len(text) - MAX_OUTPUT_CHARS} chars; use limit/offset]"
    return text


async def load_tools(client, trace: Trace, allow: set[str] | None = None) -> list[StructuredTool]:
    """LangChain tools for the MCP tools in `allow` (all if None), minus NEVER_EXPOSED."""
    listed = (await client.list_tools()).tools
    tools = []
    for t in listed:
        if t.name in NEVER_EXPOSED or (allow is not None and t.name not in allow):
            continue

        async def call(_name=t.name, **kwargs):
            start = time.perf_counter()
            result = await client.call_tool(_name, kwargs)
            entry = {"tool": _name, "args": kwargs, "error": bool(result.is_error),
                     "ms": round((time.perf_counter() - start) * 1000)}
            text = _as_text(result)
            entry["result"] = text                                  # for grading (Step 6)
            if _name == "preview_ticket" and not result.is_error:
                entry["preview"] = result.structured_content      # kept for human approval
            trace.tool_calls.append(entry)
            if result.is_error:
                raise ToolException(text)                 # shown to the model as text
            return text

        tools.append(StructuredTool(name=t.name, description=t.description or t.name,
                                    args_schema=t.input_schema, coroutine=call,
                                    handle_tool_error=True))
    return tools
