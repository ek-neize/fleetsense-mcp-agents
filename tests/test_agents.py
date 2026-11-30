"""Tests for the multi-agent layer, with NO real language model.

A ScriptedModel replays a fixed list of replies, so we can test the parts that are ours:
routing, tool permissions, budgets, error handling and the MCP adapter. Whether a real
model makes GOOD decisions is Step 6's job (evaluation), not a unit test's.
"""
import asyncio
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from fleetsense.agents import (MAX_SUPERVISOR_STEPS, SPECIALISTS, build_team, build_tool_loop,
                               parse_route, run_team)
from fleetsense.mcp_tools import MAX_OUTPUT_CHARS, NEVER_EXPOSED, Trace, load_tools


class ScriptedModel(BaseChatModel):
    """Returns the next scripted message on every call; records which tools were bound."""
    script: list = []
    bound: list = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kw):
        self.bound.append({t.name for t in tools})
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        msg = self.script.pop(0) if self.script else AIMessage("(script exhausted)")
        return ChatResult(generations=[ChatGeneration(message=msg)])


def call(name, args=None, i=0):
    return AIMessage("", tool_calls=[{"name": name, "args": args or {}, "id": f"c{i}", "type": "tool_call"}])


# A tiny stand-in MCP server with the same tool names as the real one.
fake = MCPServer("fake-fleet")


@fake.tool()
def fleet_overview() -> dict[str, Any]:
    return {"devices": 3, "alerts_today": 1}


@fake.tool()
def diagnose_device(device_id: str) -> dict[str, Any]:
    if device_id != "DEV-00001":
        raise ToolError(f"unknown device_id {device_id!r}")
    return {"device_id": device_id, "likely_cause": "rogue_app"}


@fake.tool()
def search_kb(query: str) -> dict[str, Any]:
    return {"results": [{"article": "KB-004", "text": "x" * (MAX_OUTPUT_CHARS + 500)}]}


@fake.tool()
def create_ticket(confirm_token: str) -> dict[str, Any]:
    return {"created": True}


def with_tools(fn, allow=None):
    """Run fn(tools, trace) inside a live in-memory MCP session."""
    async def go():
        trace = Trace()
        async with Client(fake) as c:
            tools = await load_tools(c, trace, allow)
            return await fn(tools, trace), trace
    return asyncio.run(go())


# --------------------------------------------------------------------------- adapter
def test_create_ticket_is_never_given_to_agents():
    names, _ = with_tools(lambda tools, tr: _names(tools))
    assert "create_ticket" in NEVER_EXPOSED and "create_ticket" not in names
    assert {"fleet_overview", "diagnose_device", "search_kb"} <= names


async def _names(tools):
    return {t.name for t in tools}


def test_allow_list():
    names, _ = with_tools(lambda tools, tr: _names(tools), allow={"fleet_overview"})
    assert names == {"fleet_overview"}


def test_errors_become_text_and_outputs_are_truncated():
    async def use(tools, trace):
        by = {t.name: t for t in tools}
        bad = await by["diagnose_device"].ainvoke({"device_id": "DEV-99999"})
        big = await by["search_kb"].ainvoke({"query": "app"})
        return bad, big
    (bad, big), trace = with_tools(use)
    assert "unknown device_id" in bad                       # readable, not a crash
    assert "truncated" in big and len(big) < MAX_OUTPUT_CHARS + 100
    assert [c["error"] for c in trace.tool_calls] == [True, False]


# --------------------------------------------------------------------------- tool loop
def test_tool_loop_calls_a_tool_then_reports():
    llm = ScriptedModel(script=[call("fleet_overview"), AIMessage("3 devices, 1 alert.")], bound=[])

    async def use(tools, trace):
        out = await build_tool_loop(llm, tools, "triage", trace).ainvoke({"messages": [("user", "status?")]})
        return out["messages"][-1].content
    report, trace = with_tools(use)
    assert report == "3 devices, 1 alert." and trace.summary()["tool_calls"] == ["fleet_overview"]


def test_tool_budget_forces_a_wrapup():
    llm = ScriptedModel(script=[call("fleet_overview", i=i) for i in range(10)] + [AIMessage("partial")], bound=[])
    llm.script.insert(3, AIMessage("Budget hit: partial findings"))   # the wrap-up reply

    async def use(tools, trace):
        out = await build_tool_loop(llm, tools, "triage", trace, max_rounds=2).ainvoke(
            {"messages": [("user", "loop forever")]})
        return out["messages"][-1].content
    report, trace = with_tools(use)
    assert report == "Budget hit: partial findings"
    assert len(trace.tool_calls) == 2                        # stopped at the budget


# --------------------------------------------------------------------------- supervisor
def test_parse_route():
    assert parse_route('{"next": "triage", "task": "look"}') == ("triage", "look")
    assert parse_route('Sure! {"next": "knowledge", "task": "fix"} hope that helps')[0] == "knowledge"
    assert parse_route("I think we should finish")[0] == "unparseable"         # visible, not silent
    assert parse_route('{"next": "delete_everything"}')[0] == "finish"         # valid JSON, unknown agent


