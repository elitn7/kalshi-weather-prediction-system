"""Configuration — all settings loaded from environment / .env file."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Kalshi API
# ---------------------------------------------------------------------------

KALSHI_API_KEY_ID: str = os.environ.get("KALSHI_API_KEY_ID", "")
KALSHI_PRIVATE_KEY_PATH: Path = Path(
    os.environ.get("KALSHI_PRIVATE_KEY_PATH", "./kalshi_private_key.pem")
).resolve()
KALSHI_BASE_URL: str = "https://api.elections.kalshi.com/trade-api/v2"
KALSHI_REQUEST_TIMEOUT: float = 10.0

# ---------------------------------------------------------------------------
# Ensemble data sources
# ---------------------------------------------------------------------------

# Open-Meteo: free, no auth, 31 GFS members always available
OPEN_METEO_BASE_URL: str = "https://ensemble-api.open-meteo.com/v1/ensemble"
OPEN_METEO_CACHE_SECONDS: int = 86400  # 24 hours (increased from 1 hour to reduce API calls during rate-limits)

# ECMWF IFS 0.25°: 51-member ensemble via Open-Meteo (free, no auth)
# Combined with GFS = 82-member hybrid ensemble from two independent modeling systems.
# Set USE_AIGEFS=true to enable (variable name kept for .env compatibility).
USE_AIGEFS: bool = os.environ.get("USE_AIGEFS", "false").lower() == "true"

# NOAA METAR (real-time observations, <90 min to close)
METAR_BASE_URL: str = "https://aviationweather.gov/api/data/metar"
METAR_CACHE_SECONDS: int = 600  # 10 minutes

# NWS point forecast (US only, free, no auth)
USE_NWS: bool = os.environ.get("USE_NWS", "true").lower() == "true"
NWS_BASE_URL: str = "https://api.weather.gov"
NWS_CACHE_SECONDS: int = 3600

# Met.no point forecast (global, free, no auth)
USE_METNO: bool = os.environ.get("USE_METNO", "true").lower() == "true"
METNO_BASE_URL: str = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
METNO_CACHE_SECONDS: int = 3600

# Multi-source consensus: minimum fraction of available sources that must agree on direction.
# e.g. 0.5 = at least half of (ensemble, NWS, Met.no) must agree before we trade.
MIN_SOURCE_CONSENSUS: float = float(os.environ.get("MIN_SOURCE_CONSENSUS", "0.5"))

# Std-dev (°F) used to convert a point forecast value into a probability via NormalDist.
# Represents typical daily-high/low forecast error for US stations (~4°F is reasonable).
POINT_FORECAST_SIGMA: float = float(os.environ.get("POINT_FORECAST_SIGMA", "4.0"))

# ---------------------------------------------------------------------------
# Trading parameters
# ---------------------------------------------------------------------------

DRY_RUN: bool = os.environ.get("DRY_RUN", "true").lower() == "true"
ONLY_YES_SIDE: bool = os.environ.get("ONLY_YES_SIDE", "false").lower() == "true"
PAPER_BANKROLL_CENTS: int = int(os.environ.get("PAPER_BANKROLL_CENTS", "50000"))  # $500 simulated budget in DRY_RUN
KELLY_FRACTION: float = float(os.environ.get("KELLY_FRACTION", "1.0"))
MAX_KELLY_CAP: float = 0.25         # allow up to 25% of bankroll per trade to function with low balance
MAX_POSITION_VALUE_CENTS: int = int(os.environ.get("MAX_POSITION_VALUE_CENTS", "300"))  # $3 max per trade (allows sizing on small bankroll)

# Kalshi taker fee: charged on winnings when a contract resolves in your favour
# Fee = KALSHI_FEE_RATE × (payout − cost) per contract
KALSHI_FEE_RATE: float = float(os.environ.get("KALSHI_FEE_RATE", "0.07"))

# Composite edge thresholds
MIN_COMPOSITE_SCORE: float = float(os.environ.get("MIN_COMPOSITE_SCORE", "0.08"))
MIN_MODEL_EDGE_DAILY: float = float(os.environ.get("MIN_MODEL_EDGE_DAILY", "0.15"))  # raw prob gap for daily markets
MIN_MODEL_EDGE_HOURLY: float = float(os.environ.get("MIN_MODEL_EDGE_HOURLY", "0.20"))  # raw prob gap for hourly (near-settlement)
MAX_MODEL_MARKET_DISAGREEMENT: float = float(os.environ.get("MAX_MODEL_MARKET_DISAGREEMENT", "0.50"))  # max abs(model_prob - market_mid)
MIN_MODEL_PROBABILITY: float = float(os.environ.get("MIN_MODEL_PROBABILITY", "0.10"))  # min 10% - skip extreme bets (model < 10% or > 90%)
MIN_VOLUME: int = int(os.environ.get("MIN_VOLUME", "50"))                # contracts
MAX_SPREAD_CENTS: int = int(os.environ.get("MAX_SPREAD_CENTS", "15"))    # yes_ask - yes_bid
MAX_SPREAD_RATIO: float = float(os.environ.get("MAX_SPREAD_RATIO", "0.40"))  # spread as fraction of entry price
MIN_TRADE_PRICE_CENTS: int = int(os.environ.get("MIN_TRADE_PRICE_CENTS", "50"))  # blocks cheap-entry overconfident trades
MIN_ENSEMBLE_AGREE: float = float(os.environ.get("MIN_ENSEMBLE_AGREE", "0.70"))  # fraction of ensemble members on winning side

# Risk management
MAX_DAILY_LOSS_CENTS: int = int(os.environ.get("MAX_DAILY_LOSS_CENTS", "200"))   # $2 kill switch (20% of $10)
MAX_POSITIONS_PER_CITY: int = int(os.environ.get("MAX_POSITIONS_PER_CITY", "1"))  # max 1 open position per city
MAX_TOTAL_DEPLOYED_CENTS: int = int(os.environ.get("MAX_TOTAL_DEPLOYED_CENTS", "200"))  # $2 max total open exposure

# Stop losses: cancel unfilled orders to prevent unlimited losses
ORDER_TIMEOUT_MINUTES: int = int(os.environ.get("ORDER_TIMEOUT_MINUTES", "30"))  # cancel resting orders after 30 min
MAX_ORDER_LOSS_CENTS: int = int(os.environ.get("MAX_ORDER_LOSS_CENTS", "50"))  # max $0.50 loss per unfilled order

# Near-close METAR window for hourly temperature markets
METAR_WINDOW_MINUTES: int = 90

# ---------------------------------------------------------------------------
# Bot loop
# ---------------------------------------------------------------------------

SCAN_INTERVAL_SECONDS: int = int(os.environ.get("SCAN_INTERVAL_SECONDS", "300"))
ORDER_STALE_MINUTES: int = 30

# ---------------------------------------------------------------------------
# Logging / DB
# ---------------------------------------------------------------------------

LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO").upper()
LOG_FILE: str = os.environ.get("LOG_FILE", "weather.log")
DB_PATH: str = os.environ.get("DB_PATH", "weather.db")

# ---------------------------------------------------------------------------
# Stations: ICAO code → (lat, lon, city name)
# ---------------------------------------------------------------------------

STATION_COORDS: dict[str, tuple[float, float, str]] = {
    "KORD": (41.9742, -87.9073, "Chicago"),
    "KJFK": (40.6413, -73.7781, "New York"),
    "KLAX": (33.9425, -118.4081, "Los Angeles"),
    "KDFW": (32.8998, -97.0403, "Dallas"),
    "KDEN": (39.8561, -104.6737, "Denver"),
    "KATL": (33.6407, -84.4277, "Atlanta"),
    "KSFO": (37.6213, -122.3790, "San Francisco"),
    "KBOS": (42.3656, -71.0096, "Boston"),
    "KIAH": (29.9902, -95.3368, "Houston"),
    "KPHX": (33.4373, -112.0078, "Phoenix"),
    "KMIA": (25.7959, -80.2870, "Miami"),
    "KSEA": (47.4502, -122.3088, "Seattle"),
    "KPHL": (39.8719, -75.2411, "Philadelphia"),
    "KDTW": (42.2162, -83.3554, "Detroit"),
    "KMSP": (44.8848, -93.2223, "Minneapolis"),
    "KLAS": (36.0840, -115.1537, "Las Vegas"),
    "KBWI": (39.1754, -76.6682, "Baltimore"),
    "KSLC": (40.7899, -111.9791, "Salt Lake City"),
    "KCLT": (35.2140, -80.9431, "Charlotte"),
    "KEWR": (40.6895, -74.1745, "Newark"),
}

METAR_STATIONS: list[str] = os.environ.get(
    "METAR_STATIONS",
    ",".join(STATION_COORDS.keys()),
).split(",")

# Strategy version for historical attribution
STRATEGY_VERSION: str = "v2026-06-15-frozen"

# ---------------------------------------------------------------------------
# Weather series on Kalshi → maps to station
# ---------------------------------------------------------------------------

# Hourly temperature series — use METAR + ensemble for near-close probability.
# Same ticker format as KXTEMPNYCH: SERIES-DDMMMYYH-THH.HH
# Add entries here as Kalshi lists new cities (run discover_series.py to find them).
HOURLY_WEATHER_SERIES: dict[str, str] = {
    "KXTEMPNYCH": "KJFK",   # NYC hourly (confirmed active)
    # "KXTEMPCHIH": "KORD",  # Chicago hourly — add if discovered
    # "KXTEMPLAXH": "KLAX",  # LA hourly — add if discovered
}

# Series where B markets mean "breaks above" (YES if value > threshold)
# Most series default to "stays below" for B markets (YES if value < threshold)
SERIES_B_ABOVE: set[str] = set(os.environ.get("SERIES_B_ABOVE", "").split(",")) if os.environ.get("SERIES_B_ABOVE") else set()

WEATHER_SERIES: dict[str, str] = {
    # NYC hourly temperature — keep here so kalshi_client fetches it via WEATHER_SERIES
    "KXTEMPNYCH":    "KJFK",

    # Chicago (KORD)
    # "KXHIGHCHI":     "KORD",   # DISABLED: temperature_high has 0% win rate
    "KXLOWCHI":      "KORD",   # Lowest temperature in Chicago
    "KXLOWTCHI":     "KORD",   # Lowest Temperature Chicago

    # NYC / JFK (KJFK) — daily
    # "KXHIGHNY":      "KJFK",   # DISABLED: temperature_high has 0% win rate
    # "KXHIGHNY0":     "KJFK",   # DISABLED: temperature_high has 0% win rate
    "KXLOWNY":       "KJFK",   # Lowest Temperature in NYC
    "KXLOWNYC":      "KJFK",   # Lowest temperature in New York
    "KXLOWTNYC":     "KJFK",   # Lowest temperature in NYC

    # Los Angeles (KLAX)
    # "KXHIGHLAX":     "KLAX",   # DISABLED: temperature_high has 0% win rate
    "KXLOWLAX":      "KLAX",   # Lowest temperature in Los Angeles
    "KXLOWTLAX":     "KLAX",   # Lowest Temperature in LA

    # Dallas (KDFW)
    # "KXHIGHTDAL":    "KDFW",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTDAL":     "KDFW",   # Lowest temperature Dallas

    # Denver (KDEN)
    # "KXHIGHDEN":     "KDEN",   # DISABLED: temperature_high has 0% win rate
    # "KXHIGHTEMPDEN": "KDEN",   # DISABLED: temperature_high has 0% win rate
    "KXLOWDEN":      "KDEN",   # Lowest temperature in Denver
    "KXLOWTDEN":     "KDEN",   # Lowest temperature in Denver

    # Atlanta (KATL)
    # "KXHIGHTATL":    "KATL",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTATL":     "KATL",   # Low Temperature Atlanta

    # San Francisco (KSFO)
    # "KXHIGHTSFO":    "KSFO",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTSFO":     "KSFO",   # Lowest Temperature San Francisco

    # Boston (KBOS)
    # "KXHIGHTBOS":    "KBOS",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTBOS":     "KBOS",   # Low Temperature Boston

    # Houston (KIAH)
    # "KXHIGHHOU":     "KIAH",   # DISABLED: temperature_high has 0% win rate
    # "KXHIGHOU":      "KIAH",   # DISABLED: temperature_high has 0% win rate
    # "KXHIGHTHOU":    "KIAH",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTHOU":     "KIAH",   # Low Temperature Houston

    # Phoenix (KPHX)
    # "KXHIGHTPHX":    "KPHX",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTPHX":     "KPHX",   # Low Temperature Phoenix

    # Miami (KMIA)
    # "KXHIGHMIA":     "KMIA",   # DISABLED: temperature_high has 0% win rate
    "KXLOWMIA":      "KMIA",   # Lowest temperature in Miami
    "KXLOWTMIA":     "KMIA",   # Lowest temperature in Miami

    # Seattle (KSEA)
    # "KXHIGHTSEA":    "KSEA",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTSEA":     "KSEA",   # Low Temperature Seattle

    # Philadelphia (KPHL)
    # "KXHIGHPHIL":    "KPHL",   # DISABLED: temperature_high has 0% win rate
    "KXLOWPHIL":     "KPHL",   # Lowest temperature in Philadelphia
    "KXLOWTPHIL":    "KPHL",   # Lowest temperature in Philadelphia

    # Minneapolis (KMSP)
    # "KXHIGHTMIN":    "KMSP",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTMIN":     "KMSP",   # Low temperature Minnesota

    # Las Vegas (KLAS)
    # "KXHIGHTLV":     "KLAS",   # DISABLED: temperature_high has 0% win rate
    "KXLOWTLV":      "KLAS",   # Las Vegas Daily Low Temperature
}


def validate() -> None:
    errors: list[str] = []
    if not DRY_RUN:
        if not KALSHI_API_KEY_ID:
            errors.append("KALSHI_API_KEY_ID required when DRY_RUN=false")
        if not KALSHI_PRIVATE_KEY_PATH.exists():
            errors.append(f"Private key not found: {KALSHI_PRIVATE_KEY_PATH}")
    if not (0 < KELLY_FRACTION <= 1.0):
        errors.append(f"KELLY_FRACTION must be 0-1, got {KELLY_FRACTION}")
    if errors:
        raise ValueError("Config errors:\n" + "\n".join(f"  - {e}" for e in errors))
