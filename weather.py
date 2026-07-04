"""
Ensemble + point-forecast weather data fetching.

Ensemble sources (probabilistic):
  Primary:   Open-Meteo → 31 GFS members (gfs_seamless, free, no auth)
  Secondary: Open-Meteo → 51 ECMWF IFS 0.25° members (ecmwf_ifs025, free, no auth)
             Combined = 82-member hybrid.  Set USE_AIGEFS=true to enable.

Point-forecast sources (deterministic, independent model signals):
  NWS:    api.weather.gov — US-only, free, no auth.  Set USE_NWS=false to disable.
  Met.no: api.met.no      — global,   free, no auth.  Set USE_METNO=false to disable.

METAR: real-time observations used for near-close hourly markets.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import requests
from loguru import logger

import config

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_ensemble_cache: dict[str, tuple[float, "EnsembleResult"]] = {}
_metar_cache: dict[str, tuple[float, Optional["MetarObs"]]] = {}
_nws_cache: dict[str, tuple[float, Optional["PointForecast"]]] = {}
_metno_cache: dict[str, tuple[float, Optional["PointForecast"]]] = {}
# NWS gridpoint URLs don't change — cache permanently (no TTL)
_nws_points_cache: dict[str, tuple[str, str]] = {}  # station → (forecast_url, hourly_url)

# Tracks last Open-Meteo request time for self-imposed rate limiting
_open_meteo_last_request: float = 0.0
_open_meteo_blocked_until: float = 0.0  # set on 429; all requests skipped until this time
_OPEN_METEO_MIN_INTERVAL = 10.0  # seconds between requests (increased from 5 to reduce rate-limit hits)
_OPEN_METEO_BACKOFF = 60.0  # seconds to back off after a 429 (reduced from 300 to allow recovery within cycle)


@dataclass
class EnsembleResult:
    station: str
    lat: float
    lon: float
    members: int          # total member count (31 or 62)
    gfs_count: int        # GFS members used
    ai_count: int         # AIGEFS members used
    # date → variable → list of member values
    temperature_high: dict[str, list[float]] = field(default_factory=dict)
    temperature_low: dict[str, list[float]] = field(default_factory=dict)
    wind_gust: dict[str, list[float]] = field(default_factory=dict)
    precipitation: dict[str, list[float]] = field(default_factory=dict)
    # hourly: date_hour_utc → list of member values
    temperature_hourly: dict[str, list[float]] = field(default_factory=dict)


@dataclass
class PointForecast:
    """Single deterministic forecast from NWS or Met.no."""
    source: str   # "nws" | "metno"
    station: str
    temperature_high: dict[str, float] = field(default_factory=dict)   # date → °F
    temperature_low: dict[str, float] = field(default_factory=dict)
    temperature_hourly: dict[str, float] = field(default_factory=dict)  # YYYY-MM-DDTHH:00 UTC → °F


@dataclass
class MetarObs:
    station: str
    temp_c: float
    wind_kt: float
    precip_in: float
    ts: datetime


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_ensemble(station: str) -> Optional[EnsembleResult]:
    """Return cached or freshly-fetched ensemble for an ICAO station."""
    now = time.time()
    cached = _ensemble_cache.get(station)
    # Use cache if fresh (within normal TTL) OR if we're rate-limited (keep stale cache indefinitely during backoff)
    if cached:
        cache_age = now - cached[0]
        if cache_age < config.OPEN_METEO_CACHE_SECONDS:
            return cached[1]  # Fresh cache
        # Check if we're currently rate-limited — if so, use stale cache to avoid trading halt
        if now < _open_meteo_blocked_until:
            logger.debug(f"Using stale {station} ensemble cache (age {cache_age:.0f}s) due to rate-limit")
            return cached[1]

    coords = config.STATION_COORDS.get(station)
    if not coords:
        logger.warning(f"No coords for station {station}")
        return None

    lat, lon, city = coords
    result = _fetch_open_meteo(station, lat, lon)

    if result is None:
        # Fetch failed (rate-limit or network error) — keep stale cache rather than evicting good data
        if cached:
            logger.debug(f"Keeping stale ensemble cache for {station} after failed refresh")
            return cached[1]
        return None

    if config.USE_AIGEFS:
        _merge_aigefs(result, lat, lon)

    _ensemble_cache[station] = (now, result)
    return result


def get_metar(station: str) -> Optional[MetarObs]:
    """Return cached or fresh METAR observation for an ICAO station."""
    now = time.time()
    cached = _metar_cache.get(station)
    if cached and (now - cached[0]) < config.METAR_CACHE_SECONDS:
        return cached[1]

    obs = _fetch_metar(station)
    _metar_cache[station] = (now, obs)
    return obs


def get_nws_forecast(station: str) -> Optional[PointForecast]:
    """Return cached or fresh NWS point forecast for a US ICAO station."""
    if not config.USE_NWS:
        return None
    now = time.time()
    cached = _nws_cache.get(station)
    if cached and (now - cached[0]) < config.NWS_CACHE_SECONDS:
        return cached[1]
    coords = config.STATION_COORDS.get(station)
    if not coords:
        return None
    lat, lon, _ = coords
    result = _fetch_nws(station, lat, lon)
    _nws_cache[station] = (now, result)
    return result


def get_metno_forecast(station: str) -> Optional[PointForecast]:
    """Return cached or fresh Met.no point forecast for an ICAO station."""
    if not config.USE_METNO:
        return None
    now = time.time()
    cached = _metno_cache.get(station)
    if cached and (now - cached[0]) < config.METNO_CACHE_SECONDS:
        return cached[1]
    coords = config.STATION_COORDS.get(station)
    if not coords:
        return None
    lat, lon, _ = coords
    result = _fetch_metno(station, lat, lon)
    _metno_cache[station] = (now, result)
    return result


def clear_cache() -> None:
    _ensemble_cache.clear()
    _metar_cache.clear()
    _nws_cache.clear()
    _metno_cache.clear()


# ---------------------------------------------------------------------------
# Open-Meteo fetcher (31 GFS members)
# ---------------------------------------------------------------------------

def _fetch_open_meteo(station: str, lat: float, lon: float) -> Optional[EnsembleResult]:
    params = {
        "latitude": lat,
        "longitude": lon,
        "models": "gfs_seamless",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_gusts_10m_max",
        "hourly": "temperature_2m",
        "ensemble": "true",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "forecast_days": 7,
        "timezone": "UTC",
    }
    global _open_meteo_last_request, _open_meteo_blocked_until
    now = time.time()
    # If rate-limited, skip the API call and let analyzer use fallback sources (METAR, NWS, Met.no)
    # instead of repeatedly hammering the API
    if now < _open_meteo_blocked_until:
        remaining = int(_open_meteo_blocked_until - now)
        logger.debug(f"Open-Meteo backed off for {station}, {remaining}s remaining — skipping request")
        return None
    wait = _OPEN_METEO_MIN_INTERVAL - (now - _open_meteo_last_request)
    if wait > 0:
        time.sleep(wait)
    _open_meteo_last_request = time.time()

    try:
        resp = requests.get(
            config.OPEN_METEO_BASE_URL,
            params=params,
            timeout=15,
        )
        if resp.status_code == 429:
            _open_meteo_blocked_until = time.time() + _OPEN_METEO_BACKOFF
            logger.warning(f"Open-Meteo rate-limited for {station}, backing off {_OPEN_METEO_BACKOFF:.0f}s")
            return None
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error(f"Open-Meteo fetch failed for {station}: {e}")
        return None

    result = EnsembleResult(
        station=station,
        lat=lat,
        lon=lon,
        members=0,
        gfs_count=0,
        ai_count=0,
    )

    daily = data.get("daily", {})
    dates = daily.get("time", [])

    # Detect ensemble members: temperature_2m_max, temperature_2m_max_member01 … member30
    max_keys = [k for k in daily if k.startswith("temperature_2m_max")]
    min_keys = [k for k in daily if k.startswith("temperature_2m_min")]
    gust_keys = [k for k in daily if k.startswith("wind_gusts_10m_max")]
    precip_keys = [k for k in daily if k.startswith("precipitation_sum")]

    for i, date in enumerate(dates):
        result.temperature_high[date] = _extract_members(daily, max_keys, i)
        result.temperature_low[date] = _extract_members(daily, min_keys, i)
        result.wind_gust[date] = _extract_members(daily, gust_keys, i)
        result.precipitation[date] = _extract_members(daily, precip_keys, i)

    # Hourly temperature members
    hourly = data.get("hourly", {})
    hour_times = hourly.get("time", [])
    temp_h_keys = [k for k in hourly if k.startswith("temperature_2m")]
    for i, ts in enumerate(hour_times):
        result.temperature_hourly[ts] = _extract_members(hourly, temp_h_keys, i)

    member_count = len(result.temperature_high[dates[0]]) if dates else 0
    result.gfs_count = member_count
    result.members = member_count

    logger.debug(f"Open-Meteo {station}: {member_count} GFS members, {len(dates)} days")
    return result


def _extract_members(data: dict, keys: list[str], idx: int) -> list[float]:
    """Pull the value at position idx from each key that has a list value."""
    vals: list[float] = []
    for k in sorted(keys):
        series = data.get(k)
        if isinstance(series, list) and idx < len(series) and series[idx] is not None:
            vals.append(float(series[idx]))
    return vals


# ---------------------------------------------------------------------------
# ECMWF IFS 0.25° fetcher (51 members via Open-Meteo, free, no auth)
# ---------------------------------------------------------------------------

def _merge_aigefs(result: EnsembleResult, lat: float, lon: float) -> None:
    """
    Fetch ECMWF IFS 0.25° 51-member ensemble from Open-Meteo and merge into result.
    Uses the same ensemble-api endpoint as the GFS fetch — no extra dependencies.
    Falls back silently to GFS-only if the fetch fails.
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "models": "ecmwf_ifs025",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_gusts_10m_max",
        "hourly": "temperature_2m",
        "ensemble": "true",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "forecast_days": 7,
        "timezone": "UTC",
    }
    global _open_meteo_last_request, _open_meteo_blocked_until
    now = time.time()
    if now < _open_meteo_blocked_until:
        logger.debug(f"Open-Meteo backed off for ECMWF {result.station}, staying at GFS-only")
        return
    wait = _OPEN_METEO_MIN_INTERVAL - (now - _open_meteo_last_request)
    if wait > 0:
        time.sleep(wait)
    _open_meteo_last_request = time.time()

    try:
        resp = requests.get(config.OPEN_METEO_BASE_URL, params=params, timeout=15)
        if resp.status_code == 429:
            _open_meteo_blocked_until = time.time() + _OPEN_METEO_BACKOFF
            logger.warning(f"ECMWF fetch rate-limited for {result.station}, backing off {_OPEN_METEO_BACKOFF:.0f}s — staying at GFS-only")
            return
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning(f"ECMWF fetch failed for {result.station}: {e} — staying at GFS-only")
        return

    daily = data.get("daily", {})
    dates = daily.get("time", [])
    hourly = data.get("hourly", {})
    hour_times = hourly.get("time", [])

    max_keys   = [k for k in daily  if k.startswith("temperature_2m_max")]
    min_keys   = [k for k in daily  if k.startswith("temperature_2m_min")]
    gust_keys  = [k for k in daily  if k.startswith("wind_gusts_10m_max")]
    precip_keys= [k for k in daily  if k.startswith("precipitation_sum")]
    temp_h_keys= [k for k in hourly if k.startswith("temperature_2m")]

    ai_member_count = len(max_keys)
    if ai_member_count == 0:
        logger.warning(f"ECMWF: no members returned for {result.station}")
        return

    for i, date in enumerate(dates):
        if date in result.temperature_high:
            result.temperature_high[date].extend(_extract_members(daily, max_keys, i))
            result.temperature_low[date].extend(_extract_members(daily, min_keys, i))
            result.wind_gust[date].extend(_extract_members(daily, gust_keys, i))
            result.precipitation[date].extend(_extract_members(daily, precip_keys, i))

    for i, ts in enumerate(hour_times):
        if ts in result.temperature_hourly:
            result.temperature_hourly[ts].extend(_extract_members(hourly, temp_h_keys, i))

    result.ai_count = ai_member_count
    result.members  = result.gfs_count + ai_member_count
    logger.info(
        f"ECMWF IFS {result.station}: {ai_member_count} members merged → "
        f"{result.members} total (GFS+ECMWF)"
    )


