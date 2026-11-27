# Data profile

## 1. Shape and data quality
- rows: 1,428,376 (a perfect fleet would send 1,440,000 hourly reports)
- missing reports: 1.0% of device-hours
- duplicate (device, hour) rows: 2,804
- battery_pct = -1 sentinel values: 1,452
- null cells: 0

## 2. Healthy devices look normal
- starting battery health: median 88.0%, 15.7% already below the 80% retire threshold
- Wi-Fi RSSI (healthy): median -57 dBm, 0.23% of hours below -70
- healthy device-days that hit <=5% battery: 0.06%
- battery temp (healthy): 22.1-32.9 C (5th-95th pct)

## 3. Fault signatures (faulty vs healthy, during the fault window)
| fault               | signal                         |   faulty |   healthy |
|:--------------------|:-------------------------------|---------:|----------:|
| battery_degradation | health lost over 30 days (pts) |     6    |      0.6  |
| device_offline      | reports after onset            |     0    |      0    |
| rogue_app           | crashes per device-day         |     1.72 |      0.25 |
| rogue_app           | temp while active (C)          |    32.04 |     27.97 |
| storage_runaway     | storage used at end (%)        |    99.5  |     54.7  |
| wifi_dead_zone      | median RSSI (dBm)              |   -79    |    -57    |
| wifi_dead_zone      | share of hours reported        |     0.8  |      1    |

## 4. Benign look-alikes (should NOT be flagged later)
- Thanksgiving (Oct 12), warehouse data_mb per hour: 1.0 vs 9.2 on average  (devices idle, not broken)
- Mississauga maintenance (Oct 20) data_mb per hour: 1.0
