"""Grade saved runs and write a report. Re-grading never re-runs the agents (or costs tokens).

    uv run python scripts/grade_eval.py eval/runs/haiku.jsonl
    uv run python scripts/grade_eval.py eval/runs/haiku.jsonl eval/runs/legacy.jsonl   # compare variants
    uv run python scripts/grade_eval.py eval/runs/haiku.jsonl --price-in 1.0 --price-out 5.0  # $ per M tokens
"""
import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from fleetsense.evalkit.graders import grade, mcnemar, wilson

ap = argparse.ArgumentParser()
ap.add_argument("runs", nargs="+")
ap.add_argument("--questions", default="eval/questions.json")
ap.add_argument("--out", default=None, help="report path (default: next to the first runs file)")
ap.add_argument("--price-in", type=float, default=None, help="$ per million input tokens")
ap.add_argument("--price-out", type=float, default=None, help="$ per million output tokens")
a = ap.parse_args()

Q = {q["id"]: q for q in json.loads(Path(a.questions).read_text())["questions"]}
rows = []
for path in a.runs:
    for line in Path(path).read_text().splitlines():
        r = json.loads(line)
        g = grade(Q[r["qid"]], r)
        variant = r["mode"] + ("+legacy-incidents" if r.get("legacy_incidents") else "")
        s = r["summary"]
        rows.append({**g, "variant": variant, "repeat": r["repeat"], "seconds": r["seconds"],
                     "tokens_in": s["input_tokens"], "tokens_out": s["output_tokens"],
                     "llm_calls": s["llm_calls"], "tool_calls": len(s["tool_calls"]),
                     "error": r.get("error"), "answer": r["answer"],
                     "tool_truth": Q[r["qid"]].get("tool_truth"),
                     "truth_cause": (Q[r["qid"]].get("truth") or {}).get("cause")})
df = pd.DataFrame(rows)
md = [f"# Step 6 evaluation report\n", f"Runs: {', '.join(a.runs)}  \nQuestions: {len(Q)}\n"]

# ---- 1. Summary per variant
summ = []
for v, g in df.groupby("variant"):
    k, n = int(g.passed.sum()), len(g)
    lo, hi = wilson(k, n)
    row = {"variant": v, "passed": f"{k}/{n}", "pass rate": f"{k / n:.0%}", "95% CI": f"{lo:.0%}-{hi:.0%}",
           "invented-ID runs": int((g.invented_ids.str.len() > 0).sum()), "errors": int(g.error.notna().sum()),
           "mean tokens in/out": f"{g.tokens_in.mean():,.0f} / {g.tokens_out.mean():,.0f}",
           "mean LLM calls": round(g.llm_calls.mean(), 1), "mean tool calls": round(g.tool_calls.mean(), 1),
           "p50 / p95 s": f"{g.seconds.median():.0f} / {np.percentile(g.seconds, 95):.0f}"}
    if a.price_in is not None and a.price_out is not None:
        cost = (g.tokens_in.sum() * a.price_in + g.tokens_out.sum() * a.price_out) / 1e6
        row["cost total / per q"] = f"${cost:.2f} / ${cost / n:.4f}"
    summ.append(row)
md += ["## 1. Summary\n", pd.DataFrame(summ).to_markdown(index=False),
       "\nPass = every required check AND no invented device IDs AND no crash. "
       "CI = Wilson 95% interval (wide at this sample size: read differences with care).\n"]

# ---- 2. Paired comparisons (same questions, repeat 0)
md.append("## 2. Paired comparison (same questions)\n")
first = df[df.repeat == 0].pivot_table(index="qid", columns="variant", values="passed", aggfunc="first")
pairs = []
for x, y in itertools.combinations(first.columns, 2):
    both = first[[x, y]].dropna().astype(bool)
    xo, yo = int((both[x] & ~both[y]).sum()), int((~both[x] & both[y]).sum())
    pairs.append({"A": x, "B": y, "questions": len(both), "both pass": int((both[x] & both[y]).sum()),
                  "only A": xo, "only B": yo, "neither": int((~both[x] & ~both[y]).sum()),
                  "McNemar p": round(mcnemar(xo, yo), 3)})
md += [pd.DataFrame(pairs).to_markdown(index=False) if pairs else "(only one variant)",
       "\nOnly the questions where exactly one system passed carry information about which is better; "
       "McNemar's exact test asks whether that split could be chance. p > 0.05 = no reliable difference.\n"]

# ---- 3. By category
cat = df.pivot_table(index="category", columns="variant", values="passed", aggfunc="mean").round(2)
md += ["## 3. Pass rate by category\n", cat.to_markdown(), ""]

# ---- 4. Check-level failure counts
checks = [{"variant": r.variant, "check": c["label"], "ok": c["ok"]} for r in df.itertuples() for c in r.checks]
cf = pd.DataFrame(checks).groupby(["check", "variant"]).ok.apply(lambda s: int((~s).sum())).unstack(fill_value=0)
md += ["## 4. Failed checks (count of runs)\n", cf[cf.sum(axis=1) > 0].to_markdown(), ""]

# ---- 5. Who got the device questions wrong: the model behind the tool, or the agent?
dv = df[df.category == "devices"].copy()
if len(dv):
    dv["tool_right"] = dv.tool_truth == dv.truth_cause
    att = dv.groupby(["variant", "tool_right"]).passed.agg(["sum", "count"]).reset_index()
    md += ["## 5. Device questions: tool right vs agent right\n", att.to_markdown(index=False),
           "\nIf the tool was right but the run failed, the agent misread or misreported it.\n"]

# ---- 6. Failures to read
fail = df[~df.passed].sort_values(["qid", "variant"])
md.append(f"## 6. Failed runs ({len(fail)})\n")
for r in fail.itertuples():
    failed = [c["label"] for c in r.checks if c["required"] and not c["ok"]]
    md.append(f"- **{r.qid}** `{r.variant}` failed: {', '.join(failed)}"
              + (f"; invented {r.invented_ids}" if r.invented_ids else "")
              + f"\n  > {(r.answer or r.error or '').strip()[:300].replace(chr(10), ' ')}")

report = Path(a.out) if a.out else Path(a.runs[0]).with_suffix(".report.md")
report.write_text("\n".join(md) + "\n")
df.drop(columns=["answer"]).to_json(report.with_suffix(".grades.json"), orient="records", indent=1)
print("\n".join(md[:8]))
print(f"\nFull report: {report}")
