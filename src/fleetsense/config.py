"""Simulation parameters for the synthetic device fleet.

Every number here is either
  (a) ANCHORED to a public source (cited in the comment), or
  (b) an ASSUMPTION we chose on purpose (marked "ASSUMPTION" with the reason).

Interview tip: being able to say which numbers are sourced and which are assumed
is the difference between "I made up some data" and "I designed a simulation".
"""
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Time window
# --------------------------------------------------------------------------
START = "2026-10-01 00:00"   # 30 days of hourly telemetry
N_DAYS = 30
SEED = 42                    # one seed -> the exact same dataset every run

# --------------------------------------------------------------------------
# Fleet shape
# --------------------------------------------------------------------------
N_DEVICES = 2000

# Six sites, two per business group. Zones = areas covered by one Wi-Fi access point.
# ASSUMPTION: names are fictional; 4 AP zones per site keeps the dead-zone fault local.
SITES = {
    "Brampton DC":        {"group": "Warehouse",  "zones": 4},
    "Mississauga DC":     {"group": "Warehouse",  "zones": 4},
    "Toronto Store 101":  {"group": "Retail",     "zones": 4},
    "Ottawa Store 214":   {"group": "Retail",     "zones": 4},
    "Hamilton Hospital":  {"group": "Healthcare", "zones": 4},
    "London Hospital":    {"group": "Healthcare", "zones": 4},
}

# How each group uses its devices.
#   active_hours : local hours the device is in use (scanning, picking, charting)
#   drain_pct_hr : battery % used per active hour on a HEALTHY battery
#   closed_weekdays : 0=Mon ... 6=Sun days the site does not use devices
# ASSUMPTION: shift patterns are typical, not sourced. Drain rates were chosen so a
# healthy battery finishes a shift with charge left, but an old one gets close to 0.
GROUPS = {
    "Warehouse":  {"active_hours": list(range(7, 17)),            # 10-hour shift
                   "drain_pct_hr": 6.0, "closed_weekdays": [6]},  # closed Sundays
    "Retail":     {"active_hours": list(range(9, 21)),            # store hours
                   "drain_pct_hr": 4.0, "closed_weekdays": []},
    # Hospitals run 24/7 but ROTATE devices: each device works one 12-hour shift, then
    # charges while another unit covers. (v1 had one device working 22 h/day; profiling
    # showed 81% of healthy healthcare device-days hitting <=5% battery, so it was fixed.)
    "Healthcare": {"active_hours": list(range(7, 19)),
                   "drain_pct_hr": 3.0, "closed_weekdays": []},
}

# Public holidays where warehouses close. Canadian Thanksgiving = 2nd Monday of October.
# Oct 1 2026 is a Thursday, so the 2nd Monday is Oct 12.
HOLIDAYS = {"2026-10-12": ["Warehouse"]}

# --------------------------------------------------------------------------
# Battery physics
# --------------------------------------------------------------------------
# SOURCED: Apple states iPhone 14-and-earlier batteries are designed to retain 80% of
# original capacity at 500 complete charge cycles (apple.com/batteries/service-and-recycling).
# We use that as our ageing slope: 20 health points lost per 500 full cycles.
HEALTH_LOSS_PER_CYCLE = 20 / 500          # = 0.04 health points per full cycle

# SOURCED: Zebra's Battery Manager docs give a typical default "Percent Decommission
# Threshold" of 80 (battery should be retired below 80% of rated capacity).
# We use it later as the business rule for "needs replacement".
DECOMMISSION_HEALTH = 80.0

# Starting age of each device's battery, in cycles.
# ASSUMPTION: a mixed-age fleet; 20-600 cycles gives starting health ~76-99%,
# so a small share is already near/below the 80% threshold (realistic for real fleets).
START_CYCLES_RANGE = (20, 600)

CHARGE_PCT_HR = 30.0     # ASSUMPTION: ~3.5 h from empty to full on a dock
IDLE_DRAIN_PCT_HR = 0.5  # ASSUMPTION: standby drain when off the dock
P_FORGET_DOCK = 0.03     # ASSUMPTION: 3% of device-nights not docked (a BENIGN cause
                         # of low battery the next morning - a deliberate hard negative)

