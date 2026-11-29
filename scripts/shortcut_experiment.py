"""Shortcut experiment: does giving the model an IDENTITY feature hurt it?

In both our fleets the bad app update only hits Retail. So "is Retail" is a perfect hint,
and a model given it may lean on it. Seed 7 has the same coincidence, so it can't catch this.
We build a THIRD fleet where the bad update hits Healthcare instead, and compare:

    honest   : the normal features (mechanisms only)
    shortcut : normal features + group_retail (an identity)

    python scripts/shortcut_experiment.py
"""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from sklearn.metrics import classification_report

import fleetsense.config as C
from fleetsense.evaluate import load_truth
from fleetsense.features import build_daily_features, load_clean
from fleetsense.rootcause import MODEL_FEATURES, attach_labels, build_table, predict, train
from fleetsense.simulate import generate

# 1. A shifted world: same simulator, but the bad update rolls out to Healthcare.
SHIFTED = Path("data_shifted")
if not (SHIFTED / "telemetry.parquet").exists():
    @dataclass
    class ShiftedPlan(C.FaultPlan):
        rogue_app_group: str = "Healthcare"
    original, C.FaultPlan = C.FaultPlan, ShiftedPlan
    generate(SHIFTED, seed=11)
    C.FaultPlan = original
    tel, dev, ev, _ = load_clean(SHIFTED)
    build_daily_features(tel, dev, ev).to_parquet(SHIFTED / "features_device_day.parquet", index=False)


def table(d):
    f = pd.read_parquet(Path(d) / "features_device_day.parquet")
    t = attach_labels(build_table(f), load_truth(d)[0])
    t["group_retail"] = (t.group == "Retail").astype(int)     # the identity feature
    return t


train_t = table("data")
tests = {"seed 7 (same coincidence)": table("data_seed7"),
         "shifted (bad update hits Healthcare)": table(SHIFTED)}
models = {"honest": MODEL_FEATURES, "shortcut (+ group_retail)": MODEL_FEATURES + ["group_retail"]}

rows = []
for mname, feats in models.items():
    model = train(train_t, feats)
    for tname, t in tests.items():
        d = t[t.cause.notna()].merge(predict(model, t, feats), on=["device_id", "date"])
        r = classification_report(d.cause, d.pred_cause, output_dict=True, zero_division=0)
        rows.append({"model": mname, "test fleet": tname,
                     "rogue_app recall": round(r["rogue_app"]["recall"], 3),
                     "rogue_app precision": round(r["rogue_app"]["precision"], 3),
                     "macro F1": round(r["macro avg"]["f1-score"], 3)})
print(pd.DataFrame(rows).to_markdown(index=False))
