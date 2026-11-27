"""Clean raw telemetry and turn it into one row per device per day.

Why daily? IT acts on devices, not on single hours. One row per device-day is also the
unit our answer key is labelled in, so detection and evaluation line up exactly.

Only telemetry, device attributes and known_events are read here. The answer key
(faults_ground_truth, labels_device_day) is never touched in this module.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ACTIVE_MB = 2.0   # an hour counts as "in use" when it moved more than 2 MB of data


def load_clean(data_dir: str | Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """Read the files models may use, fix known data-quality issues, report what changed."""
    d = Path(data_dir)
    tel = pd.read_parquet(d / "telemetry.parquet")
    devices = pd.read_parquet(d / "devices.parquet")
    events = pd.read_parquet(d / "known_events.parquet")

    n_raw = len(tel)
    tel = tel.drop_duplicates(["device_id", "ts"])                 # agent upload retries
    n_dup = n_raw - len(tel)
    sentinel = tel.battery_pct < 0                                  # failed sensor read
    tel.loc[sentinel, "battery_pct"] = np.nan                       # unknown, not zero
    report = {"raw_rows": n_raw, "duplicates_dropped": int(n_dup),
              "battery_sentinels_to_nan": int(sentinel.sum()), "clean_rows": len(tel)}
    return tel.sort_values(["device_id", "ts"], ignore_index=True), devices, events, report


def _closed_days(devices: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """device x date pairs where a known benign event means the site was not working."""
    rows = []
    for e in events.itertuples():
        scope = e.scope.split(",")
        hit = devices.device_id[devices.group.isin(scope) | devices.site.isin(scope)]
        rows += [{"device_id": x, "date": pd.Timestamp(e.date)} for x in hit]
    return pd.DataFrame(rows, columns=["device_id", "date"]).assign(known_event=True)


def build_daily_features(tel: pd.DataFrame, devices: pd.DataFrame,
                         events: pd.DataFrame) -> pd.DataFrame:
    t = tel.copy()
    t["date"] = t.ts.dt.normalize()
    t["active"] = t.data_mb > ACTIVE_MB

    # Battery drop between two consecutive hours, only while in use and off the charger.
    g = t.groupby("device_id")
    gap = t.ts - g.ts.shift()
    drop = g.battery_pct.shift() - t.battery_pct
    ok = (gap == pd.Timedelta(hours=1)) & t.active & ~t.is_charging & drop.notna()
    t["drain"] = drop.where(ok)
    t["temp_active"] = t.battery_temp_c.where(t.active)

    daily = t.groupby(["device_id", "date"]).agg(
        n_reports=("ts", "size"),
        last_report=("ts", "max"),
        active_hours=("active", "sum"),
        drain_per_active_hr=("drain", "mean"),
        min_battery=("battery_pct", "min"),
        temp_active=("temp_active", "mean"),
        crashes=("app_crashes", "sum"),
        rssi_median=("wifi_rssi_dbm", "median"),
        battery_health=("battery_health_pct", "last"),
        storage_used=("storage_used_pct", "last"),
        app_version=("app_version", lambda s: s.mode().iat[0]),
    ).reset_index()

    # Full grid: a device that sent NOTHING today still gets a row (with n_reports = 0).
    days = pd.date_range(t.date.min(), t.date.max(), freq="D")
    grid = pd.MultiIndex.from_product([devices.device_id, days],
                                      names=["device_id", "date"]).to_frame(index=False)
    f = grid.merge(daily, how="left", on=["device_id", "date"])
    f["n_reports"] = f.n_reports.fillna(0).astype(int)
    f["active_hours"] = f.active_hours.fillna(0).astype(int)
    f["crashes"] = f.crashes.fillna(0).astype(int)

    # Hours since the device was last heard from, measured at the end of each day.
    f["last_report"] = f.groupby("device_id").last_report.ffill()
    day_end = f.date + pd.Timedelta(days=1)
    f["hours_since_report"] = ((day_end - f.last_report).dt.total_seconds() / 3600).fillna(24 * (
        f.groupby("device_id").cumcount() + 1))

    # Day-over-day changes (slow faults show up as a change in trend, not a level).
    gd = f.groupby("device_id")
    f["health_drop_1d"] = gd.battery_health.shift() - f.battery_health
    f["storage_growth_1d"] = f.storage_used - gd.storage_used.shift()
    f["crashes_per_active_hr"] = f.crashes / f.active_hours.replace(0, np.nan)

    f = f.merge(devices[["device_id", "site", "group", "ap_zone"]], on="device_id")
    f = f.merge(_closed_days(devices, events), how="left", on=["device_id", "date"])
    f["known_event"] = f.known_event.fillna(False).astype(bool)
    return f.drop(columns="last_report")
