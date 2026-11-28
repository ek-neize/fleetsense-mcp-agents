"""Tests for the root-cause table and the battery forecast (small hand-made data)."""
import numpy as np
import pandas as pd
import pytest

from fleetsense.forecast import backtest, forecast
from fleetsense.rootcause import (BANNED, MODEL_FEATURES, attach_labels, context_features, train)
from fleetsense.simulate import FAULT_TYPES


def test_no_identity_features():
    """The model must never see version names, sites, zones or groups (shortcut learning)."""
    assert not BANNED & set(MODEL_FEATURES)
    with pytest.raises(AssertionError):
        train(pd.DataFrame({"cause": ["none"]}), features=["app_version"])


def test_zone_context():
    """3 of 4 devices in zone 1 have weak Wi-Fi today -> share 0.75; zone 2 is fine."""
    day = pd.Timestamp("2026-10-10")
    f = pd.DataFrame({
        "device_id": list("ABCDE"), "date": day, "site": "S", "ap_zone": [1, 1, 1, 1, 2],
        "app_version": "4.1.0", "group": "Warehouse", "rssi_median": [-78, -79, -77, -58, -57],
        "n_reports": 24, "crashes_per_active_hr": 0.0, "temp_active": 28.0, "drain_per_active_hr": 5.0})
    c = context_features(f).set_index("device_id")
    assert c.loc["A", "zone_low_rssi_share"] == 0.75
    assert c.loc["E", "zone_low_rssi_share"] == 0.0


def test_version_context_flags_a_crashing_version():
    day = pd.Timestamp("2026-10-12")
    f = pd.DataFrame({
        "device_id": list("ABCD"), "date": day, "site": "S", "ap_zone": 1, "group": "Retail",
        "app_version": ["4.2.0", "4.2.0", "4.1.0", "4.1.0"], "rssi_median": -58.0, "n_reports": 24,
        "crashes_per_active_hr": [0.15, 0.15, 0.02, 0.02], "temp_active": [32.0, 32.0, 28.0, 28.0],
        "drain_per_active_hr": [7.0, 7.0, 4.0, 4.0]})
    c = context_features(f).set_index("device_id")
    assert c.loc["A", "version_crash_ratio"] > 1.5 > c.loc["C", "version_crash_ratio"]
    assert c.loc["A", "version_temp_delta"] > 0 > c.loc["C", "version_temp_delta"]


def test_multi_fault_days_are_ambiguous():
    t = pd.DataFrame({"device_id": ["A", "B", "C"], "date": pd.Timestamp("2026-10-12")})
    labels = t.copy()
    for ft in FAULT_TYPES:
        labels[ft] = False
    labels.loc[1, "rogue_app"] = True
    labels.loc[2, ["rogue_app", "battery_degradation"]] = True
    labels["any_fault"] = labels[FAULT_TYPES].any(axis=1)
    out = attach_labels(t, labels)
    assert list(out.cause[:2]) == ["none", "rogue_app"] and pd.isna(out.cause.iat[2])
    assert out.true_causes.iat[2] == frozenset({"rogue_app", "battery_degradation"})


def _health(series_by_device, start="2026-10-03"):
    days = pd.date_range(start, periods=len(next(iter(series_by_device.values()))), freq="D")
    return pd.DataFrame([{"device_id": d, "date": day, "battery_health": h}
                         for d, hs in series_by_device.items() for day, h in zip(days, hs)])


def test_forecast_math():
    f = _health({"falling": 87 - 0.5 * np.arange(14),      # 80.5 at cutoff, -0.5/day -> 1 day
                 "flat": np.full(14, 90.0),
                 "old": np.full(14, 78.0)})
    fc = forecast(f, "2026-10-16").set_index("device_id")
    assert fc.loc["falling", "days_to_threshold"] == pytest.approx(1.0)
    assert fc.loc["flat", "days_to_threshold"] == np.inf
    assert fc.loc["old", "status"] == "replace now"


def test_forecast_never_uses_data_after_cutoff():
    f = _health({"a": 90 - 0.1 * np.arange(28), "b": np.full(28, 85.0)})
    g = f.copy()
    g.loc[g.date > "2026-10-16", "battery_health"] = 50.0       # the future changes wildly
    pd.testing.assert_frame_equal(forecast(f, "2026-10-16"), forecast(g, "2026-10-16"))


def test_backtest_counts():
    f = _health({"crosses": 85 - 0.3 * np.arange(28),   # 81.1 at cutoff, below 80 ~4 days later
                 "stays": np.full(28, 95.0)})
    fc = forecast(f, "2026-10-16")
    r = backtest(f, fc, "2026-10-16")
    assert r["actually_crossed"] == 1 and r["recall"] == 1.0 and r["precision"] == 1.0
