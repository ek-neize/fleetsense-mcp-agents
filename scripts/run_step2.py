"""Step 2: run every detector, score it, write reports/step2_<tag>.md.

Development (seed 42, where design choices were made):
    python scripts/run_step2.py --data data --tag dev
Held-out test (seed 7, a fresh fleet never looked at while designing):
    python -m fleetsense.simulate --out data_seed7 --seed 7
    python scripts/run_step2.py --data data_seed7 --tag test
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from fleetsense.detect import (MIN_SCORE, hybrid_scores, isolation_forest_scores,
                               robust_z_scores, rule_scores, top_k_alerts)
from fleetsense.evaluate import evaluate, load_truth
from fleetsense.features import build_daily_features, load_clean

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="reports")
ap.add_argument("--tag", default="dev")
ap.add_argument("--k", type=int, default=50, help="alerts IT can review per day")
args = ap.parse_args()
OUT = Path(args.out)
OUT.mkdir(exist_ok=True)

tel, devices, events, cleaning = load_clean(args.data)
feat = build_daily_features(tel, devices, events)
feat.to_parquet(Path(args.data) / "features_device_day.parquet", index=False)

detectors = {"rules": rule_scores, "robust_z": robust_z_scores,
             "isolation_forest": isolation_forest_scores, "hybrid": hybrid_scores}
scores = {name: fn(feat) for name, fn in detectors.items()}

# ---- Only from here on is the answer key read ----
labels, faults = load_truth(args.data)
alerts = lambda name, k: top_k_alerts(scores[name], k, min_score=MIN_SCORE[name])
results, curve = {}, []
for name, s in scores.items():
    results[name] = evaluate(alerts(name, args.k), s, feat, labels, faults)
    for k in [10, 25, 50, 100, 200]:
        r = evaluate(alerts(name, k), s, feat, labels, faults)
        curve.append({"detector": name, "k": k, "macro_recall": round(r["macro_recall"], 3),
                      "precision": round(r["precision"], 3), "alerts": r["alerts"]})

reasons = alerts("hybrid", args.k).reason.value_counts()
summary = pd.DataFrame([{"detector": n, "alerts": r["alerts"], "precision": r["precision"],
                         "macro_recall": r["macro_recall"], "pr_auc": r["pr_auc"],
                         "false_alarms_known_events": r["false_alarms_on_known_events"]}
                        for n, r in results.items()]).round(3)
per_type = pd.DataFrame([{"detector": n, "fault": ft, **v} for n, r in results.items()
                         for ft, v in r["per_type"].items()]).round(3)
incidents = pd.DataFrame([{"detector": n, "incident": i, **v} for n, r in results.items()
                          for i, v in r["incidents"].items()])

md = [f"# Step 2 results [{args.tag}] (k = {args.k} alerts/day, scored Oct 8-30, data = {args.data})\n",
      f"Cleaning: {json.dumps(cleaning)}\n", "## Summary\n", summary.to_markdown(index=False),
      "\n## Recall and delay per fault type\n", per_type.to_markdown(index=False),
      "\n## Fleet incidents\n", incidents.to_markdown(index=False),
      "\n## Hybrid alert reasons\n", reasons.to_markdown(),
      "\n## Recall vs alerts per day\n", pd.DataFrame(curve).to_markdown(index=False)]
(OUT / f"step2_{args.tag}.md").write_text("\n".join(md) + "\n")
pd.DataFrame(curve).to_csv(OUT / f"step2_recall_vs_k_{args.tag}.csv", index=False)
print("\n".join(md))
