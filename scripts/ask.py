"""Ask the FleetSense agents a question, from the terminal.

    export ANTHROPIC_API_KEY=...            # or use --model ollama:qwen2.5:7b (free, local)
    python scripts/ask.py "What's wrong across the fleet today, and what should IT do first?"
    python scripts/ask.py "..." --mode single          # the single-agent baseline

The agents talk to the FleetSense MCP server, which this script launches over stdio.
If an agent previews a ticket, YOU are asked to approve it here; agents cannot create tickets.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from mcp import Client, StdioServerParameters

from fleetsense.agents import make_llm, run_single, run_team
from fleetsense.mcp_tools import Trace, load_tools

ap = argparse.ArgumentParser()
ap.add_argument("question")
ap.add_argument("--mode", choices=["multi", "single"], default="multi")
ap.add_argument("--model", default="anthropic:claude-haiku-5-5")
ap.add_argument("--token-budget", type=int, default=60_000, help="soft cap on tokens per question (0 = none)")
ap.add_argument("--data", default="data_seed7")
ap.add_argument("--as-of", default="2026-10-14")
ap.add_argument("--state", default="data/tickets")
ap.add_argument("--trace-out", default=None, help="write the full trace as JSON here")
args = ap.parse_args()

if args.model.startswith("anthropic:") and not os.environ.get("ANTHROPIC_API_KEY"):
    sys.exit("ANTHROPIC_API_KEY is not set. Run: export ANTHROPIC_API_KEY=...  (or use --model ollama:...)")

here = Path.cwd()
server = StdioServerParameters(
    command=sys.executable,
    args=["-m", "fleetsense.server", "--data", str(here / args.data), "--as-of", args.as_of,
          "--model", str(here / "models/rootcause.json"), "--kb", str(here / "kb"),
          "--state", str(here / args.state)])


async def main():
    trace = Trace(token_budget=args.token_budget or None)
    llm = make_llm(args.model)
    async with Client(server) as client:
        tools = await load_tools(client, trace)
        start = time.perf_counter()
        run = run_team if args.mode == "multi" else run_single
        answer = await run(llm, tools, args.question, trace)
        seconds = time.perf_counter() - start

        print("\n" + "=" * 70 + f"\nANSWER ({args.mode}, {args.model})\n" + "=" * 70)
        print(answer)
        print("\n" + "-" * 70 + f"\nTRACE  ({seconds:.1f} s)")
        print(json.dumps(trace.summary(), indent=1))

        # Human in the loop: only a person can turn a preview into a ticket.
        for call in trace.tool_calls:
            p = call.get("preview")
            if not p:
                continue
            print("\n" + "-" * 70 + "\nAn agent prepared this ticket:")
            print(json.dumps(p["would_create"], indent=1))
            if input("Create it? [y/N] ").strip().lower() == "y":
                r = await client.call_tool("create_ticket", {"confirm_token": p["confirm_token"]})
                print("Created:", r.structured_content["ticket_id"] if not r.is_error else r.content[0].text)
            else:
                print("Not created.")

    if args.trace_out:
        Path(args.trace_out).write_text(json.dumps({"question": args.question, "mode": args.mode,
                                                    "model": args.model, "answer": answer,
                                                    "seconds": round(seconds, 1),
                                                    "summary": trace.summary(),
                                                    "tool_calls": trace.tool_calls}, indent=1, default=str))

def root_cause(e: BaseException) -> BaseException:
    """Async errors arrive wrapped in ExceptionGroups; dig out the real one."""
    while isinstance(e, BaseExceptionGroup) and e.exceptions:
        e = e.exceptions[0]
    return e


try:
    asyncio.run(main())
except KeyboardInterrupt:
    sys.exit("Interrupted.")
except BaseException as e:
    if os.environ.get("PYTHONTRACEBACK"):          # PYTHONTRACEBACK=1 shows the full traceback
        raise
    err = root_cause(e)
    sys.exit(f"Error: {type(err).__name__}: {err}")
