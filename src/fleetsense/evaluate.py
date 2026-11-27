"""Score alerts against the answer key. The ONLY module that reads ground truth.

Metrics, and why each one:
    precision          - share of IT's review time spent on real problems
    device recall      - share of broken devices alerted at least once while broken (per fault type)
    median delay       - days from fault start (or eval start) to the first alert
    false alarms on known events - did the detector cry wolf on holidays / maintenance?
    PR-AUC             - threshold-free ranking quality, for comparing detectors fairly
Accuracy is deliberately absent: ~92% of device-days are healthy, so "always healthy" scores 92%.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from fleetsense.detect import WARMUP_END
from fleetsense.simulate import FAULT_TYPES


def load_truth(data_dir: str | Path):
    d = Path(data_dir)
    return (pd.read_parquet(d / "labels_device_day.parquet"),
            pd.read_parquet(d / "faults_ground_truth.parquet"))


def evaluate(alerts: pd.DataFrame, scores: pd.DataFrame, features: pd.DataFrame,
             labels: pd.DataFrame, faults: pd.DataFrame, start=WARMUP_END) -> dict:
    lab = labels[labels.date >= start]
    a = alerts.merge(lab, on=["device_id", "date"], how="left")

    # Device-level recall + delay, per fault type
    eval_end = lab.date.max() + pd.Timedelta(days=1)
    per_type = {}
    for ft in FAULT_TYPES:
        fl = faults[(faults.fault_type == ft) & (faults.end_ts > start) & (faults.start_ts < eval_end)]
        hits = a[a[ft]].groupby("device_id").date.min()
        first = fl.set_index("device_id").start_ts.dt.normalize().clip(lower=start)
        caught = first.index.intersection(hits.index)
        delay = (hits[caught] - first[caught]).dt.days
        per_type[ft] = {"devices": len(fl), "caught": len(caught),
                        "recall": len(caught) / max(len(fl), 1),
                        "median_delay_days": float(delay.median()) if len(delay) else np.nan}

    # Ranking quality over all scored device-days
    s = scores[scores.date >= start].merge(lab, on=["device_id", "date"])
    pr_auc = average_precision_score(s.any_fault, s.score.fillna(0))

    # Incident level, for fleet-wide incidents: IT needs ONE early signal, not 323 tickets.
    # Detected on the first day >= 3 of the incident's devices are alerted while affected.
    incidents = {}
    for inc, g in faults.groupby("incident_id"):
        if len(g) < 10:
            continue                                  # device-level faults handled above
        ft = g.fault_type.iat[0]
        hit = a[a.device_id.isin(g.device_id) & a[ft]].groupby("date").size()
        hit = hit[hit >= 3]
        start_day = g.start_ts.min().normalize()
        incidents[inc] = {"detected": bool(len(hit)),
                          "delay_days": int((hit.index.min() - start_day).days) if len(hit) else None,
                          "devices_alerted_day1": int(hit.iat[0]) if len(hit) else 0}

    benign = a.merge(features[["device_id", "date", "known_event"]], on=["device_id", "date"])
    return {
        "incidents": incidents,
        "alerts": len(a),
        "precision": float(a.any_fault.mean()),
        "macro_recall": float(np.mean([v["recall"] for v in per_type.values()])),
        "pr_auc": float(pr_auc),
        "false_alarms_on_known_events": int((benign.known_event & ~benign.any_fault).sum()),
        "per_type": per_type,
    }
