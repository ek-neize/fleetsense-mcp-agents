"""Generate the synthetic FleetSense dataset.

Pipeline (each function does one job, so each can be tested on its own):

    build_devices      -> who is in the fleet (observable device attributes)
    plan_faults        -> which devices break, how and when (the GROUND TRUTH)
    simulate_telemetry -> hour-by-hour reports, computed from physics + the fault plan
    add_data_quality_noise -> realistic glitches that are NOT faults
    build_day_labels   -> device x day answer key, used only for evaluation

Run:  python -m fleetsense.simulate --out data
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from fleetsense import config as C

FAULT_TYPES = ["battery_degradation", "storage_runaway", "device_offline",
               "rogue_app", "wifi_dead_zone"]


# ---------------------------------------------------------------------------
# 1. Devices
# ---------------------------------------------------------------------------
def build_devices(rng: np.random.Generator) -> tuple[pd.DataFrame, dict]:
    """Return (observable device table, hidden per-device traits).

    Hidden traits (like how heavily a worker uses their device) exist in real life
    but are never reported by the device, so models must not see them.
    """
    sites = list(C.SITES)
    # Warehouses carry more devices than stores or hospital units.
    weights = np.array([0.22, 0.22, 0.14, 0.14, 0.14, 0.14])
    site = rng.choice(sites, size=C.N_DEVICES, p=weights / weights.sum())
    group = np.array([C.SITES[s]["group"] for s in site])
    zone = rng.integers(1, 5, size=C.N_DEVICES)

    model_by_group = {"Warehouse": "Rugged handheld", "Retail": "Rugged handheld",
                      "Healthcare": "Clinical smartphone"}
    cycles = rng.uniform(*C.START_CYCLES_RANGE, size=C.N_DEVICES)
    # Health from age: 20 points lost per 500 cycles, +-10% battery-to-battery variation.
    health = 100 - cycles * C.HEALTH_LOSS_PER_CYCLE * rng.uniform(0.9, 1.1, C.N_DEVICES)

    devices = pd.DataFrame({
        "device_id": [f"DEV-{i:05d}" for i in range(1, C.N_DEVICES + 1)],
        "site": site,
        "group": group,
        "ap_zone": zone,
        "model": [model_by_group[g] for g in group],
        "os": "Android",
        "battery_cycles_start": cycles.round(0).astype(int),
        "battery_health_start": health.round(1),
        "storage_used_start": rng.uniform(*C.START_STORAGE_RANGE, C.N_DEVICES).round(1),
    })
    hidden = {
        # Some workers scan more than others: +-15% around the group's drain rate.
        "usage_multiplier": rng.uniform(0.85, 1.15, C.N_DEVICES),
        "storage_growth": np.clip(rng.normal(*C.STORAGE_GROWTH_PCT_DAY, C.N_DEVICES), 0.02, None),
    }
    return devices, hidden


# ---------------------------------------------------------------------------
# 2. Fault plan (ground truth)
# ---------------------------------------------------------------------------
def plan_faults(rng: np.random.Generator, devices: pd.DataFrame,
                plan: C.FaultPlan) -> pd.DataFrame:
    start = pd.Timestamp(C.START)
    end_of_window = start + pd.Timedelta(days=C.N_DAYS)
    rows = []

    # Device-level faults: sampled WITHOUT replacement so one device has at most one of them.
    n = len(devices)
    counts = {
        "battery_degradation": round(n * plan.battery_degradation_share),
        "storage_runaway": round(n * plan.storage_runaway_share),
        "device_offline": round(n * plan.device_offline_share),
    }
    chosen = rng.permutation(n)
    i = 0
    for ftype, k in counts.items():
        for idx in chosen[i:i + k]:
            onset_day = rng.integers(*plan.onset_day_range)
            onset = start + pd.Timedelta(days=int(onset_day), hours=int(rng.integers(0, 24)))
            rows.append({"incident_id": f"INC-{ftype.upper()}-{devices.device_id[idx]}",
                         "device_id": devices.device_id[idx], "fault_type": ftype,
                         "start_ts": onset, "end_ts": end_of_window})
        i += k

    # Fleet incident: bad app update to a share of one group's devices.
    pool = devices.index[devices.group == plan.rogue_app_group].to_numpy()
    hit = rng.choice(pool, size=round(len(pool) * plan.rogue_app_rollout_share), replace=False)
    for idx in hit:
        rows.append({"incident_id": "INC-ROGUE-APP-4.2.0", "device_id": devices.device_id[idx],
                     "fault_type": "rogue_app", "start_ts": pd.Timestamp(plan.rogue_app_start),
                     "end_ts": pd.Timestamp(plan.rogue_app_end)})

    # Fleet incident: one access point fails; every device in that zone is affected.
    zone_mask = (devices.site == plan.dead_zone_site) & (devices.ap_zone == plan.dead_zone_zone)
    for idx in devices.index[zone_mask]:
        rows.append({"incident_id": "INC-WIFI-DEADZONE-BRAMPTON-Z3",
                     "device_id": devices.device_id[idx], "fault_type": "wifi_dead_zone",
                     "start_ts": pd.Timestamp(plan.dead_zone_start),
                     "end_ts": pd.Timestamp(plan.dead_zone_end)})

    faults = pd.DataFrame(rows)
    return faults.merge(devices[["device_id", "site", "group"]], on="device_id")


def known_events(plan: C.FaultPlan) -> pd.DataFrame:
    """Benign events a naive detector would flag. They are NOT faults."""
    rows = [{"date": d, "scope": ",".join(groups), "event": "public holiday (Thanksgiving)",
             "is_fault": False} for d, groups in C.HOLIDAYS.items()]
    rows.append({"date": plan.maintenance_date, "scope": plan.maintenance_site,
                 "event": "planned maintenance - devices docked all day", "is_fault": False})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3. Telemetry
# ---------------------------------------------------------------------------
def _fault_mask(faults, ftype, devices, times) -> np.ndarray:
    """Boolean matrix [hour, device]: True while that fault is active on that device."""
    mask = np.zeros((len(times), len(devices)), dtype=bool)
    pos = pd.Series(np.arange(len(devices)), index=devices.device_id)
    for r in faults[faults.fault_type == ftype].itertuples():
        mask[(times >= r.start_ts) & (times < r.end_ts), pos[r.device_id]] = True
    return mask


def simulate_telemetry(rng, devices, hidden, faults, plan: C.FaultPlan) -> pd.DataFrame:
    H, D = C.N_DAYS * 24, len(devices)
    times = pd.date_range(C.START, periods=H, freq="h")
    hour, weekday, date = times.hour.to_numpy(), times.day_of_week.to_numpy(), times.strftime("%Y-%m-%d")
    group, site = devices.group.to_numpy(), devices.site.to_numpy()

    # --- When is each device in use? [hour, device] ---
    active = np.zeros((H, D), dtype=bool)
    for g, spec in C.GROUPS.items():
        cols = group == g
        on = np.isin(hour, spec["active_hours"]) & ~np.isin(weekday, spec["closed_weekdays"])
        on &= ~np.array([g in C.HOLIDAYS.get(d, []) for d in date])
        active[np.ix_(on, cols)] = True
    active[np.ix_(date == plan.maintenance_date, site == plan.maintenance_site)] = False

    m = {f: _fault_mask(faults, f, devices, times) for f in FAULT_TYPES}

    # Nights a device is left off its dock (benign). Decided once per device per day.
    forgot = rng.random((C.N_DAYS, D)) < C.P_FORGET_DOCK
    day_idx = np.arange(H) // 24

    # Per-device constants
    base_drain = np.array([C.GROUPS[g]["drain_pct_hr"] for g in group]) * hidden["usage_multiplier"]
    site_rssi = {s: rng.normal(C.SITE_RSSI_MEAN, C.SITE_RSSI_SD) for s in C.SITES}
    zone_off = {(s, z): rng.normal(0, C.ZONE_RSSI_SD) for s in C.SITES for z in range(1, 5)}
    dev_rssi = np.array([site_rssi[s] + zone_off[(s, z)] for s, z in
                         zip(site, devices.ap_zone)]) + rng.normal(0, C.DEVICE_RSSI_SD, D)

    # State that carries from hour to hour
    battery = rng.uniform(80, 100, D)
    health = devices.battery_health_start.to_numpy(dtype=float).copy()
    storage = devices.storage_used_start.to_numpy(dtype=float).copy()

    out = {k: np.full((H, D), np.nan) for k in
           ["battery_pct", "battery_health_pct", "battery_temp_c", "wifi_rssi_dbm",
            "storage_used_pct", "app_crashes", "data_mb"]}
    online = np.zeros((H, D), dtype=bool)
    charging = np.zeros((H, D), dtype=bool)

    for h in range(H):
        act = active[h] & ~m["device_offline"][h]
        deg, rogue = m["battery_degradation"][h], m["rogue_app"][h]

        # Battery: drain while working, charge on the dock otherwise.
        drain = base_drain / (health / 100.0)          # worn battery = fewer mAh = faster % drop
        drain *= np.where(deg, plan.battery_degradation_drain_x, 1.0)
        drain *= np.where(rogue, plan.rogue_app_drain_x, 1.0)
        drain *= rng.normal(1.0, 0.08, D)
        docked = ~act & ~forgot[day_idx[h]]
        used = np.where(act, drain, np.where(docked, 0.0, C.IDLE_DRAIN_PCT_HR))
        gained = np.where(docked, np.minimum(C.CHARGE_PCT_HR, 100 - battery), 0.0)
        battery = np.clip(battery - used + gained, 0, 100)
        charging[h] = docked & (gained > 0)

        # Ageing: cycles = % discharged / 100; faulty batteries age much faster.
        health -= (used / 100.0) * C.HEALTH_LOSS_PER_CYCLE * np.where(
            deg, plan.battery_degradation_ageing_x, 1.0)
        health = np.clip(health, 40, 100)

        temp = np.where(charging[h], C.TEMP_CHARGING, np.where(act, C.TEMP_ACTIVE, C.TEMP_IDLE))
        temp = temp + np.where(rogue & act, plan.rogue_app_temp_add, 0) \
                    + np.where(deg & act, 3.0, 0) + rng.normal(0, C.TEMP_NOISE, D)

        rssi = dev_rssi + rng.normal(0, C.HOURLY_RSSI_SD, D)
        rssi -= np.where(m["wifi_dead_zone"][h], plan.dead_zone_rssi_drop, 0)

        storage = storage + hidden["storage_growth"] / 24 \
            + np.where(m["storage_runaway"][h], plan.storage_runaway_pct_day / 24, 0)
        storage = np.clip(storage, 0, 99.5)

        crash_rate = np.where(rogue, plan.rogue_app_crash_rate, C.CRASH_RATE_ACTIVE)
        crash_rate = np.where(storage > 90, 0.3, crash_rate)
        crashes = np.where(act, rng.poisson(crash_rate), 0)
        data_mb = np.where(act, np.clip(rng.normal(*C.DATA_MB_ACTIVE, D), 0, None), C.DATA_MB_IDLE)

        # Does the report reach the server? Not if lost/off, battery flat, or Wi-Fi too weak.
        weak = (rssi < C.RSSI_UNRELIABLE) & (rng.random(D) < C.P_DROP_WHEN_UNRELIABLE)
        online[h] = ~m["device_offline"][h] & (battery > 0) & ~weak

        for k, v in [("battery_pct", battery), ("battery_health_pct", health),
                     ("battery_temp_c", temp), ("wifi_rssi_dbm", rssi),
                     ("storage_used_pct", storage), ("app_crashes", crashes),
                     ("data_mb", data_mb)]:
            out[k][h] = v

    # App version: 4.1.0 everywhere; 4.2.0 on rollout devices; 4.2.1 hotfix to all of Retail.
    version = np.full((H, D), "4.1.0", dtype=object)
    version[m["rogue_app"]] = "4.2.0"
    after = times >= pd.Timestamp(plan.rogue_app_end)
    version[np.ix_(after, group == plan.rogue_app_group)] = "4.2.1"

    # Flatten [hour, device] -> long table, keeping only reports that arrived.
    hh, dd = np.nonzero(online)
    tel = pd.DataFrame({
        "ts": times[hh],
        "device_id": devices.device_id.to_numpy()[dd],
        "battery_pct": out["battery_pct"][hh, dd].round(1),
        "battery_health_pct": out["battery_health_pct"][hh, dd].round(1),
        "battery_temp_c": out["battery_temp_c"][hh, dd].round(1),
        "is_charging": charging[hh, dd],
        "wifi_rssi_dbm": out["wifi_rssi_dbm"][hh, dd].round(0),
        "storage_used_pct": out["storage_used_pct"][hh, dd].round(1),
        "app_crashes": out["app_crashes"][hh, dd].astype(int),
        "data_mb": out["data_mb"][hh, dd].round(1),
        "app_version": version[hh, dd],
    })
    return tel.sort_values(["device_id", "ts"], ignore_index=True)


# ---------------------------------------------------------------------------
# 4. Data-quality noise (NOT faults)
# ---------------------------------------------------------------------------
def add_data_quality_noise(rng, tel: pd.DataFrame) -> pd.DataFrame:
    tel = tel.copy()
    bad = rng.random(len(tel)) < C.P_BATTERY_SENTINEL
    tel.loc[bad, "battery_pct"] = -1.0                         # sensor read failed
    dup = tel[rng.random(len(tel)) < C.P_DUPLICATE_ROW]        # agent retried the upload
    return pd.concat([tel, dup]).sort_values(["device_id", "ts"], ignore_index=True)


# ---------------------------------------------------------------------------
# 5. Answer key: device x day labels (for EVALUATION ONLY - never a model feature)
# ---------------------------------------------------------------------------
def build_day_labels(devices, faults) -> pd.DataFrame:
    days = pd.date_range(C.START, periods=C.N_DAYS, freq="D")
    grid = pd.MultiIndex.from_product([devices.device_id, days],
                                      names=["device_id", "date"]).to_frame(index=False)
    for f in FAULT_TYPES:
        grid[f] = False
    for r in faults.itertuples():
        hit = (grid.device_id == r.device_id) & (grid.date + pd.Timedelta(days=1) > r.start_ts) \
              & (grid.date < r.end_ts)
        grid.loc[hit, r.fault_type] = True
    grid["any_fault"] = grid[FAULT_TYPES].any(axis=1)
    return grid


# ---------------------------------------------------------------------------
def generate(out_dir: str | Path = "data", seed: int = C.SEED) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    plan = C.FaultPlan()

    devices, hidden = build_devices(rng)
    faults = plan_faults(rng, devices, plan)
    tel = add_data_quality_noise(rng, simulate_telemetry(rng, devices, hidden, faults, plan))
    labels = build_day_labels(devices, faults)
    events = known_events(plan)

    devices.to_parquet(out / "devices.parquet", index=False)
    tel.to_parquet(out / "telemetry.parquet", index=False)
    faults.to_parquet(out / "faults_ground_truth.parquet", index=False)
    labels.to_parquet(out / "labels_device_day.parquet", index=False)
    events.to_parquet(out / "known_events.parquet", index=False)

    card = {
        "seed": seed,
        "window": [C.START, str(pd.Timestamp(C.START) + pd.Timedelta(days=C.N_DAYS))],
        "devices": len(devices),
        "telemetry_rows": len(tel),
        "fault_rows_by_type": faults.fault_type.value_counts().to_dict(),
        "faulty_device_days": int(labels.any_fault.sum()),
        "telemetry_sha256": hashlib.sha256(
            pd.util.hash_pandas_object(tel, index=False).values.tobytes()).hexdigest(),
    }
    (out / "data_card.json").write_text(json.dumps(card, indent=2, default=str))
    return card


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--seed", type=int, default=C.SEED)
    print(json.dumps(generate(ap.parse_args().out, ap.parse_args().seed), indent=2, default=str))
