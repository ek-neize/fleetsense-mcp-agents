"""Build eval/questions.json from the held-out fleet and its answer key.

    uv run python scripts/make_questions.py --data data_seed7 --as-of 2026-10-14
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import pandas as pd

from fleetsense.evalkit.questions import build_questions
from fleetsense.service import FleetService

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data_seed7")
ap.add_argument("--as-of", default="2026-10-14")
ap.add_argument("--out", default="eval/questions.json")
a = ap.parse_args()

svc = FleetService(a.data, "models/rootcause.json", a.as_of, state_dir="/tmp/fleetsense_qgen")
faults = pd.read_parquet(Path(a.data) / "faults_ground_truth.parquet")    # evaluation side only
qs = build_questions(svc, faults)
Path(a.out).parent.mkdir(exist_ok=True)
Path(a.out).write_text(json.dumps({"data": a.data, "as_of": a.as_of, "questions": qs}, indent=1, default=str))
print(f"{len(qs)} questions -> {a.out}:", dict(Counter(q["category"] for q in qs)))
