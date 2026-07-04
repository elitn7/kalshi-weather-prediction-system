"""
Position snapshot logging for backtesting exit rules.

Every scan cycle, captures the current bid/ask/mid for all open positions.
After 50+ trades, provides complete price paths for rigorous exit rule analysis.
"""
from __future__ import annotations

from datetime import datetime, timezone
from loguru import logger

import database as db
import weather


def snapshot_all_open_positions(markets: list[dict]) -> None:
    """
    For each open position, capture current market data and log a snapshot.

    Call this during each scan cycle after fetching markets.
    Logs entry model prob, current model prob, forecast, volume, time since entry.
    """
    open_positions = db.get_open_positions()
    if not open_positions:
        return

    # Build market map for quick lookup
    market_map = {m.get("ticker"): m for m in markets}
    now = datetime.now(timezone.utc)

    for pos in open_positions:
        ticker = pos.get("ticker", "")
        order_id = pos.get("order_id", "")

        if not ticker or not order_id or order_id == "DRY_RUN":
            continue

        side = pos.get("side", "yes").lower()
        entry_price_cents = int(pos.get("price_cents") or 0)
        entry_ts_str = pos.get("created_at") or pos.get("ts") or ""
        contracts = int(pos.get("contracts") or 1)
        entry_model_prob = float(pos.get("model_prob") or 0.5)
        market_mid = float(pos.get("market_mid") or 0.5)

        if entry_price_cents <= 0:
            continue

        # Find current market
        market = market_map.get(ticker)
        if not market:
            logger.debug(f"No market data for {ticker} during snapshot")
            continue

        # Extract bid/ask based on side
        if side == "yes":
            bid_cents = int((market.get("yes_bid") or 0) * 100)
            ask_cents = int((market.get("yes_ask") or 0) * 100)
        else:  # NO
            bid_cents = int((market.get("no_bid") or 0) * 100)
            ask_cents = int((market.get("no_ask") or 0) * 100)

        if bid_cents <= 0 or ask_cents <= 0:
            logger.debug(f"Invalid bid/ask for {ticker}: bid={bid_cents} ask={ask_cents}")
            continue

        # Calculate unrealized P&L
        mid_cents = (bid_cents + ask_cents) // 2
        if side == "yes":
            unrealized_pnl = (mid_cents - entry_price_cents) * contracts
        else:  # NO
            unrealized_pnl = (entry_price_cents - mid_cents) * contracts

        # Calculate time metrics
        try:
            entry_ts = datetime.fromisoformat(entry_ts_str.replace('Z', '+00:00'))
            seconds_since_entry = int((now - entry_ts).total_seconds())
        except (ValueError, TypeError):
            seconds_since_entry = 0

        try:
            expiration_str = market.get("expiration_ts", "")
            if expiration_str:
                expiration = datetime.fromisoformat(expiration_str.replace('Z', '+00:00'))
                hours_to_exp = (expiration - now).total_seconds() / 3600
            else:
                hours_to_exp = 0.0
        except (ValueError, TypeError):
            hours_to_exp = 0.0

        # Get current model prediction (re-run forecast if available)
        current_model_prob = entry_model_prob  # fallback to entry value
        forecast_temp = 0.0
        try:
            # Try to get current forecast for this market
            city = pos.get("city", "")
            variable = pos.get("variable", "")
            target_date = market.get("target_date", "")

            if city and variable and hasattr(weather, 'get_ensemble_forecast'):
                forecast = weather.get_ensemble_forecast(city, target_date)
                if forecast and variable in forecast:
                    current_model_prob = forecast[variable].get("prob", entry_model_prob)
                    forecast_temp = forecast[variable].get("value", 0.0)
        except Exception as e:
            logger.debug(f"Could not update model prob for {ticker}: {e}")

        # Edge metrics
        model_edge = float(pos.get("model_edge") or 0.0)
        disagreement = abs(entry_model_prob - market_mid)

        # Market volume and open interest
        volume = int(market.get("volume", 0) or 0)
        open_interest = int(market.get("open_interest", 0) or 0)

        # Log the snapshot
        try:
            db.log_position_snapshot(
                ticker=ticker,
                side=side,
                entry_price_cents=entry_price_cents,
                entry_ts=entry_ts_str,
                current_bid_cents=bid_cents,
                current_ask_cents=ask_cents,
                entry_model_prob=entry_model_prob,
                current_model_prob=current_model_prob,
                market_mid=market_mid,
                model_edge=model_edge,
                disagreement=disagreement,
                hours_to_expiration=hours_to_exp,
                seconds_since_entry=seconds_since_entry,
                unrealized_pnl_cents=unrealized_pnl,
                forecast_temp=forecast_temp,
                volume=volume,
                open_interest=open_interest,
                strategy="main",
            )
            logger.debug(
                f"Snapshot: {ticker} {side.upper()} "
                f"t={seconds_since_entry}s mid={mid_cents}¢ pnl=${unrealized_pnl/100:+.2f} "
                f"prob={entry_model_prob:.1%}→{current_model_prob:.1%}"
            )
        except Exception as e:
            logger.warning(f"Failed to log position snapshot for {ticker}: {e}")


def analyze_trade_path(ticker: str) -> dict:
    """
    After a trade settles, analyze its complete price path.
    Returns MFE, MAE, recovery patterns, etc.
    """
    snapshots = db.get_position_history(ticker)
    if not snapshots or len(snapshots) < 2:
        return {"ticker": ticker, "error": "insufficient_data"}

    # Extract timeline
    path = [
        {
            "ts": s.get("ts"),
            "price": s.get("current_mid_cents"),
            "pnl": s.get("unrealized_pnl_cents"),
        }
        for s in snapshots
    ]

    # Calculate statistics
    entry_pnl = path[0]["pnl"]
    final_pnl = path[-1]["pnl"]
    is_winner = final_pnl > 0

    # Maximum Favorable Excursion (best unrealized P&L during the trade)
    mfe = max(p["pnl"] for p in path) if path else 0

    # Maximum Adverse Excursion (worst unrealized P&L during the trade)
    mae = min(p["pnl"] for p in path) if path else 0

    # Recovery: if MAE was negative, did it recover?
    max_drawdown = mae - entry_pnl if entry_pnl > 0 else mae
    max_recovery = mfe - mae if mae < mfe else 0

    result = {
        "ticker": ticker,
        "is_winner": is_winner,
        "final_pnl_cents": final_pnl,
        "mfe_cents": mfe,  # Maximum Favorable Excursion
        "mae_cents": mae,  # Maximum Adverse Excursion
        "max_drawdown_cents": max_drawdown,
        "max_recovery_cents": max_recovery,
        "snapshots_count": len(snapshots),
    }

    return result
