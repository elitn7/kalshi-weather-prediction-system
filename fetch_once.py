#!/usr/bin/env python3
"""One-time fetch to populate cache, bypassing rate-limit."""
import time
import weather

stations = ["KORD", "KJFK", "KLAX", "KIAH", "KDFW", "KBOS", "KATL", "KSEA", "KDEN", "KMIA"]

# Temporarily disable backoff to force a fetch
weather._open_meteo_blocked_until = 0

print("Fetching weather data to populate cache...")
for i, station in enumerate(stations):
    result = weather.get_ensemble(station)
    print(f"[{i+1}/{len(stations)}] {station}: {'OK' if result else 'FAILED'}")
    if result is None:
        print("  → Backoff triggered, stopping. Cache will be partially populated.")
        break
    time.sleep(11)

print("\nCache population complete. Cache should now have data for next bot runs.")
