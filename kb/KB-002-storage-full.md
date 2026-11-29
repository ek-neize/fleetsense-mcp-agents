# KB-002: Storage filling up quickly

**Cause code:** storage_runaway

## Symptoms
- Storage used climbing several percent per day (normal growth is well under 0.5% per day).
- App crashes rise sharply once storage passes about 90%.

## Check first
1. Identify the app or folder growing fastest; runaway log files are the usual cause.
2. Check whether the device is on a debug or verbose logging profile.

## Action
- Clear the runaway logs or cache remotely, then reset the logging profile to standard.
- If storage is above 95%, act today: the device will soon fail to install updates or save scans.