# ---------------------------------------------------------------------------
# NWS point forecast fetcher (US only)
# ---------------------------------------------------------------------------

_NWS_HEADERS = {"User-Agent": "kalshi-weather-bot/1.0"}


def _get_nws_urls(station: str, lat: float, lon: float) -> Optional[tuple[str, str]]:
    """Resolve NWS gridpoint URLs for a station; result is cached permanently."""
    if station in _nws_points_cache:
        return _nws_points_cache[station]
    try:
        resp = requests.get(
            f"{config.NWS_BASE_URL}/points/{lat:.4f},{lon:.4f}",
            headers=_NWS_HEADERS,
            timeout=10,
        )
        resp.raise_for_status()
        props = resp.json().get("properties", {})
        forecast_url = props.get("forecast", "")
        hourly_url = props.get("forecastHourly", "")
        if not forecast_url:
            return None
        _nws_points_cache[station] = (forecast_url, hourly_url)
        return forecast_url, hourly_url
    except Exception as e:
        logger.warning(f"NWS /points failed for {station}: {e}")
        return None


def _fetch_nws(station: str, lat: float, lon: float) -> Optional[PointForecast]:
    urls = _get_nws_urls(station, lat, lon)
    if not urls:
        return None
    forecast_url, hourly_url = urls
    result = PointForecast(source="nws", station=station)

    # Daily high/low
    try:
        resp = requests.get(forecast_url, headers=_NWS_HEADERS, timeout=10)
        resp.raise_for_status()
        for period in resp.json().get("properties", {}).get("periods", []):
            try:
                dt = datetime.fromisoformat(period["startTime"]).astimezone(timezone.utc)
                date = dt.strftime("%Y-%m-%d")
            except Exception:
                continue
            temp = period.get("temperature")
            if temp is None:
                continue
            temp_f = float(temp) if period.get("temperatureUnit", "F") == "F" else float(temp) * 9 / 5 + 32
            if period.get("isDaytime"):
                result.temperature_high[date] = temp_f
            else:
                result.temperature_low[date] = temp_f
    except Exception as e:
        logger.warning(f"NWS daily forecast failed for {station}: {e}")
        return None

    # Hourly (best-effort)
    if hourly_url:
        try:
            resp = requests.get(hourly_url, headers=_NWS_HEADERS, timeout=10)
            resp.raise_for_status()
            for period in resp.json().get("properties", {}).get("periods", []):
                try:
                    dt = datetime.fromisoformat(period["startTime"]).astimezone(timezone.utc)
                    ts = dt.strftime("%Y-%m-%dT%H:00")
                except Exception:
                    continue
                temp = period.get("temperature")
                if temp is None:
                    continue
                temp_f = float(temp) if period.get("temperatureUnit", "F") == "F" else float(temp) * 9 / 5 + 32
                result.temperature_hourly[ts] = temp_f
        except Exception as e:
            logger.warning(f"NWS hourly forecast failed for {station}: {e}")

    logger.debug(f"NWS {station}: {len(result.temperature_high)} days, {len(result.temperature_hourly)} hourly")
    return result


