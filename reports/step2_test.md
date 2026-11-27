# Step 2 results [test] (k = 50 alerts/day, scored Oct 8-30, data = data_seed7)

Cleaning: {"raw_rows": 1429588, "duplicates_dropped": 2865, "battery_sentinels_to_nan": 1498, "clean_rows": 1426723}

## Summary

| detector         |   alerts |   precision |   macro_recall |   pr_auc |   false_alarms_known_events |
|:-----------------|---------:|------------:|---------------:|---------:|----------------------------:|
| rules            |      242 |       1     |          0.528 |    0.326 |                           0 |
| robust_z         |      447 |       0.928 |          0.882 |    0.577 |                           0 |
| isolation_forest |     1150 |       0.451 |          0.626 |    0.747 |                           0 |
| hybrid           |      503 |       0.94  |          0.859 |    0.695 |                           0 |

## Recall and delay per fault type

| detector         | fault               |   devices |   caught |   recall |   median_delay_days |
|:-----------------|:--------------------|----------:|---------:|---------:|--------------------:|
| rules            | battery_degradation |        50 |        1 |    0.02  |                 4   |
| rules            | storage_runaway     |        30 |       20 |    0.667 |                 8   |
| rules            | device_offline      |        20 |       20 |    1     |                 1   |
| rules            | rogue_app           |       333 |        5 |    0.015 |                 4   |
| rules            | wifi_dead_zone      |       115 |      108 |    0.939 |                 1   |
| robust_z         | battery_degradation |        50 |       42 |    0.84  |                 1   |
| robust_z         | storage_runaway     |        30 |       29 |    0.967 |                 0   |
| robust_z         | device_offline      |        20 |       20 |    1     |                 0.5 |
| robust_z         | rogue_app           |       333 |      201 |    0.604 |                 2   |
| robust_z         | wifi_dead_zone      |       115 |      115 |    1     |                 1   |
| isolation_forest | battery_degradation |        50 |       50 |    1     |                 1   |
| isolation_forest | storage_runaway     |        30 |       28 |    0.933 |                 6.5 |
| isolation_forest | device_offline      |        20 |        1 |    0.05  |                 0   |
| isolation_forest | rogue_app           |       333 |      329 |    0.988 |                 3   |
| isolation_forest | wifi_dead_zone      |       115 |       18 |    0.157 |                 1   |
| hybrid           | battery_degradation |        50 |       41 |    0.82  |                 1   |
| hybrid           | storage_runaway     |        30 |       30 |    1     |                 0   |
| hybrid           | device_offline      |        20 |       20 |    1     |                 0.5 |
| hybrid           | rogue_app           |       333 |      159 |    0.477 |                 1   |
| hybrid           | wifi_dead_zone      |       115 |      115 |    1     |                 1   |

## Fleet incidents

| detector         | incident                      | detected   |   delay_days |   devices_alerted_day1 |
|:-----------------|:------------------------------|:-----------|-------------:|-----------------------:|
| rules            | INC-ROGUE-APP-4.2.0           | False      |          nan |                      0 |
| rules            | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     48 |
| robust_z         | INC-ROGUE-APP-4.2.0           | True       |            0 |                     50 |
| robust_z         | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     44 |
| isolation_forest | INC-ROGUE-APP-4.2.0           | True       |            0 |                     50 |
| isolation_forest | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                      5 |
| hybrid           | INC-ROGUE-APP-4.2.0           | True       |            0 |                     49 |
| hybrid           | INC-WIFI-DEADZONE-BRAMPTON-Z3 | True       |            0 |                     48 |

## Hybrid alert reasons

| reason              |   count |
|:--------------------|--------:|
| drain_per_active_hr |     205 |
| wifi_below_-75dBm   |     144 |
| silent_24h          |      51 |
| storage_95pct       |      30 |
| storage_growth_1d   |      27 |
| n_reports           |      13 |
| min_battery         |      12 |
| rssi_median         |      11 |
| crashes             |       4 |
| health_drop_1d      |       3 |
| hours_since_report  |       3 |

## Recall vs alerts per day

| detector         |   k |   macro_recall |   precision |   alerts |
|:-----------------|----:|---------------:|------------:|---------:|
| rules            |  10 |          0.439 |       1     |      157 |
| rules            |  25 |          0.526 |       1     |      222 |
| rules            |  50 |          0.528 |       1     |      242 |
| rules            | 100 |          0.528 |       1     |      251 |
| rules            | 200 |          0.528 |       1     |      251 |
| robust_z         |  10 |          0.601 |       0.852 |      176 |
| robust_z         |  25 |          0.749 |       0.903 |      308 |
| robust_z         |  50 |          0.882 |       0.928 |      447 |
| robust_z         | 100 |          0.975 |       0.939 |      586 |
| robust_z         | 200 |          0.972 |       0.931 |      594 |
| isolation_forest |  10 |          0.301 |       0.804 |      230 |
| isolation_forest |  25 |          0.484 |       0.574 |      575 |
| isolation_forest |  50 |          0.626 |       0.451 |     1150 |
| isolation_forest | 100 |          0.725 |       0.264 |     2300 |
| isolation_forest | 200 |          0.869 |       0.167 |     4600 |
| hybrid           |  10 |          0.603 |       0.923 |      220 |
| hybrid           |  25 |          0.763 |       0.928 |      374 |
| hybrid           |  50 |          0.859 |       0.94  |      503 |
| hybrid           | 100 |          0.97  |       0.95  |      702 |
| hybrid           | 200 |          0.975 |       0.945 |      731 |
