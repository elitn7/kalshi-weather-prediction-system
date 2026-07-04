#!/usr/bin/env python3
"""Pre-warm Open-Meteo cache to avoid rate-limit on fresh startup."""
import time
from weather import get_ensemble
import config

stations = [
    "KORD", "KJFK", "KLAX", "KIAH", "KDFW",
    "KBOS", "KATL", "KSEA", "KDEN", "KMIA",
    "KPHX", "KMSP", "KPHL", "KLAS"
]

print("Warming up cache for all stations...")
for i, station in enumerate(stations):
    result = get_ensemble(station)
    if result:
        print(f"[{i+1}/{len(stations)}] OK {station}: cached ensemble with {result.ensemble_members} members")
    else:
        print(f"[{i+1}/{len(stations)}] FAIL {station}: (rate-limited or error)")
    if i < len(stations) - 1:
        time.sleep(12)  # Slightly more than OPEN_METEO_MIN_INTERVAL to be safe

print("\nDone! Cache may still have rate-limiting flags, but will recover in 5 minutes.")
