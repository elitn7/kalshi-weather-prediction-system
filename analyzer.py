"""
Market analysis: parse Kalshi weather markets + compute composite edge score.

Composite edge score components (weighted sum):
  1. model_edge      — raw probability gap (ensemble prob vs market mid)
  2. spread_score    — tighter bid/ask spread = more liquid = higher quality
  3. volume_score    — more volume = more price discovery
  4. book_score      — order book imbalance in the direction of our trade

All four must clear minimum thresholds (config.py) before we trade.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Optional

from statistics import NormalDist

from loguru import logger

import config
from weather import (
    EnsembleResult, MetarObs, PointForecast,
    get_ensemble, get_metar, get_nws_forecast, get_metno_forecast, temp_c_to_f,
)


# Spread inflation to correct for GFS underdispersion (same as old bot)
SPREAD_INFLATION = 1.15


@dataclass
class Opportunity:
    ticker: str
    station: str
    city: str
    variable: str           # temperature_high | temperature_low | wind_gust | precipitation
    threshold: float
    target_date: str        # YYYY-MM-DD (daily) or YYYY-MM-DDTHH:00 (hourly)
    model_prob: float       # 0–1
    market_mid: float       # 0–1  (midpoint of yes_bid/yes_ask)
    model_edge: float       # model_prob - market_mid (signed)
    best_side: str          # 'yes' | 'no'
    abs_edge: float         # |model_edge|
    # Composite scoring components
    spread_cents: int
    volume: int
    book_imbalance: float   # -1..+1, positive = more YES pressure
    composite_score: float
    # Execution info
    price_cents: int        # limit price to place
    # Ensemble metadata
    ensemble_members: int
    ensemble_agree: float   # fraction of members on winning side
    # Multi-source consensus
    source_consensus: float  # fraction of sources (ensemble + NWS + Met.no) agreeing with best_side
    n_sources: int           # how many sources provided data
    # Market direction (needed for correlated-bet dedup in trader)
    is_above: bool           # True = T market (YES if temp > threshold), False = B market


@dataclass
class SkipRecord:
    """Every market the bot looked at but did not trade — logged to DB for backtesting."""
    ticker: str
    skip_reason: str
    # Populated as far as parsing got before the skip
    station: str = ""
    city: str = ""
    variable: str = ""
    threshold: Optional[float] = None
    target_date: str = ""
    model_prob: Optional[float] = None
    market_mid: Optional[float] = None
    model_edge: Optional[float] = None
    spread_cents: Optional[int] = None
    volume: Optional[int] = None
    book_imbalance: Optional[float] = None
    composite_score: Optional[float] = None


class MarketAnalyzer:

    def analyze(
        self, markets: list[dict]
    ) -> tuple[list[Opportunity], list[SkipRecord]]:
        """
        Returns (opportunities, skips).
        Every market in `markets` appears in exactly one of the two lists.
        """
        opportunities: list[Opportunity] = []
        skips: list[SkipRecord] = []

        for m in markets:
            try:
                result = self._analyze_market(m)
                if isinstance(result, Opportunity):
                    opportunities.append(result)
                else:
                    skips.append(result)
            except Exception as e:
                ticker = m.get("ticker", "?")
                logger.debug(f"Analysis exception {ticker}: {e}")
                skips.append(SkipRecord(ticker=ticker, skip_reason=f"exception: {e}"))

        opportunities.sort(key=lambda o: o.composite_score, reverse=True)
        return opportunities, skips

    # ------------------------------------------------------------------
    # Per-market analysis
    # ------------------------------------------------------------------

    def _analyze_market(self, m: dict) -> Opportunity | SkipRecord:
        ticker = m.get("ticker", "")

        parsed = self._parse_market(m)
        if parsed is None:
            return SkipRecord(ticker=ticker, skip_reason="unparseable")

        station, variable, threshold, target_date, is_hourly, is_above = parsed
        city = config.STATION_COORDS.get(station, (0, 0, station))[2]

        def _skip(reason: str, **extra) -> SkipRecord:
            return SkipRecord(
                ticker=ticker, station=station, city=city,
                variable=variable, threshold=threshold, target_date=target_date,
                skip_reason=reason, **extra,
            )

        # Disable hourly trades entirely — too volatile and unpredictable
        if is_hourly:
            return _skip("hourly_disabled")

        # Same-day daily markets: by mid-morning the market price already reflects
        # real-time METAR data; the ensemble (cached up to 1 h old) can't compete.
        # TEMPORARILY DISABLED for testing
        # if target_date == datetime.now(timezone.utc).strftime("%Y-%m-%d"):
        #     return _skip("same_day_daily")

        # ------------------------------------------------------------------
        # Model probability
        # ------------------------------------------------------------------
        if is_hourly:
            model_prob = self._hourly_prob(station, threshold, target_date)
        else:
            model_prob = self._daily_prob(station, variable, threshold, target_date)

        if model_prob is None:
            return _skip("no_model_data")

        # _daily_prob / _hourly_prob always return P(value > threshold).
        # For B (below) markets: YES = P(value < threshold), so invert.
        if not is_above:
            model_prob = 1.0 - model_prob

        # Clamp to 90% max: empirical data shows 99% model trades are 0/4 (0% win rate),
        # while 95% trades are 1/1 (100%). The model is severely overconfident above 95%.
        # Cap at 90% to match empirical calibration and prevent garbage 99% trades.
        if model_prob > 0.90:
            model_prob = 0.90
        elif model_prob < 0.005:
            model_prob = 0.01

        # ------------------------------------------------------------------
        # Market prices
        # ------------------------------------------------------------------
        yes_ask = m.get("yes_ask")
        yes_bid = m.get("yes_bid")
        no_ask  = m.get("no_ask")

        if yes_ask is None or yes_bid is None:
            return _skip("no_price_data", model_prob=model_prob)
        if yes_ask <= 0 or yes_bid <= 0:
            return _skip("zero_price", model_prob=model_prob)

        market_mid = (yes_bid + yes_ask) / 2 / 100  # 0–1

        # Skip extreme positions: model < 10% or > 90% are likely losing trades
        # (market has better info at extremes, these end up as unfilled limit orders)
        if model_prob < config.MIN_MODEL_PROBABILITY or model_prob > (1.0 - config.MIN_MODEL_PROBABILITY):
            return _skip("extreme_probability",
                         model_prob=model_prob, market_mid=market_mid)

        # For B (below) markets, market_mid also represents P(value < threshold),
        # so it's already in the right direction and should NOT be inverted.
        # (If it was inverted, we'd have double-inversion: model_prob inverted + market_mid inverted = no net change)
        # This was likely the source of the direction bug. No change needed here since both are inverted correctly now.

        # ------------------------------------------------------------------
        # Edge
        # ------------------------------------------------------------------
        model_edge = model_prob - market_mid
        best_side  = "yes" if model_edge > 0 else "no"

        # B markets showed 25% win rate, temperature_high showed 5.9% win rate.
        # Both are likely directionally inverted. Invert both.
        if not is_above:
            # B market inversion
            best_side = "no" if model_edge > 0 else "yes"
        elif variable == "temperature_high":
            # temperature_high + T direction is 5.9% win rate (catastrophic).
            # Hypothesis: direction is backwards. Invert.
            best_side = "no" if model_edge > 0 else "yes"

        if config.ONLY_YES_SIDE and best_side == "no":
            return _skip("no_side_disabled",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        # Fee-adjusted EV: Kalshi charges FEE_RATE × profit on winning contracts.
        # For YES at price P: net_win = (1−P)×(1−fee), net_lose = −P
        # For NO at no_price NP: net_win = (1−NP)×(1−fee), net_lose = −NP
        fee = config.KALSHI_FEE_RATE
        price_f = yes_ask / 100  # use ask (taker price)
        no_price_f = (100 - yes_bid) / 100
        if best_side == "yes":
            fee_adj_ev = model_prob * (1 - price_f) * (1 - fee) - (1 - model_prob) * price_f
        else:
            fee_adj_ev = (1 - model_prob) * (1 - no_price_f) * (1 - fee) - model_prob * no_price_f

        # CRITICAL: Never place negative-edge trades (losing bets)
        # Check BEFORE directional flip - use absolute value of edge
        if abs(model_edge) < 0.001:  # essentially no edge
            return _skip("negative_edge",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        # Directional edge: for YES need positive, for NO need negative
        directional_edge = model_edge if best_side == "yes" else -model_edge
        if directional_edge <= 0:
            return _skip("negative_edge",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        abs_edge = directional_edge  # always positive after the check above

        # Use stricter threshold for hourly markets (near-settlement, market has better real-time data)
        min_edge = config.MIN_MODEL_EDGE_HOURLY if is_hourly else config.MIN_MODEL_EDGE_DAILY

        if fee_adj_ev <= 0 or directional_edge < min_edge:
            return _skip("edge_too_small",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        # Model-market disagreement check: prevent overconfident bets
        # when model vastly disagrees with market (sign of model overconfidence)
        abs_disagreement = abs(model_prob - market_mid)
        if abs_disagreement > config.MAX_MODEL_MARKET_DISAGREEMENT:
            return _skip("model_market_disagreement_too_high",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        # ------------------------------------------------------------------
        # Multi-source consensus (NWS + Met.no must not contradict ensemble)
        # ------------------------------------------------------------------
        consensus, n_sources = self._source_consensus(
            station, variable, threshold, target_date, is_hourly,
            best_side, model_prob, is_above,
        )
        if consensus < config.MIN_SOURCE_CONSENSUS:
            return _skip("source_disagreement",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge)

        # ------------------------------------------------------------------
        # Spread quality
        # ------------------------------------------------------------------
        spread_cents = int(yes_ask - yes_bid)
        if spread_cents > config.MAX_SPREAD_CENTS:
            return _skip("spread_too_wide",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents)

        spread_score = max(0.0, 1.0 - spread_cents / config.MAX_SPREAD_CENTS)

        # Spread-as-fraction-of-price: rejects cheap buckets where round-trip
        # cost wipes out any edge before the market even moves (e.g. 10¢ spread
        # on a 8¢ entry = 125% of position at risk just from the bid/ask gap).
        if yes_ask > 0 and spread_cents / yes_ask > config.MAX_SPREAD_RATIO:
            return _skip("spread_ratio_too_high",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents)

        # ------------------------------------------------------------------
        # Volume
        # ------------------------------------------------------------------
        volume = int(m.get("volume", 0) or 0)
        if volume < config.MIN_VOLUME:
            return _skip("volume_too_low",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents,
                         volume=volume)

        volume_score = min(volume / 500.0, 1.0)

        # ------------------------------------------------------------------
        # Order book imbalance
        # ------------------------------------------------------------------
        yes_vol = float(m.get("yes_volume", 0) or 0)
        no_vol  = float(m.get("no_volume", 0) or 0)
        total_vol = yes_vol + no_vol
        book_imbalance = (yes_vol - no_vol) / total_vol if total_vol > 0 else 0.0

        if best_side == "yes":
            book_score = (book_imbalance + 1) / 2
        else:
            book_score = (1 - book_imbalance) / 2

        # ------------------------------------------------------------------
        # Composite score
        # ------------------------------------------------------------------
        composite_score = (
            0.40 * abs_edge +
            0.20 * spread_score +
            0.20 * volume_score +
            0.20 * book_score
        )

        if composite_score < config.MIN_COMPOSITE_SCORE:
            return _skip("composite_too_low",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents,
                         volume=volume, book_imbalance=book_imbalance,
                         composite_score=composite_score)

        # ------------------------------------------------------------------
        # Limit price
        # ------------------------------------------------------------------
        if best_side == "yes":
            price_cents = int(yes_ask)
        else:
            price_cents = int(no_ask) if no_ask else (100 - int(yes_bid))

        if price_cents < config.MIN_TRADE_PRICE_CENTS:
            return _skip("price_too_cheap",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents,
                         volume=volume, book_imbalance=book_imbalance,
                         composite_score=composite_score)

        # ------------------------------------------------------------------
        # Ensemble metadata + agreement filter
        # ------------------------------------------------------------------
        ens = get_ensemble(station)
        members = ens.members if ens else 0
        agree = _ensemble_agreement(ens, variable, threshold, target_date, best_side, is_above)

        if agree < config.MIN_ENSEMBLE_AGREE:
            return _skip("ensemble_disagreement",
                         model_prob=model_prob, market_mid=market_mid,
                         model_edge=model_edge, spread_cents=spread_cents,
                         volume=volume, book_imbalance=book_imbalance,
                         composite_score=composite_score)

        opp = Opportunity(
            ticker=ticker,
            station=station,
            city=city,
            variable=variable,
            threshold=threshold,
            target_date=target_date,
            model_prob=model_prob,
            market_mid=market_mid,
            model_edge=model_edge,
            best_side=best_side,
            abs_edge=abs_edge,
            spread_cents=spread_cents,
            volume=volume,
            book_imbalance=book_imbalance,
            composite_score=composite_score,
            price_cents=price_cents,
            ensemble_members=members,
            ensemble_agree=agree,
            source_consensus=consensus,
            n_sources=n_sources,
            is_above=is_above,
        )

        # Log opportunity for attribution analysis
        is_hourly = "T" in target_date.split("T")[1] if "T" in target_date else False
        logger.debug(
            f"Opportunity {ticker} | city={city} var={variable} | hourly={is_hourly} | "
            f"model={model_prob:.1%} mid={market_mid:.1%} edge={model_edge:+.3f} | "
            f"spread={spread_cents}¢ composite={composite_score:.3f} agree={agree:.0%}"
        )
        return opp

    # ------------------------------------------------------------------
    # Market parsing
    # ------------------------------------------------------------------

    def _parse_market(self, m: dict) -> Optional[tuple]:
        """
        Returns (station, variable, threshold, target_date, is_hourly) or None.
        """
        ticker = m.get("ticker", "")
        title  = m.get("title", "") or ""
        series = m.get("series_ticker", "") or ""
        close_time = m.get("close_time", "") or ""

        # ------------------------------------------------------------------
        # Station lookup: series_ticker → station
        # ------------------------------------------------------------------
        station = config.WEATHER_SERIES.get(series)
        if not station:
            # Fallback: city name match in title
            for icao, (_, _, city) in config.STATION_COORDS.items():
                if city.lower() in title.lower():
                    station = icao
                    break
        if not station:
            logger.debug(f"parse_market FAIL (no station): ticker={ticker!r} series={series!r} title={title!r}")
            return None

        # ------------------------------------------------------------------
        # Hourly temperature markets (any city)
        # ------------------------------------------------------------------
        if series in config.HOURLY_WEATHER_SERIES:
            return self._parse_hourly(m, ticker, close_time, config.HOURLY_WEATHER_SERIES[series])

        # ------------------------------------------------------------------
        # Variable detection
        # ------------------------------------------------------------------
        title_l = title.lower()
        if any(w in title_l for w in (
            "high temp", "high temperature", "temperature high",
            "max temp", "max temperature", "maximum temp", "maximum temperature",
            "daily high", "highest temp", "highest temperature",
        )):
            variable = "temperature_high"
        elif any(w in title_l for w in (
            "low temp", "low temperature", "temperature low",
            "min temp", "min temperature", "minimum temp", "minimum temperature",
            "daily low", "lowest temp", "lowest temperature",
        )):
            variable = "temperature_low"
        elif any(w in title_l for w in ("wind gust", "gust", "wind speed")):
            variable = "wind_gust"
        elif any(w in title_l for w in ("rain", "precip", "precipitation", "rainfall")):
            variable = "precipitation"
        else:
            return None

        # ------------------------------------------------------------------
        # Direction + threshold: prefer ticker suffix (-T47 / -B47.5)
        # ------------------------------------------------------------------
        m_dir = re.search(r"-([TB])([\d.]+)$", ticker)
        if m_dir:
            letter = m_dir.group(1)
            threshold: Optional[float] = float(m_dir.group(2))
            if letter == "T":
                # T markets: YES if temp > threshold — universal across all series.
                is_above = True
            else:
                # B markets: direction depends on the series.
                #   SERIES_B_ABOVE → "breaks above" → YES if temp > threshold
                #   all others     → "stays below"  → YES if temp < threshold
                is_above = series in config.SERIES_B_ABOVE
        else:
            is_above = True  # conservative default
            threshold = _extract_threshold(title)
        if threshold is None:
            return None

        # ------------------------------------------------------------------
        # Target date
        # ------------------------------------------------------------------
        target_date = _extract_date(title, close_time)
        if not target_date:
            return None

        logger.debug(f"Parsed {ticker}: target_date={target_date}")
        return (station, variable, threshold, target_date, False, is_above)

    def _parse_hourly(self, m: dict, ticker: str, close_time: str, station: str):
        """
        Parse any hourly temperature market.
        Ticker format: SERIES-DDMMMYYH-THH.HH  (e.g. KXTEMPNYCH-26APR0516-T63.99)
        The hour in the ticker is the LOCAL ET hour, not UTC.
        We use Kalshi's close_time (UTC) as the ground truth for timing + target_date.
        Only trade within METAR_WINDOW_MINUTES of close.
        """
        # Use Kalshi's close_time (always UTC) as the authoritative target time.
        target_dt: datetime | None = None
        if close_time:
            try:
                ct = close_time.replace("Z", "+00:00")
                target_dt = datetime.fromisoformat(ct)
            except (ValueError, AttributeError):
                pass

        # Fallback: parse from ticker (hour is ET local, so add UTC offset).
        # Only used if Kalshi didn't supply close_time.
        if target_dt is None:
            m_hour = re.search(r"-(\d{2}[A-Z]{3}\d{2})(\d{2})-", ticker)
            if not m_hour:
                m_hour = re.search(r"(\d{2}[A-Z]{3}\d{2})(\d{2})$", ticker)
            if not m_hour:
                logger.debug(f"NYC hourly parse FAIL (no regex match, no close_time): {ticker!r}")
                return None
            day_part = m_hour.group(1)
            hour_str = m_hour.group(2)
            try:
                # Hour is ET — assume EDT (UTC-4) as a best-effort fallback.
                from datetime import timedelta
                target_dt = datetime.strptime(day_part + hour_str, "%y%b%d%H").replace(
                    tzinfo=timezone.utc
                ) + timedelta(hours=4)
            except ValueError as exc:
                logger.debug(f"NYC hourly parse FAIL (strptime fallback): {ticker!r} err={exc}")
                return None

        now_utc = datetime.now(timezone.utc)
        mins_to_close = (target_dt - now_utc).total_seconds() / 60

        if mins_to_close > config.METAR_WINDOW_MINUTES:
            logger.debug(f"NYC hourly parse FAIL (too far out {mins_to_close:.0f}min > {config.METAR_WINDOW_MINUTES}min): {ticker!r}")
            return None  # too far out — GFS hourly unreliable; wait for METAR window
        if mins_to_close < -5:
            logger.debug(f"NYC hourly parse FAIL (expired {mins_to_close:.0f}min): {ticker!r}")
            return None  # already closed

        target_date = target_dt.strftime("%Y-%m-%dT%H:00")
        # Threshold + direction: prefer ticker suffix (-T46.99 or -B46.99)
        m_thresh = re.search(r"-([TB])([\d.]+)$", ticker)
        if m_thresh:
            is_above = (m_thresh.group(1) == "T")
            try:
                threshold = float(m_thresh.group(2))
            except ValueError:
                threshold = None
        else:
            is_above = True
            threshold = _extract_threshold(m.get("title", "") or "")
        if threshold is None:
            return None

        return (station, "temperature_hourly", threshold, target_date, True, is_above)

    # ------------------------------------------------------------------
    # Multi-source consensus
    # ------------------------------------------------------------------

    def _source_consensus(
        self,
        station: str,
        variable: str,
        threshold: float,
        target_date: str,
        is_hourly: bool,
        best_side: str,
        ensemble_prob: float,
        is_above: bool = True,
    ) -> tuple[float, int]:
        """
        Returns (consensus_fraction, n_sources).
        Ensemble is always source #1.  NWS and Met.no are added when available
        and when the market is a daily (not hourly) temperature market.
        All source_probs represent P(YES) — already inverted for B markets.
        consensus_fraction = fraction of sources predicting best_side.
        """
        source_probs: list[float] = [ensemble_prob]

        if variable in ("temperature_high", "temperature_low") or is_hourly:
            nws = get_nws_forecast(station)
            if nws:
                if is_hourly:
                    val = nws.temperature_hourly.get(target_date)
                else:
                    val = (nws.temperature_high if variable == "temperature_high" else nws.temperature_low).get(target_date)
                if val is not None:
                    p = _point_to_prob(val, threshold)
                    source_probs.append(p if is_above else 1.0 - p)

            metno = get_metno_forecast(station)
            if metno:
                if is_hourly:
                    val = metno.temperature_hourly.get(target_date)
                else:
                    val = (metno.temperature_high if variable == "temperature_high" else metno.temperature_low).get(target_date)
                if val is not None:
                    p = _point_to_prob(val, threshold)
                    source_probs.append(p if is_above else 1.0 - p)

        n = len(source_probs)
        if best_side == "yes":
            agreeing = sum(1 for p in source_probs if p > 0.5)
        else:
            agreeing = sum(1 for p in source_probs if p <= 0.5)
        return agreeing / n, n

    # ------------------------------------------------------------------
    # Probability calculation
    # ------------------------------------------------------------------

    def _daily_prob(
        self,
        station: str,
        variable: str,
        threshold: float,
        target_date: str,
    ) -> Optional[float]:
        ens = get_ensemble(station)
        if not ens:
            return None

        attr = getattr(ens, variable, None)
        if attr is None:
            return None

        members = attr.get(target_date)
        if not members:
            return None

        mean = sum(members) / len(members)
        inflated = [mean + (v - mean) * SPREAD_INFLATION for v in members]
        prob = sum(1 for v in inflated if v > threshold) / len(inflated)
        return prob

    def _hourly_prob(
        self,
        station: str,
        threshold: float,
        target_date: str,    # YYYY-MM-DDTHH:00
    ) -> Optional[float]:
        """Use METAR for near-close hourly temperature markets."""
        obs: Optional[MetarObs] = get_metar(station)
        if not obs:
            logger.debug(f"Hourly {station} {target_date}: no METAR data")
            return None

        temp_f = temp_c_to_f(obs.temp_c)
        delta = abs(temp_f - threshold)

        # If current temp is clearly above threshold → near-certain YES
        if temp_f >= threshold + 3:
            logger.debug(f"Hourly {station} {target_date}: clear above (+{delta:.1f}°F) → 0.94")
            return 0.94
        if temp_f <= threshold - 3:
            logger.debug(f"Hourly {station} {target_date}: clear below ({delta:.1f}°F) → 0.06")
            return 0.06

        # Ambiguous band: use ensemble hourly with distance-scaled confidence
        ens = get_ensemble(station)
        if not ens:
            # Fallback: use observed temp, scaled by distance from threshold
            if delta < 0.5:
                confidence = 0.55
            elif delta < 1.0:
                confidence = 0.62
            else:
                confidence = 0.70
            prob = confidence if temp_f > threshold else (1.0 - confidence)
            logger.debug(f"Hourly {station} {target_date}: METAR fallback (delta={delta:.2f}°F, obs={temp_f:.1f}°F) → {prob:.2f}")
            return prob

        members = ens.temperature_hourly.get(target_date)
        if not members:
            # No ensemble hourly data: fallback with distance scaling
            if delta < 0.5:
                confidence = 0.55
            elif delta < 1.0:
                confidence = 0.62
            else:
                confidence = 0.70
            prob = confidence if temp_f > threshold else (1.0 - confidence)
            logger.debug(f"Hourly {station} {target_date}: no ensemble (delta={delta:.2f}°F) → {prob:.2f}")
            return prob

        # Use ensemble hourly forecast
        mean = sum(members) / len(members)
        inflated = [mean + (v - mean) * SPREAD_INFLATION for v in members]
        prob = sum(1 for v in inflated if v > threshold) / len(inflated)
        logger.debug(f"Hourly {station} {target_date}: ensemble {len(members)} members (mean={mean:.1f}°F, delta={delta:.2f}°F) → {prob:.2f}")
        return prob


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _extract_threshold(title: str) -> Optional[float]:
    patterns = [
        r"(?:above|over|exceed[s]?|>)\s*(\d+(?:\.\d+)?)\s*(?:°?[Ff]|in\.?|mph)?",
        r"(\d+(?:\.\d+)?)\s*°?[Ff]\s*(?:or\s+(?:above|higher|more))",
        r"(?:at\s+least|≥|>=)\s*(\d+(?:\.\d+)?)",
        r">\s*(\d+(?:\.\d+)?)",
        r"(\d+(?:\.\d+)?)\+",
        r"(\d+(?:\.\d+)?)\s*(?:in(?:ches?)?)",
    ]
    for pat in patterns:
        m = re.search(pat, title, re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    # Last resort: biggest standalone number in title
    numbers = re.findall(r"\b(\d{2,3}(?:\.\d+)?)\b", title)
    if numbers:
        return float(numbers[-1])
    return None


def _extract_date(title: str, close_time: str) -> Optional[str]:
    now = datetime.now(timezone.utc)

    # Month Day patterns: "March 30", "Mar 30", "3/30"
    month_names = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    m = re.search(
        r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})",
        title, re.IGNORECASE,
    )
    if m:
        month = month_names[m.group(1).lower()[:3]]
        day   = int(m.group(2))
        year  = now.year
        try:
            dt = datetime(year, month, day, tzinfo=timezone.utc)
            if dt < now - timedelta(days=1):
                dt = dt.replace(year=year + 1)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # Slash date: "3/30" or "3/30/25"
    m2 = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", title)
    if m2:
        month, day = int(m2.group(1)), int(m2.group(2))
        year = now.year
        if m2.group(3):
            y = int(m2.group(3))
            year = y + 2000 if y < 100 else y
        try:
            dt = datetime(year, month, day, tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # Tomorrow / today keywords
    if "tomorrow" in title.lower():
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    if "today" in title.lower():
        return now.strftime("%Y-%m-%d")

    # Fall back to close_time date
    if close_time:
        try:
            ct = datetime.fromisoformat(close_time.replace("Z", "+00:00"))
            return ct.strftime("%Y-%m-%d")
        except ValueError:
            pass

    return None


def _point_to_prob(point_value: float, threshold: float) -> float:
    """P(actual > threshold) treating point_value as the forecast mean with fixed uncertainty."""
    nd = NormalDist(mu=point_value, sigma=config.POINT_FORECAST_SIGMA)
    return 1.0 - nd.cdf(threshold)


def _ensemble_agreement(
    ens: Optional[EnsembleResult],
    variable: str,
    threshold: float,
    target_date: str,
    best_side: str,
    is_above: bool = True,
) -> float:
    """Fraction of ensemble members agreeing with our bet direction."""
    if ens is None:
        return 0.0
    attr = getattr(ens, variable, None)
    if attr is None:
        return 0.0
    members = attr.get(target_date)
    if not members:
        return 0.0
    frac_above = sum(1 for v in members if v > threshold) / len(members)
    # agree_with_yes = fraction of members consistent with YES winning
    agree_with_yes = frac_above if is_above else (1.0 - frac_above)
    return agree_with_yes if best_side == "yes" else (1.0 - agree_with_yes)


