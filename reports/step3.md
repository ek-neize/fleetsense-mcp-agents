# Step 3 results (classifier trained on data, tested on data_seed7)

## Root cause on the 503 alerts IT would see (k = 50/day)

| model                                    |   alert_cause_accuracy |   macro_f1_all_days |
|:-----------------------------------------|-----------------------:|--------------------:|
| baseline: Step 2 reason code -> cause    |                  0.63  |             nan     |
| full (levels + z-scores + fleet context) |                  0.996 |               0.976 |
| no fleet context                         |                  0.994 |               0.955 |
| levels only                              |                  0.988 |               0.943 |

## Per true cause (alerts)

| truth               |   alerts |   baseline_correct |   classifier_correct |
|:--------------------|---------:|-------------------:|---------------------:|
| battery_degradation |       49 |              0.918 |                1     |
| device_offline      |       59 |              1     |                0.983 |
| none                |       30 |              0     |                1     |
| rogue_app           |      153 |              0.02  |                0.993 |
| storage_runaway     |       58 |              0.966 |                1     |
| wifi_dead_zone      |      154 |              1     |                1     |

## Confusion on alerts (full classifier)

| truth               |   battery_degradation |   device_offline |   none |   rogue_app |   storage_runaway |   wifi_dead_zone |
|:--------------------|----------------------:|-----------------:|-------:|------------:|------------------:|-----------------:|
| battery_degradation |                    44 |                0 |      0 |           4 |                 0 |                1 |
| device_offline      |                     0 |               58 |      1 |           0 |                 0 |                0 |
| none                |                     0 |                0 |     30 |           0 |                 0 |                0 |
| rogue_app           |                     1 |                0 |      0 |         152 |                 0 |                0 |
| storage_runaway     |                     0 |                0 |      0 |           0 |                58 |                0 |
| wifi_dead_zone      |                     0 |                0 |      0 |           0 |                 0 |              154 |

## Where the model's attention goes (mean |SHAP| share)

| group         |   shap_share |
|:--------------|-------------:|
| levels        |        0.561 |
| z-scores      |        0.143 |
| fleet context |        0.296 |


|                     |     0 |
|:--------------------|------:|
| storage_used        | 0.108 |
| storage_growth_1d   | 0.104 |
| version_age_days    | 0.103 |
| hours_since_report  | 0.087 |
| zone_low_rssi_share | 0.085 |
| zone_report_share   | 0.074 |
| temp_active         | 0.057 |
| min_battery         | 0.048 |

## Example alerts with reason codes

| device_id   | date                | truth               | pred_cause          |   confidence | reasons                                                                      |
|:------------|:--------------------|:--------------------|:--------------------|-------------:|:-----------------------------------------------------------------------------|
| DEV-00106   | 2026-10-08 00:00:00 | device_offline      | device_offline      |        1     | hours_since_report=37.00, zone_report_share=0.99, z_hours_since_report=36.00 |
| DEV-00038   | 2026-10-08 00:00:00 | wifi_dead_zone      | wifi_dead_zone      |        1     | zone_low_rssi_share=0.99, zone_report_share=0.91, rssi_median=-76.00         |
| DEV-00378   | 2026-10-10 00:00:00 | storage_runaway     | storage_runaway     |        1     | storage_growth_1d=4.10, z_storage_growth_1d=40.00, storage_used=73.10        |
| DEV-01038   | 2026-10-10 00:00:00 | battery_degradation | battery_degradation |        1     | health_drop_1d=0.60, temp_active=31.47, z_drain_per_active_hr=20.91          |
| DEV-01081   | 2026-10-10 00:00:00 | none                | none                |        1     | storage_used=46.30, temp_active=28.32, rssi_median=-63.00                    |
| DEV-00019   | 2026-10-12 00:00:00 | rogue_app           | rogue_app           |        0.904 | version_age_days=0.00, min_battery=9.70, temp_active=31.37                   |

## Battery forecast backtest (cutoff 2026-10-16, horizon 14 days)

| fleet   | method                       |   batteries_at_or_above_80 |   actually_crossed |   predicted_to_cross |   precision |   recall |   mae_days_when_caught |   already_below_80_at_cutoff |
|:--------|:-----------------------------|---------------------------:|-------------------:|---------------------:|------------:|---------:|-----------------------:|-----------------------------:|
| dev     | per-device trend (Theil-Sen) |                       1636 |                 33 |                   28 |       0.821 |    0.697 |                  2.321 |                          353 |
| dev     | baseline: fleet median rate  |                       1636 |                 33 |                   22 |       0.864 |    0.576 |                  1.921 |                          353 |
| test    | per-device trend (Theil-Sen) |                       1612 |                 39 |                   32 |       0.969 |    0.795 |                  2.532 |                          374 |
| test    | baseline: fleet median rate  |                       1612 |                 39 |                   24 |       0.958 |    0.59  |                  2.022 |                          374 |

## Trend forecast misses on test fleet: 8

| device_id   |   health_now |   slope_per_day |   days_to_threshold |   margin_to_80 | fault_started_after_cutoff   |
|:------------|-------------:|----------------:|--------------------:|---------------:|:-----------------------------|
| DEV-00170   |         80.3 |          -0.02  |              15     |            0.3 | False                        |
| DEV-00287   |         84.5 |          -0.025 |             180     |            4.5 | True                         |
| DEV-00631   |         86   |          -0.029 |             210     |            6   | True                         |
| DEV-00667   |         83   |          -0.014 |             210     |            3   | True                         |
| DEV-01038   |         83.2 |          -0.2   |              16     |            3.2 | False                        |
| DEV-01133   |         86.4 |          -0.088 |              73.143 |            6.4 | False                        |
| DEV-01755   |         81.9 |          -0.025 |              76     |            1.9 | False                        |
| DEV-01926   |         83.1 |          -0.022 |             139.5   |            3.1 | True                         |
