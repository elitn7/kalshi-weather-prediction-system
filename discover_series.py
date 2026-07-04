"""
Probe Kalshi for hourly temperature series across all cities.
Run once: python discover_series.py
"""
from __future__ import annotations

from pykalshi import KalshiClient, MarketStatus
from dotenv import load_dotenv
import config

load_dotenv()

client = KalshiClient(
    api_key_id=config.KALSHI_API_KEY_ID,
    private_key_path=str(config.KALSHI_PRIVATE_KEY_PATH),
)

# City abbreviations Kalshi tends to use in series tickers
CITY_CODES = {
    "NYC":  "KJFK",
    "CHI":  "KORD",
    "LAX":  "KLAX",
    "DAL":  "KDFW",
    "DEN":  "KDEN",
    "ATL":  "KATL",
    "SFO":  "KSFO",
    "BOS":  "KBOS",
    "HOU":  "KIAH",
    "PHX":  "KPHX",
    "MIA":  "KMIA",
    "SEA":  "KSEA",
    "PHL":  "KPHL",
    "DTW":  "KDTW",
    "MSP":  "KMSP",
    "LAS":  "KLAS",
    "LV":   "KLAS",
    "MIN":  "KMSP",
}

# Common hourly series name patterns Kalshi uses
PATTERNS = ["KXTEMPH{c}", "KXTEMP{c}H", "KXTEMP{c}", "KXHOURLY{c}", "KX{c}TEMPH"]

found: dict[str, str] = {}   # series → station

print("Probing Kalshi for hourly temperature series...\n")
for code, station in CITY_CODES.items():
    for pat in PATTERNS:
        series = pat.format(c=code)
        try:
            markets = client.get_markets(
                status=MarketStatus.OPEN,
                series_ticker=series,
                fetch_all=False,
            )
            if markets:
                print(f"  FOUND  {series:30s} → {station}  ({len(markets)} open markets)")
                found[series] = station
        except Exception:
            pass

print(f"\n{'='*60}")
if found:
    print("Add these to config.py HOURLY_WEATHER_SERIES:\n")
    for series, station in found.items():
        print(f'    "{series}": "{station}",')
else:
    print("No additional hourly series found. Kalshi may only offer NYC hourly for now.")

client.close()
