"""Step 3: root-cause classifier + battery forecast.

Train the classifier on the dev fleet (seed 42), test it on the held-out fleet (seed 7).
Run run_step2.py on both fleets first (it writes features_device_day.parquet).

    python scripts/run_step3.py --train data --test data_seed7
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from fleetsense.detect import MIN_SCORE, hybrid_scores, top_k_alerts
from fleetsense.evaluate import load_truth
from fleetsense.forecast import backtest, fleet_rate_forecast, forecast
from fleetsense.rootcause import (CONTEXT_FEATURES, LEVEL_FEATURES, MODEL_FEATURES, Z_FEATURES,
                                  attach_labels, baseline_predict, build_table, predict, train)

ap = argparse.ArgumentParser()
ap.add_argument("--train", default="data")
ap.add_argument("--test", default="data_seed7")
ap.add_argument("--out", default="reports")
ap.add_argument("--k", type=int, default=50)
ap.add_argument("--cutoff", default="2026-10-16")
args = ap.parse_args()
OUT = Path(args.out)
OUT.mkdir(exist_ok=True)

f_tr = pd.read_parquet(Path(args.train) / "features_device_day.parquet")
f_te = pd.read_parquet(Path(args.test) / "features_device_day.parquet")
lab_tr, _ = load_truth(args.train)
lab_te, faults_te = load_truth(args.test)
t_tr = attach_labels(build_table(f_tr), lab_tr)
t_te = attach_labels(build_table(f_te), lab_te)

# The alerts IT would actually see on the test fleet (Step 2's hybrid, 50/day)
alerts = top_k_alerts(hybrid_scores(f_te), args.k, min_score=MIN_SCORE["hybrid"])
alerts = alerts.merge(t_te[["device_id", "date", "true_causes", "cause"]], on=["device_id", "date"])
alerts["truth"] = [sorted(c)[0] for c in alerts.true_causes]
correct = lambda pred: float(np.mean([p in tc for p, tc in zip(pred, alerts.true_causes)]))

# ---- Ablation: which feature groups earn the accuracy? ----
variants = {
    "full (levels + z-scores + fleet context)": MODEL_FEATURES,
    "no fleet context": LEVEL_FEATURES + Z_FEATURES,
    "levels only": LEVEL_FEATURES,
}
ablation, full_pred = [], None
for name, feats in variants.items():
    model = train(t_tr, feats)
    p = predict(model, t_te, feats)
    m = t_te.merge(p, on=["device_id", "date"])
    d = m[m.cause.notna()]
    a = alerts.merge(p, on=["device_id", "date"])
    ablation.append({"model": name, "alert_cause_accuracy": round(correct(a.pred_cause), 3),
                     "macro_f1_all_days": round(f1_score(d.cause, d.pred_cause, average="macro"), 3)})
    if full_pred is None:
        full_pred, full_model = a, model
ablation.insert(0, {"model": "baseline: Step 2 reason code -> cause",
                    "alert_cause_accuracy": round(correct(baseline_predict(alerts)), 3),
                    "macro_f1_all_days": None})
ablation = pd.DataFrame(ablation)

# Per true cause, on alerts: baseline vs full classifier
full_pred["baseline"] = baseline_predict(full_pred)
by_cause = full_pred.groupby("truth").apply(lambda g: pd.Series({
    "alerts": len(g),
    "baseline_correct": float(np.mean([p in tc for p, tc in zip(g.baseline, g.true_causes)])),
    "classifier_correct": float(np.mean([p in tc for p, tc in zip(g.pred_cause, g.true_causes)])),
}), include_groups=False).round(3).reset_index()
confusion = pd.crosstab(full_pred.truth, full_pred.pred_cause)
examples = full_pred.groupby("pred_cause").head(1)[["device_id", "date", "truth", "pred_cause",
                                                     "confidence", "reasons"]]

# Global importance: mean |SHAP| share by feature group
import xgboost as xgb
X = t_te[MODEL_FEATURES]
contrib = np.abs(full_model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)[:, :, :-1]).sum(axis=(0, 1))
share = pd.Series(contrib / contrib.sum(), index=MODEL_FEATURES)
groups = pd.DataFrame({"group": ["levels", "z-scores", "fleet context"],
                       "shap_share": [share[LEVEL_FEATURES].sum(), share[Z_FEATURES].sum(),
                                      share[CONTEXT_FEATURES].sum()]}).round(3)
top_feats = share.sort_values(ascending=False).head(8).round(3)

# ---- Battery forecast backtest, both fleets ----
fc_rows = []
for tag, f, d in [("dev", f_tr, args.train), ("test", f_te, args.test)]:
    for name, fn in [("per-device trend (Theil-Sen)", forecast), ("baseline: fleet median rate", fleet_rate_forecast)]:
        fc = fn(f, args.cutoff)
        fc_rows.append({"fleet": tag, "method": name, **backtest(f, fc, args.cutoff)})
fc_table = pd.DataFrame(fc_rows).round(3)

# Why does the trend forecast miss some? (answer key used for diagnosis only)
fc = forecast(f_te, args.cutoff)
cut = pd.Timestamp(args.cutoff)
after = f_te[(f_te.date > cut) & (f_te.date <= cut + pd.Timedelta(days=14))]
crossed = set(after[after.battery_health < 80].device_id)
missed = fc[(fc.health_now >= 80) & fc.device_id.isin(crossed) & (fc.days_to_threshold > 14)]
deg = faults_te[faults_te.fault_type == "battery_degradation"].set_index("device_id").start_ts
missed = missed.assign(fault_started_after_cutoff=missed.device_id.map(lambda d: d in deg.index and deg[d] > cut),
                       margin_to_80=(missed.health_now - 80).round(2))

md = [f"# Step 3 results (classifier trained on {args.train}, tested on {args.test})\n",
      f"## Root cause on the {len(alerts)} alerts IT would see (k = {args.k}/day)\n",
      ablation.to_markdown(index=False),
      "\n## Per true cause (alerts)\n", by_cause.to_markdown(index=False),
      "\n## Confusion on alerts (full classifier)\n", confusion.to_markdown(),
      "\n## Where the model's attention goes (mean |SHAP| share)\n", groups.to_markdown(index=False),
      "\n", top_feats.to_markdown(),
      "\n## Example alerts with reason codes\n", examples.to_markdown(index=False),
      f"\n## Battery forecast backtest (cutoff {args.cutoff}, horizon 14 days)\n", fc_table.to_markdown(index=False),
      f"\n## Trend forecast misses on test fleet: {len(missed)}\n",
      missed[["device_id", "health_now", "slope_per_day", "days_to_threshold", "margin_to_80",
              "fault_started_after_cutoff"]].round(3).to_markdown(index=False)]
(OUT / "step3.md").write_text("\n".join(md) + "\n")
by_cause.to_csv(OUT / "step3_cause_accuracy_by_fault.csv", index=False)
print("\n".join(md))