# Battery temperature (deg C). ASSUMPTION: plausible handheld ranges; charging runs warmer.
TEMP_IDLE, TEMP_ACTIVE, TEMP_CHARGING, TEMP_NOISE = 24.0, 28.0, 33.0, 1.5

# --------------------------------------------------------------------------
# Wi-Fi signal (RSSI, dBm)
# --------------------------------------------------------------------------
# SOURCED (MetaGeek / NetSpot signal tables): -67 dBm = minimum for very reliable
# delivery; -70 = reliable packet delivery; -80 = basic connectivity only, unreliable;
# -90 = unusable. Healthy zones are centred near -58 so normal noise rarely crosses -70.
SITE_RSSI_MEAN, SITE_RSSI_SD = -58.0, 2.0
ZONE_RSSI_SD = 3.0
DEVICE_RSSI_SD = 2.0
HOURLY_RSSI_SD = 3.0
RSSI_UNRELIABLE = -80.0           # below this, a check-in can fail
P_DROP_WHEN_UNRELIABLE = 0.4      # ASSUMPTION: 40% of hours below -80 dBm fail to report

# --------------------------------------------------------------------------
# Storage, crashes, data usage (ASSUMPTIONS - plausible, not sourced)
# --------------------------------------------------------------------------
START_STORAGE_RANGE = (30.0, 70.0)    # % of storage used at start
STORAGE_GROWTH_PCT_DAY = (0.15, 0.05) # mean, sd of normal growth per day
CRASH_RATE_ACTIVE = 0.02              # app crashes per active hour (Poisson mean)
DATA_MB_ACTIVE = (25.0, 8.0)          # mean, sd per active hour
DATA_MB_IDLE = 1.0

# --------------------------------------------------------------------------
# Injected faults = the GROUND TRUTH every later step is scored against
# --------------------------------------------------------------------------
@dataclass
class FaultPlan:
    # Device-level faults: each hits a random share of devices, starting on a random day.
    battery_degradation_share: float = 0.025   # ~50 devices
    battery_degradation_ageing_x: float = 15.0 # health falls 15x faster than normal
    battery_degradation_drain_x: float = 1.35  # and drains faster while active
    storage_runaway_share: float = 0.015       # ~30 devices; a runaway log file
    storage_runaway_pct_day: float = 4.0
    device_offline_share: float = 0.01         # ~20 devices lost, stolen or switched off
    onset_day_range: tuple = (3, 24)

    # Fleet-level incident 1: a bad app update rolled out to part of Retail.
    rogue_app_group: str = "Retail"
    rogue_app_rollout_share: float = 0.6
    rogue_app_start: str = "2026-10-12 10:00"
    rogue_app_end: str = "2026-10-19 10:00"    # hotfix 4.2.1 ships
    rogue_app_drain_x: float = 1.8
    rogue_app_temp_add: float = 4.0
    rogue_app_crash_rate: float = 0.15

    # Fleet-level incident 2: one Wi-Fi access point fails at one site.
    dead_zone_site: str = "Brampton DC"
    dead_zone_zone: int = 3
    dead_zone_start: str = "2026-10-08 08:00"
    dead_zone_end: str = "2026-10-15 17:00"
    dead_zone_rssi_drop: float = 20.0          # -58 -> ~-78 dBm, near the -80 'unreliable' line

    # A BENIGN known event (NOT a fault): planned maintenance, devices docked all day.
    maintenance_site: str = "Mississauga DC"
    maintenance_date: str = "2026-10-20"


# --------------------------------------------------------------------------
# Data-quality noise (NOT faults) - gives the profiling step something real to clean
# --------------------------------------------------------------------------
P_BATTERY_SENTINEL = 0.001   # agent reports battery_pct = -1 when the sensor read fails
P_DUPLICATE_ROW = 0.002      # agent retries and sends the same hourly report twice
