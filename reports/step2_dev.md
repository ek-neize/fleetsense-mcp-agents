# Step 2 results [dev] (k = 50 alerts/day, scored Oct 8-30, data = data)

Cleaning: {"raw_rows": 1428376, "duplicates_dropped": 2804, "battery_sentinels_to_nan": 1450, "clean_rows": 1425572}

## Summary

| detector         |   alerts |   precision |   macro_recall |   pr_auc |   false_alarms_known_events |
|:-----------------|---------:|------------:|---------------:|---------:|----------------------------:|
| rules            |      254 |       0.996 |          0.572 |    0.351 |                           0 |
| robust_z         |      448 |       0.904 |          0.862 |    0.577 |                           0 |
| isolation_forest |     1150 |       0.435 |          0.62  |    0.741 |                           0 |
| hybrid           |      517 |       0.921 |          0.869 |    0.708 |                           0 |

## Recall and delay per fault type

| detector         | fault               |   devices |   caught |   recall |   median_delay_days |
|:-----------------|:--------------------|----------:|---------:|---------:|--------------------:|
| rules            | battery_degradation |        50 |        1 |    0.02  |                 7   |
| rules            | storage_runaway     |        30 |       25 |    0.833 |                 8   |
| rules            | device_offline      |        20 |       20 |    1     |                 1   |
| rules            | rogue_app           |       323 |        5 |    0.015 |                 3   |
| rules            | wifi_dead_zone      |       111 |      110 |    0.991 |                 1   |
| robust_z         | battery_degradation |        50 |       43 |    0.86  |                 1   |
| robust_z         | storage_runaway     |        30 |       27 |    0.9   |                 0   |
| robust_z         | device_offline      |        20 |       19 |    0.95  |                 0   |
| robust_z         | rogue_app           |       323 |      194 |    0.601 |                 2   |
| robust_z         | wifi_dead_zone      |       111 |      111 |    1     |                 1   |
| isolation_forest | battery_degradation |        50 |       50 |    1     |                 1   |
| isolation_forest | storage_runaway     |        30 |       30 |    1     |                 5.5 |
| isolation_forest | device_offline      |        20 |        0 |    0     |               nan   |
| isolation_forest | rogue_app           |       323 |      321 |    0.994 |                 3   |
| isolation_forest | wifi_dead_zone      |       111 |       12 |    0.108 |                 1.5 |
| hybrid           | battery_degradation |        50 |       43 |    0.86  |                 1   |
| hybrid           | storage_runaway     |        30 |       30 |    1     |                 0   |
| hybrid           | device_offline      |        20 |       20 |    1     |                 0   |
| hybrid           | rogue_app           |       323 |      157 |    0.486 |                 1   |
| hybrid           | wifi_dead_zone      |       111 |      111 |    1     |                 1   |

## Fleet incidents

| detector         | incident                      | detected   |   delay_days |   devices_alerted_day1 |
|:-----------------|:------------------------------|:-----------|-------------:|-----------------------:|
| rules            | INC-ROGUE-APP-4.2.0           | True       |            3 |                      3 |
| rules            | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     48 |
| robust_z         | INC-ROGUE-APP-4.2.0           | True       |            0 |                     50 |
| robust_z         | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     43 |
| isolation_forest | INC-ROGUE-APP-4.2.0           | True       |            0 |                     50 |
| isolation_forest | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            1 |                      6 |
| hybrid           | INC-ROGUE-APP-4.2.0           | True       |            0 |                     50 |
| hybrid           | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     48 |

## Hybrid alert reasons

| reason              |   count |
|:--------------------|--------:|
| drain_per_active_hr |     204 |
| wifi_below_-75dBm   |     151 |
| silent_24h          |      49 |
| storage_95pct       |      38 |
| storage_growth_1d   |      23 |
| min_battery         |      19 |
| n_reports           |      15 |
| crashes             |       6 |
| hours_since_report  |       5 |
| health_drop_1d      |       4 |
| rssi_median         |       2 |
| temp_active         |       1 |

## Recall vs alerts per day

| detector         |   k |   macro_recall |   precision |   alerts |
|:-----------------|----:|---------------:|------------:|---------:|
| rules            |  10 |          0.47  |       0.994 |      163 |
| rules            |  25 |          0.572 |       0.996 |      232 |
| rules            |  50 |          0.572 |       0.996 |      254 |
| rules            | 100 |          0.572 |       0.997 |      287 |
| rules            | 200 |          0.572 |       0.997 |      287 |
| robust_z         |  10 |          0.58  |       0.821 |      179 |
| robust_z         |  25 |          0.73  |       0.881 |      311 |
| robust_z         |  50 |          0.862 |       0.904 |      448 |
| robust_z         | 100 |          0.928 |       0.914 |      580 |
| robust_z         | 200 |          0.943 |       0.905 |      590 |
| isolation_forest |  10 |          0.344 |       0.796 |      230 |
| isolation_forest |  25 |          0.506 |       0.577 |      575 |
| isolation_forest |  50 |          0.62  |       0.435 |     1150 |
| isolation_forest | 100 |          0.72  |       0.247 |     2300 |
| isolation_forest | 200 |          0.986 |       0.155 |     4600 |
| hybrid           |  10 |          0.599 |       0.914 |      222 |
| hybrid           |  25 |          0.784 |       0.908 |      382 |
| hybrid           |  50 |          0.869 |       0.921 |      517 |
| hybrid           | 100 |          0.957 |       0.934 |      707 |
| hybrid           | 200 |          0.974 |       0.927 |      754 |
