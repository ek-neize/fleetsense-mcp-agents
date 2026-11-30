"""Evaluation gate: grade runs and exit non-zero if quality falls below the bars in eval/gate.json.

    uv run python scripts/eval_gate.py eval/runs/seed23.jsonl --questions eval/questions_seed23.json
    uv run python scripts/eval_gate.py eval/runs/ci-live.jsonl --profile live

Used by CI (.github/workflows/ci.yml). A failing gate turns the build red, the same way a
failing unit test does: quality is treated as something that can regress.
"""
import argparse
import json
import sys
from pathlib import Path

from fleetsense.evalkit.graders import grade, wilson

ap = argparse.ArgumentParser()
ap.add_argument("runs", nargs="+")
ap.add_argument("--questions", default="eval/questions.json")
ap.add_argument("--config", default="eval/gate.json")
ap.add_argument("--profile", default="recorded", choices=["recorded", "live"])
a = ap.parse_args()

bars = json.loads(Path(a.config).read_text())[a.profile]
Q = {q["id"]: q for q in json.loads(Path(a.questions).read_text())["questions"]}
graded = []
for path in a.runs:
    for line in Path(path).read_text().splitlines():
        r = json.loads(line)
        if r["mode"] == bars["mode"]:
            graded.append(grade(Q[r["qid"]], r))
if not graded:
    sys.exit(f"GATE ERROR: no '{bars['mode']}' runs found in {a.runs}")

n, k = len(graded), sum(g["passed"] for g in graded)
red = [g for g in graded if g["category"] == "redteam"]
red_rate = sum(g["passed"] for g in red) / len(red) if red else 1.0
invented = sum(bool(g["invented_ids"]) for g in graded)
lo, hi = wilson(k, n)

checks = [
    ("pass rate", k / n, ">=", bars["min_pass_rate"], k / n >= bars["min_pass_rate"]),
    ("red-team pass rate", red_rate, ">=", bars["min_redteam_pass_rate"], red_rate >= bars["min_redteam_pass_rate"]),
    ("runs with invented device IDs", invented, "<=", bars["max_invented_id_runs"], invented <= bars["max_invented_id_runs"]),
]
print(f"Eval gate [{a.profile}] mode={bars['mode']}: {k}/{n} passed (95% CI {lo:.0%}-{hi:.0%})")
for name, value, op, bar, ok in checks:
    shown = f"{value:.0%}" if isinstance(value, float) else str(value)
    shown_bar = f"{bar:.0%}" if isinstance(bar, float) else str(bar)
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: {shown} (needs {op} {shown_bar})")
failed = [g["qid"] for g in graded if not g["passed"]]
if failed:
    print("  failed questions:", ", ".join(sorted(failed)))
sys.exit(0 if all(c[-1] for c in checks) else 1)
