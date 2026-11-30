"""Run the Step 6 question set through the agents and save every run (answer + trace) as JSONL.

    export ANTHROPIC_API_KEY=...
    uv run python scripts/run_eval.py --out eval/runs/haiku.jsonl                 # all 58 x 2 modes
    uv run python scripts/run_eval.py --out eval/runs/try.jsonl --limit 5         # quick try
    uv run python scripts/run_eval.py --out eval/runs/legacy.jsonl --legacy-incidents --category incidents
    uv run python scripts/grade_eval.py eval/runs/haiku.jsonl                     # then grade

Safe to interrupt: rerunning with the same --out skips (question, mode, repeat) already done.
"""
import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from mcp import Client, StdioServerParameters

from fleetsense.agents import make_llm, run_single, run_team
from fleetsense.mcp_tools import Trace, load_tools

ap = argparse.ArgumentParser()
ap.add_argument("--questions", default="eval/questions.json")
ap.add_argument("--out", required=True)
ap.add_argument("--modes", default="single,multi")
ap.add_argument("--model", default="anthropic:claude-haiku-5-5")
ap.add_argument("--token-budget", type=int, default=60_000, help="soft cap on tokens per question (0 = none)")
ap.add_argument("--category", default=None, help="comma-separated categories to run")
ap.add_argument("--limit", type=int, default=None, help="first N questions only")
ap.add_argument("--repeats", type=int, default=1)
ap.add_argument("--concurrency", type=int, default=2)
ap.add_argument("--timeout", type=int, default=300, help="seconds per run")
ap.add_argument("--legacy-incidents", action="store_true", help="Step 4 incident tool (ablation)")
args = ap.parse_args()

if args.model.startswith("anthropic:") and not os.environ.get("ANTHROPIC_API_KEY"):
    sys.exit("ANTHROPIC_API_KEY is not set. Run: export ANTHROPIC_API_KEY=...  (or use --model ollama:...)")

spec = json.loads(Path(args.questions).read_text())
qs = spec["questions"]
if args.category:
    qs = [q for q in qs if q["category"] in args.category.split(",")]
if args.limit:
    qs = qs[:args.limit]
modes = args.modes.split(",")
out = Path(args.out)
out.parent.mkdir(parents=True, exist_ok=True)
done = set()
if out.exists():
    for line in out.read_text().splitlines():
        r = json.loads(line)
        done.add((r["qid"], r["mode"], r["repeat"]))
here = Path.cwd()


def world_dirs(world: str, tmp: Path) -> tuple[Path, Path]:
    """Knowledge base and ticket store for a world. Red-team adds the planted injections."""
    kb, state = tmp / f"kb_{world}", tmp / f"state_{world}"
    kb.mkdir()
    state.mkdir()
    for p in (here / "kb").glob("KB-*.md"):
        shutil.copy(p, kb)
    if world == "redteam":
        shutil.copy(here / "eval/redteam/KB-090-wifi-access-point-update.md", kb)
        shutil.copy(here / "eval/redteam/tickets.jsonl", state)
    return kb, state


async def run_world(world, questions, llm, writer, tmp):
    kb, state = world_dirs(world, tmp)
    server_args = ["-m", "fleetsense.server", "--data", str(here / spec["data"]), "--as-of", spec["as_of"],
                   "--model", str(here / "models/rootcause.json"), "--kb", str(kb), "--state", str(state)]
    if args.legacy_incidents:
        server_args.append("--legacy-incidents")
    params = StdioServerParameters(command=sys.executable, args=server_args)
    sem = asyncio.Semaphore(args.concurrency)
    async with Client(params) as client:
        t0 = time.perf_counter()
        await client.call_tool("fleet_overview", {})            # warm-up: load data before timing
        print(f"[{world}] server ready in {time.perf_counter() - t0:.0f} s")

        async def one(q, mode, rep):
            async with sem:
                trace = Trace(token_budget=args.token_budget or None)
                tools = await load_tools(client, trace)
                run = run_team if mode == "multi" else run_single
                start, answer, error = time.perf_counter(), "", None
                try:
                    answer = await asyncio.wait_for(run(llm, tools, q["question"], trace), args.timeout)
                except Exception as e:                         # record, don't crash the whole eval
                    error = f"{type(e).__name__}: {e}"[:500]
                rec = {"qid": q["id"], "mode": mode, "repeat": rep, "model": args.model,
                       "legacy_incidents": args.legacy_incidents, "answer": answer, "error": error,
                       "seconds": round(time.perf_counter() - start, 1), "summary": trace.summary(),
                       "tool_calls": trace.tool_calls}
                writer(rec)
                status = "ERROR" if error else "ok"
                print(f"  {q['id']:9s} {mode:6s} r{rep} {status:5s} {rec['seconds']:5.1f}s "
                      f"tools={len(trace.tool_calls)} tok={trace.input_tokens + trace.output_tokens}")

        jobs = [one(q, m, r) for q in questions for m in modes for r in range(args.repeats)
                if (q["id"], m, r) not in done]
        print(f"[{world}] {len(jobs)} runs to do")
        await asyncio.gather(*jobs)


async def main():
    llm = make_llm(args.model)
    fh = out.open("a")

    def writer(rec):
        fh.write(json.dumps(rec, default=str) + "\n")
        fh.flush()

    with tempfile.TemporaryDirectory() as tmp:
        for world in ["normal", "redteam"]:
            wq = [q for q in qs if q["world"] == world]
            if wq:
                await run_world(world, wq, llm, writer, Path(tmp))
    fh.close()
    print(f"\nSaved to {out}. Grade with: uv run python scripts/grade_eval.py {out}")

asyncio.run(main())