# ---------------------------------------------------------------------------
# Met.no point forecast fetcher (global)
# ---------------------------------------------------------------------------

_METNO_HEADERS = {"User-Agent": "kalshi-weather-bot/1.0 contact@example.com"}


def _fetch_metno(station: str, lat: float, lon: float) -> Optional[PointForecast]:
    try:
        resp = requests.get(
            config.METNO_BASE_URL,
            params={"lat": round(lat, 4), "lon": round(lon, 4)},
            headers=_METNO_HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning(f"Met.no fetch failed for {station}: {e}")
        return None

    result = PointForecast(source="metno", station=station)
    daily_temps: dict[str, list[float]] = {}

    for entry in data.get("properties", {}).get("timeseries", []):
        try:
            dt = datetime.fromisoformat(entry["time"].replace("Z", "+00:00"))
            date = dt.strftime("%Y-%m-%d")
            ts = dt.strftime("%Y-%m-%dT%H:00")
        except Exception:
            continue
        temp_c = entry.get("data", {}).get("instant", {}).get("details", {}).get("air_temperature")
        if temp_c is None:
            continue
        temp_f = float(temp_c) * 9 / 5 + 32
        result.temperature_hourly[ts] = temp_f
        daily_temps.setdefault(date, []).append(temp_f)

    for date, temps in daily_temps.items():
        result.temperature_high[date] = max(temps)
        result.temperature_low[date] = min(temps)

    logger.debug(f"Met.no {station}: {len(result.temperature_high)} days, {len(result.temperature_hourly)} hourly")
    return result


# ---------------------------------------------------------------------------
# METAR fetcher
# ---------------------------------------------------------------------------

def _fetch_metar(station: str) -> Optional[MetarObs]:
    try:
        resp = requests.get(
            config.METAR_BASE_URL,
            params={"ids": station, "format": "json", "hours": 2},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.error(f"METAR fetch failed for {station}: {e}")
        return None

    if not data:
        return None

    obs = data[0]
    try:
        temp_c = float(obs.get("temp") or obs.get("temp_c") or 0)
        wdir = obs.get("wdir", 0) or 0
        wspd = float(obs.get("wspd") or 0)
        wgst = float(obs.get("wgst") or wspd)
        precip = float(obs.get("precip") or 0)
        ts_str = obs.get("obsTime") or obs.get("obs_time") or ""
        try:
            ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        except Exception:
            ts = datetime.now(timezone.utc)
        return MetarObs(
            station=station,
            temp_c=temp_c,
            wind_kt=wgst,
            precip_in=precip,
            ts=ts,
        )
    except Exception as e:
        logger.error(f"METAR parse error for {station}: {e}")
        return None


def temp_c_to_f(c: float) -> float:
    return c * 9 / 5 + 32
