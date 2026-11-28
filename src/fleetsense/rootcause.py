"""Root-cause classifier: given a device-day, which fault is most likely behind it?

Step 2 says "something is wrong". This says "probably X, because of A, B, C".

Design rules (each one is an interview answer):
  * Features describe MECHANISMS, never IDENTITIES. No app-version string, site, zone or
    group: a model that learns "version 4.2.0 = bad" or "Retail = bad" is memorising this
    fleet's history and would fail on the next bad release. Instead we give it fleet CONTEXT
    that generalises: "devices on this version crash 7x more than the fleet today".
  * Train on one fleet (seed 42), test on another (seed 7).
  * Reason codes come from SHAP values (XGBoost's pred_contribs), per prediction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import xgboost as xgb

from fleetsense.detect import FEATURES, WARMUP_END, robust_z_matrix
from fleetsense.simulate import FAULT_TYPES

CLASSES = ["none"] + FAULT_TYPES

LEVEL_FEATURES = ["n_reports", "hours_since_report", "drain_per_active_hr", "temp_active",
                  "crashes_per_active_hr", "rssi_median", "health_drop_1d", "storage_growth_1d",
                  "min_battery", "battery_health", "storage_used"]
CONTEXT_FEATURES = ["zone_low_rssi_share", "zone_report_share", "version_age_days",
                    "version_crash_ratio", "version_temp_delta", "version_drain_ratio"]
Z_FEATURES = [f"z_{c}" for c in FEATURES]
MODEL_FEATURES = LEVEL_FEATURES + Z_FEATURES + CONTEXT_FEATURES
BANNED = {"app_version", "site", "group", "ap_zone", "device_id"}   # identities, not mechanisms


def context_features(f: pd.DataFrame) -> pd.DataFrame:
    """Fleet context per device-day, from telemetry features only (no labels).

    zone_*    : is this device's whole Wi-Fi zone struggling today? (dead zone vs one bad device)
    version_* : are devices on this app version behaving worse than the fleet today?
                (bad release vs one bad battery). Uses the version as a GROUP KEY only.
    """
    c = f[["device_id", "date", "site", "ap_zone", "app_version", "rssi_median", "n_reports",
           "crashes_per_active_hr", "temp_active", "drain_per_active_hr", "group"]].copy()
    zone = c.groupby(["site", "ap_zone", "date"])
    c["zone_low_rssi_share"] = zone.rssi_median.transform(lambda s: (s < -70).mean())
    c["zone_report_share"] = zone.n_reports.transform("mean") / 24

    first_seen = c.dropna(subset=["app_version"]).groupby("app_version").date.min()
    c["version_age_days"] = (c.date - c.app_version.map(first_seen)).dt.days

    # Compare a version's devices with the fleet on the same day and in the same group
    # (warehouse and hospital devices drain differently, so compare like with like).
    day_grp = c.groupby(["date", "group"])
    ver = c.groupby(["date", "group", "app_version"])
    c["version_crash_ratio"] = (ver.crashes_per_active_hr.transform("mean") + 0.01) / \
                               (day_grp.crashes_per_active_hr.transform("mean") + 0.01)
    c["version_temp_delta"] = ver.temp_active.transform("mean") - day_grp.temp_active.transform("mean")
    c["version_drain_ratio"] = ver.drain_per_active_hr.transform("mean") / \
                               day_grp.drain_per_active_hr.transform("mean")
    return c[["device_id", "date"] + CONTEXT_FEATURES]


def build_table(f: pd.DataFrame) -> pd.DataFrame:
    """Model-ready table: levels + per-feature z-scores + fleet context, scored days only."""
    t = f.merge(robust_z_matrix(f), on=["device_id", "date"]).merge(
        context_features(f), on=["device_id", "date"])
    return t[t.date >= WARMUP_END].reset_index(drop=True)


def attach_labels(t: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Add `cause` (single label) and `true_causes` (set). Days with 2+ faults get cause=None."""
    t = t.merge(labels, on=["device_id", "date"])
    active = t[FAULT_TYPES].to_numpy()
    names = np.array(FAULT_TYPES)
    t["true_causes"] = [frozenset(names[row]) or frozenset({"none"}) for row in active]
    n = active.sum(axis=1)
    t["cause"] = np.where(n == 0, "none", np.where(n == 1, names[active.argmax(axis=1)], None))
    return t


def train(t: pd.DataFrame, features: list = MODEL_FEATURES, seed: int = 42) -> xgb.XGBClassifier:
    assert not BANNED & set(features), "identity columns must never be features"
    d = t[t.cause.notna()]                                   # skip ambiguous multi-fault days
    y = d.cause.map({c: i for i, c in enumerate(CLASSES)}).to_numpy()
    counts = np.bincount(y, minlength=len(CLASSES))
    weight = (len(y) / (len(CLASSES) * np.maximum(counts, 1)))[y]   # balance rare faults vs 'none'
    model = xgb.XGBClassifier(objective="multi:softprob", n_estimators=300, max_depth=4,
                              learning_rate=0.1, subsample=0.8, colsample_bytree=0.8,
                              random_state=seed, n_jobs=4)
    model.fit(d[features], y, sample_weight=weight)
    return model


def predict(model: xgb.XGBClassifier, t: pd.DataFrame, features: list = MODEL_FEATURES,
            n_reasons: int = 3) -> pd.DataFrame:
    """Predicted cause, its probability, and the top SHAP reason codes for that cause."""
    X = t[features]
    proba = model.predict_proba(X)
    k = proba.argmax(axis=1)
    contrib = model.get_booster().predict(xgb.DMatrix(X), pred_contribs=True)  # [n, class, feat+1]
    picked = contrib[np.arange(len(X)), k, :-1]                                # drop bias column
    order = np.argsort(-picked, axis=1)[:, :n_reasons]
    feats = np.array(features)
    reasons = [", ".join(f"{feats[j]}={X.iat[i, j]:.2f}" for j in order[i] if picked[i, j] > 0)
               for i in range(len(X))]
    return pd.DataFrame({"device_id": t.device_id.to_numpy(), "date": t.date.to_numpy(),
                         "pred_cause": np.array(CLASSES)[k], "confidence": proba.max(axis=1).round(3),
                         "reasons": reasons})


# Baseline to beat: map Step 2's single reason code straight to a cause.
REASON_TO_CAUSE = {
    "silent_24h": "device_offline", "n_reports": "device_offline", "hours_since_report": "device_offline",
    "wifi_below_-75dBm": "wifi_dead_zone", "rssi_median": "wifi_dead_zone",
    "storage_95pct": "storage_runaway", "storage_growth_1d": "storage_runaway",
    "drain_per_active_hr": "battery_degradation", "health_drop_1d": "battery_degradation",
    "temp_active": "battery_degradation", "min_battery": "battery_degradation",
    "crashes": "rogue_app",
}


def baseline_predict(alerts: pd.DataFrame) -> pd.Series:
    return alerts.reason.map(REASON_TO_CAUSE).fillna("none")
