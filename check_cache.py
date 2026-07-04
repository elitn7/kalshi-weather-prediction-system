import sys
sys.path.insert(0, 'D:/weather')

import config
from weather import get_ensemble

# Check a few stations
stations = ['KORD', 'KJFK', 'KLAX', 'KDFW']

for station in stations:
    ens = get_ensemble(station)
    if not ens:
        print(f"{station}: NO DATA")
        continue

    dates = sorted(ens.temperature_high.keys())
    print(f"\n{station}: {len(dates)} days of data")
    print(f"  First: {dates[0]}")
    print(f"  Last:  {dates[-1]}")

    # Check for June 14 data
    jun14 = [d for d in dates if '2026-06-14' in d]
    if jun14:
        print(f"  June 14: ✓ {len(jun14[0])} members for {jun14[0]}")
    else:
        print(f"  June 14: ✗ NOT FOUND")
