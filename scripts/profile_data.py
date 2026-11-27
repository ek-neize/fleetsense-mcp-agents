"""Profile the generated data: does it look like a real fleet, and is every planted fault visible?

Run after the simulator:  python scripts/profile_data.py --data data
Writes reports/profile.md and reports/daily_crashes_retail.csv.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="reports")
args = ap.parse_args()
D, OUT = Path(args.data), Path(args.out)
OUT.mkdir(exist_ok=True)

dev = pd.read_parquet(D / "devices.parquet")
tel = pd.read_parquet(D / "telemetry.parquet")
gt = pd.read_parquet(D / "faults_ground_truth.parquet")
lines = []


def say(s=""):
    print(s)
    lines.append(s)


# ---- 1. Shape and data quality -------------------------------------------------
expected = len(dev) * 30 * 24
dups = tel.duplicated(["device_id", "ts"]).sum()
sentinel = (tel.battery_pct < 0).sum()
say("## 1. Shape and data quality")
say(f"- rows: {len(tel):,} (a perfect fleet would send {expected:,} hourly reports)")
say(f"- missing reports: {1 - (len(tel) - dups) / expected:.1%} of device-hours")
say(f"- duplicate (device, hour) rows: {dups:,}")
say(f"- battery_pct = -1 sentinel values: {sentinel:,}")
say(f"- null cells: {int(tel.isna().sum().sum())}")

clean = tel.drop_duplicates(["device_id", "ts"]).copy()
clean.loc[clean.battery_pct < 0, "battery_pct"] = np.nan

# ---- 2. Realism of healthy devices ------------------------------------------
faulty_ids = set(gt.device_id)
healthy = clean[~clean.device_id.isin(faulty_ids)]
say("\n## 2. Healthy devices look normal")
say(f"- starting battery health: median {dev.battery_health_start.median():.1f}%, "
    f"{(dev.battery_health_start < 80).mean():.1%} already below the 80% retire threshold")
say(f"- Wi-Fi RSSI (healthy): median {healthy.wifi_rssi_dbm.median():.0f} dBm, "
    f"{(healthy.wifi_rssi_dbm < -70).mean():.2%} of hours below -70")
day_min = healthy.assign(d=healthy.ts.dt.date).groupby(["device_id", "d"]).battery_pct.min()
say(f"- healthy device-days that hit <=5% battery: {(day_min <= 5).mean():.2%}")
say(f"- battery temp (healthy): {healthy.battery_temp_c.quantile(.05):.1f}-"
    f"{healthy.battery_temp_c.quantile(.95):.1f} C (5th-95th pct)")

# ---- 3. Is every planted fault visible? -------------------------------------
say("\n## 3. Fault signatures (faulty vs healthy, during the fault window)")
rows = []
for ftype, g in gt.groupby("fault_type"):
    w = clean.merge(g[["device_id", "start_ts", "end_ts"]], on="device_id")
    w = w[(w.ts >= w.start_ts) & (w.ts < w.end_ts)]
    if ftype == "battery_degradation":
        last = clean[clean.device_id.isin(g.device_id)].groupby("device_id").battery_health_pct.agg(["first", "last"])
        base = healthy.groupby("device_id").battery_health_pct.agg(["first", "last"])
        rows.append((ftype, "health lost over 30 days (pts)",
                     (last["first"] - last["last"]).median(), (base["first"] - base["last"]).median()))
    elif ftype == "rogue_app":
        retail_ok = healthy[healthy.device_id.isin(dev.device_id[dev.group == "Retail"])]
        ok_w = retail_ok[(retail_ok.ts >= g.start_ts.min()) & (retail_ok.ts < g.end_ts.max())]
        rows.append((ftype, "crashes per device-day", w.app_crashes.sum() / (len(w) / 24),
                     ok_w.app_crashes.sum() / (len(ok_w) / 24)))
        rows.append((ftype, "temp while active (C)", w[~w.is_charging & (w.data_mb > 2)].battery_temp_c.mean(),
                     ok_w[~ok_w.is_charging & (ok_w.data_mb > 2)].battery_temp_c.mean()))
    elif ftype == "wifi_dead_zone":
        rows.append((ftype, "median RSSI (dBm)", w.wifi_rssi_dbm.median(), healthy.wifi_rssi_dbm.median()))
        n_hours = ((g.end_ts - g.start_ts).dt.total_seconds() / 3600).sum()
        rows.append((ftype, "share of hours reported", len(w) / n_hours, (len(healthy) / (len(set(healthy.device_id)) * 720))))
    elif ftype == "storage_runaway":
        rows.append((ftype, "storage used at end (%)",
                     clean[clean.device_id.isin(g.device_id)].groupby("device_id").storage_used_pct.last().median(),
                     healthy.groupby("device_id").storage_used_pct.last().median()))
    elif ftype == "device_offline":
        rows.append((ftype, "reports after onset", len(w), 0))
sig = pd.DataFrame(rows, columns=["fault", "signal", "faulty", "healthy"])
say(sig.round(2).to_markdown(index=False))

# ---- 4. Benign look-alikes ---------------------------------------------------
say("\n## 4. Benign look-alikes (should NOT be flagged later)")
wh = clean[clean.device_id.isin(dev.device_id[dev.group == "Warehouse"])]
thx = wh[wh.ts.dt.strftime("%Y-%m-%d") == "2026-10-12"]
say(f"- Thanksgiving (Oct 12), warehouse data_mb per hour: {thx.data_mb.mean():.1f} "
    f"vs {wh.data_mb.mean():.1f} on average  (devices idle, not broken)")
mt = clean[clean.device_id.isin(dev.device_id[dev.site == "Mississauga DC"])]
say(f"- Mississauga maintenance (Oct 20) data_mb per hour: "
    f"{mt[mt.ts.dt.strftime('%Y-%m-%d') == '2026-10-20'].data_mb.mean():.1f}")

# ---- 5. Chart data: daily crashes, rogue-app devices vs rest of Retail -------
retail = clean[clean.device_id.isin(dev.device_id[dev.group == "Retail"])].copy()
retail["cohort"] = np.where(retail.device_id.isin(gt.device_id[gt.fault_type == "rogue_app"]),
                            "got update 4.2.0", "rest of Retail")
daily = (retail.assign(date=retail.ts.dt.strftime("%Y-%m-%d"))
         .groupby(["date", "cohort"])
         .agg(crashes=("app_crashes", "sum"), devices=("device_id", "nunique")))
daily["crashes_per_device"] = (daily.crashes / daily.devices).round(3)
daily.reset_index()[["date", "cohort", "crashes_per_device"]].to_csv(OUT / "daily_crashes_retail.csv", index=False)

(OUT / "profile.md").write_text("# Data profile\n\n" + "\n".join(lines) + "\n")
