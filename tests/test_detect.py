"""Tests for cleaning, features and detectors, on small hand-made data (fast, no simulator)."""
import numpy as np
import pandas as pd
import pytest

from fleetsense.detect import (FEATURES, isolation_forest_scores, robust_z_scores,
                               rule_scores, top_k_alerts)
from fleetsense.features import build_daily_features


def toy_features(n_dev=6, n_days=20, seed=0):
    """A complete device x day grid with normal-looking values."""
    rng = np.random.default_rng(seed)
    days = pd.date_range("2026-10-01", periods=n_days, freq="D")
    f = pd.MultiIndex.from_product([[f"D{i}" for i in range(n_dev)], days],
                                   names=["device_id", "date"]).to_frame(index=False)
    n = len(f)
    f["n_reports"] = 24
    f["hours_since_report"] = 1.0
    f["drain_per_active_hr"] = rng.normal(5, 0.3, n)
    f["temp_active"] = rng.normal(28, 0.5, n)
    f["crashes"] = rng.poisson(0.2, n)
    f["rssi_median"] = rng.normal(-58, 2, n)
    f["health_drop_1d"] = 0.0
    f["storage_growth_1d"] = rng.normal(0.15, 0.03, n)
    f["min_battery"] = rng.normal(40, 5, n)
    f["storage_used"] = 50.0
    f["group"] = "Warehouse"
    f["known_event"] = False
    return f


def test_no_lookahead():
    """Changing day 15 must not change any score before day 15."""
    f = toy_features()
    g = f.copy()
    late = g.date >= "2026-10-15"
    g.loc[late, "drain_per_active_hr"] += 50
    g.loc[late, "rssi_median"] -= 30
    cut = f.date < "2026-10-15"
    for fn in (robust_z_scores, isolation_forest_scores):
        a, b = fn(f)[cut.to_numpy()], fn(g)[cut.to_numpy()]
        np.testing.assert_allclose(a.score.to_numpy(), b.score.to_numpy(), equal_nan=True)


def test_robust_z_flags_a_spike_and_names_it():
    f = toy_features()
    hit = (f.device_id == "D2") & (f.date == "2026-10-12")
    f.loc[hit, "drain_per_active_hr"] = 12.0
    z = robust_z_scores(f)
    row = z[(z.device_id == "D2") & (z.date == "2026-10-12")].iloc[0]
    assert row.score > 5 and row.reason == "drain_per_active_hr"


def test_known_event_suppresses_activity_features():
    f = toy_features()
    hit = (f.device_id == "D1") & (f.date == "2026-10-12")
    f.loc[hit, "min_battery"] = 100.0           # docked all day: unusual, but harmless
    f.loc[hit, "drain_per_active_hr"] = np.nan
    f.loc[hit, "known_event"] = True
    z = robust_z_scores(f)
    assert z[(z.device_id == "D1") & (z.date == "2026-10-12")].score.iloc[0] < 5


def test_rules():
    f = toy_features(n_dev=1, n_days=3)
    f.loc[0, "hours_since_report"] = 30
    f.loc[1, "storage_used"] = 97
    f.loc[2, "rssi_median"] = -79
    assert list(rule_scores(f).reason) == ["silent_24h", "storage_95pct", "wifi_below_-75dBm"]


def test_top_k_capacity_cooldown_and_minimum():
    days = pd.date_range("2026-10-08", periods=3, freq="D")
    s = pd.DataFrame([{"device_id": d, "date": day, "score": sc}
                      for day in days for d, sc in [("A", 9), ("B", 8), ("C", 7), ("D", 2)]])
    a = top_k_alerts(s, k=2, min_score=5, cooldown=7)
    assert a.groupby("date").size().max() <= 2          # never more than capacity
    assert a.device_id.value_counts().max() == 1        # nobody alerted twice within cooldown
    assert "D" not in set(a.device_id)                  # below the minimum score
    assert list(a.device_id) == ["A", "B", "C"]         # C gets a slot once A, B are cooling down


def test_features_clean_and_complete():
    ts = pd.to_datetime(["2026-10-01 08:00", "2026-10-01 08:00", "2026-10-01 09:00"])
    tel = pd.DataFrame({"ts": ts, "device_id": "A", "battery_pct": [90, 90, -1],
                        "battery_health_pct": 90.0, "battery_temp_c": 28.0, "is_charging": False,
                        "wifi_rssi_dbm": -58.0, "storage_used_pct": 50.0, "app_crashes": 0,
                        "data_mb": 20.0, "app_version": "4.1.0"})
    tel = tel.drop_duplicates(["device_id", "ts"])
    tel.loc[tel.battery_pct < 0, "battery_pct"] = np.nan
    devices = pd.DataFrame({"device_id": ["A", "B"], "site": "S", "group": "Warehouse", "ap_zone": 1})
    events = pd.DataFrame(columns=["date", "scope", "event", "is_fault"])
    f = build_daily_features(tel, devices, events)
    assert len(f) == 2                                   # silent device B still gets a row
    assert f.set_index("device_id").n_reports.to_dict() == {"A": 2, "B": 0}
    assert f.loc[f.device_id == "A", "min_battery"].iat[0] == 90   # -1 was not treated as 0 %
    assert set(FEATURES) <= set(f.columns)
