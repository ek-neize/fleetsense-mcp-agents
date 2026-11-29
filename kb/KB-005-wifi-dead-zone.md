# KB-005: Weak Wi-Fi across one area (dead zone)

**Cause code:** wifi_dead_zone

## Symptoms
- Most devices in one access-point zone show signal around -75 to -80 dBm or worse (healthy is about -55 to -65 dBm).
- Missed or delayed reports from that zone only.

## Signal guide
- -67 dBm or better: reliable for scanning and voice.
- -70 dBm: reliable for basic data.
- -80 dBm: basic connectivity only; uploads fail intermittently.

## Action
- Check the access point serving that zone: power, uplink, recent configuration changes.
- Open ONE network incident for the zone; individual devices do not need tickets.