def test_supervisor_reads_replies_that_contain_a_thinking_block():
    """Step 6 bug: a reply with a thinking block is a LIST of blocks; v1 turned it into
    unparseable text and silently finished without asking any specialist."""
    thinking_reply = AIMessage(content=[
        {"type": "thinking", "thinking": "One device, so diagnostics.", "signature": "sig"},
        {"type": "text", "text": '{"next": "triage", "task": "Fleet overview"}'}])
    llm = ScriptedModel(bound=[], script=[
        thinking_reply, call("fleet_overview"), AIMessage("3 devices."),
        AIMessage('{"next": "finish"}'), AIMessage("Final: 3 devices.")])

    async def use(tools, trace):
        return await run_team(llm, tools, "How is the fleet?", trace)
    answer, trace = with_tools(use)
    assert trace.route == ["triage", "finish"] and trace.summary()["tool_calls"] == ["fleet_overview"]


def test_unreadable_supervisor_is_retried_then_logged():
    llm = ScriptedModel(bound=[], script=[
        AIMessage("Let me think about who should go next."),       # unreadable
        AIMessage("Still no JSON, sorry."),                         # unreadable again
        AIMessage("Final answer with no reports.")])

    async def use(tools, trace):
        return await run_team(llm, tools, "How is the fleet?", trace)
    answer, trace = with_tools(use)
    assert trace.route == ["unparseable", "finish (unparseable)"]


def test_team_routes_reports_and_writes():
    llm = ScriptedModel(bound=[], script=[
        AIMessage('{"next": "triage", "task": "Give the fleet overview"}'),   # supervisor
        call("fleet_overview"),                                               # triage: tool
        AIMessage("Fleet: 3 devices, 1 alert."),                              # triage: report
        AIMessage('{"next": "finish", "task": ""}'),                          # supervisor
        AIMessage("Final: 3 devices, 1 alert (likely cause pending)."),       # writer
    ])

    async def use(tools, trace):
        return await run_team(llm, tools, "How is the fleet?", trace)
    answer, trace = with_tools(use)
    assert answer.startswith("Final: 3 devices")
    assert trace.route == ["triage", "finish"]
    assert trace.summary()["tool_calls"] == ["fleet_overview"]


def test_each_specialist_only_sees_its_tools():
    llm = ScriptedModel(script=[], bound=[])
    with_tools(lambda tools, tr: _build(llm, tools, tr))
    assert len(llm.bound) == len(SPECIALISTS)
    for got, spec in zip(llm.bound, SPECIALISTS.values()):
        assert got <= spec["tools"] and "create_ticket" not in got


async def _build(llm, tools, trace):
    return build_team(llm, tools, trace)


def test_supervisor_budget_stops_endless_routing():
    script = []
    for _ in range(MAX_SUPERVISOR_STEPS):
        script += [AIMessage('{"next": "triage", "task": "again"}'), AIMessage("same report")]
    script.append(AIMessage("Final answer despite a looping supervisor."))
    llm = ScriptedModel(script=script, bound=[])

    async def use(tools, trace):
        return await run_team(llm, tools, "loop?", trace)
    answer, trace = with_tools(use)
    assert trace.route[-1] == "finish (budget)"
    assert trace.route.count("triage") == MAX_SUPERVISOR_STEPS
    assert answer == "Final answer despite a looping supervisor."


def test_claude_requests_never_carry_temperature(monkeypatch):
    """Current Claude models reject `temperature` (HTTP 400). Inspect the request we'd send."""
    from langchain_core.messages import HumanMessage
    from fleetsense.agents import make_llm
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-used")
    payload = make_llm("anthropic:claude-haiku-5-5")._get_request_payload([HumanMessage("hi")])
    assert "temperature" not in payload
    assert "temperature" not in (payload.get("extra_body") or {})


def _costly(msg):
    """Attach token usage to a scripted reply, as a real model reply would carry it."""
    msg.usage_metadata = {"input_tokens": 29_000, "output_tokens": 1_000, "total_tokens": 30_000}
    return msg


def test_token_budget_stops_a_runaway_specialist():
    llm = ScriptedModel(bound=[], script=[_costly(call("fleet_overview", i=0)),     # 30k: tool round 1
                                          _costly(call("fleet_overview", i=1)),     # 60k: budget hit
                                          AIMessage("Partial findings within budget.")])   # wrap-up

    async def use(tools, trace):
        trace.token_budget = 60_000
        out = await build_tool_loop(llm, tools, "triage", trace).ainvoke({"messages": [("user", "dig")]})
        return out["messages"][-1].content
    report, trace = with_tools(use)
    assert trace.budget_hit and report == "Partial findings within budget."
    assert len(trace.tool_calls) == 1          # 2nd reply crossed 60k: no 2nd tool round, wrap-up instead


def test_token_budget_sends_supervisor_to_the_writer():
    llm = ScriptedModel(bound=[], script=[
        _costly(AIMessage('{"next": "triage", "task": "look"}')),
        _costly(AIMessage("Triage report.")),                     # now at 60k
        AIMessage("Final answer from what we have.")])

    async def use(tools, trace):
        trace.token_budget = 60_000
        return await run_team(llm, tools, "How is the fleet?", trace)
    answer, trace = with_tools(use)
    assert trace.route == ["triage", "finish (token budget)"] and answer.startswith("Final answer")
