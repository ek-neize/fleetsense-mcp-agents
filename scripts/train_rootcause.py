"""Train the root-cause classifier once and save it as an artifact the MCP server loads.

    python scripts/train_rootcause.py --train data --test data_seed7

Writes models/rootcause.json (the model) and models/model_card.json (what it is, how it was
trained, how well it did, and its known limits). The server never retrains and never reads labels.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

from fleetsense.evaluate import load_truth
from fleetsense.rootcause import CLASSES, MODEL_FEATURES, attach_labels, build_table, predict, train

ap = argparse.ArgumentParser()
ap.add_argument("--train", default="data")
ap.add_argument("--test", default="data_seed7")
ap.add_argument("--out", default="models")
args = ap.parse_args()
out = Path(args.out)
out.mkdir(exist_ok=True)

t_tr = attach_labels(build_table(pd.read_parquet(Path(args.train) / "features_device_day.parquet")),
                     load_truth(args.train)[0])
t_te = attach_labels(build_table(pd.read_parquet(Path(args.test) / "features_device_day.parquet")),
                     load_truth(args.test)[0])
model = train(t_tr)
model.save_model(out / "rootcause.json")

p = t_te.merge(predict(model, t_te), on=["device_id", "date"])
d = p[p.cause.notna()]
card = {
    "name": "fleetsense-rootcause",
    "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "model": "XGBoost multi-class (300 trees, depth 4), class-weighted",
    "classes": CLASSES,
    "features": MODEL_FEATURES,
    "train_data": f"{args.train} (synthetic fleet, seed 42), device-days Oct 8-30",
    "test_data": f"{args.test} (held-out synthetic fleet, seed 7)",
    "test_macro_f1": round(float(f1_score(d.cause, d.pred_cause, average="macro")), 3),
    "test_accuracy_any_true_cause": round(float(np.mean(
        [pc in tc for pc, tc in zip(p.pred_cause, p.true_causes)])), 4),
    "intended_use": "Suggest the likely cause of an anomaly alert, with reason codes, for an IT person to verify.",
    "not_for": "Automatic remediation (lock, wipe, rollback) without human review.",
    "known_limits": [
        "Trained on synthetic data with clean fault signatures; expect lower accuracy on real tickets.",
        "version_age_days may act as a shortcut: in training, the only new release was a bad one.",
        "A bad update in a group it was not trained on is recognised less often (88.7% vs 99.2% recall).",
    ],
}
(out / "model_card.json").write_text(json.dumps(card, indent=2))
print(json.dumps(card, indent=2))
