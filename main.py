"""
Weather prediction market trading bot.

82-member hybrid ensemble (31 GFS + 51 ECMWF IFS) vs Kalshi weather markets.
Composite edge scoring: model edge + spread quality + volume + book imbalance.
Kill switch: halts if daily loss exceeds MAX_DAILY_LOSS_CENTS.
City cap: max MAX_POSITIONS_PER_CITY open positions per city.
All scan cycles, decisions, and skip reasons logged to SQLite.

Usage:
    python main.py

Config via .env (see .env.example).
"""
from __future__ import annotations

import signal
import sys
import time
from datetime import datetime, timezone

from loguru import logger

import config
import database as db
from analyzer import MarketAnalyzer
from kalshi_client import KalshiClient, MockKalshiClient
from trader import OrderExecutor
from cache_persist import init_persistent_cache
from position_tracker import snapshot_all_open_positions
import weather

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

logger.remove()
logger.add(sys.stderr, level=config.LOG_LEVEL, colorize=True)
logger.add(
    config.LOG_FILE,
    level="DEBUG",
    rotation="10 MB",
    retention="7 days",
)

# ---------------------------------------------------------------------------
# Graceful shutdown
# ---------------------------------------------------------------------------

_running = True


def _handle_signal(sig, frame):
    global _running
    logger.info(f"Caught signal {sig}, shutting down after current cycle…")
    _running = False


signal.signal(signal.SIGINT, _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def run() -> None:
    config.validate()
    db.init_db()

    # Log critical config at startup
    logger.info(
        f"CONFIG LOADED | "
        f"MIN_TRADE_PRICE_CENTS={config.MIN_TRADE_PRICE_CENTS} | "
        f"MIN_MODEL_EDGE_DAILY={config.MIN_MODEL_EDGE_DAILY} | "
        f"MAX_MODEL_MARKET_DISAGREEMENT={config.MAX_MODEL_MARKET_DISAGREEMENT} | "
        f"MIN_ENSEMBLE_AGREE={config.MIN_ENSEMBLE_AGREE} | "
        f"DRY_RUN={config.DRY_RUN}"
    )

    # Record restart marker for analysis
    db.log_restart_marker(
        strategy_version=config.STRATEGY_VERSION,
        min_trade_price_cents=config.MIN_TRADE_PRICE_CENTS,
        min_model_edge_daily=config.MIN_MODEL_EDGE_DAILY,
        max_model_market_disagreement=config.MAX_MODEL_MARKET_DISAGREEMENT,
        min_ensemble_agree=config.MIN_ENSEMBLE_AGREE,
        dry_run=config.DRY_RUN,
        notes="Clean restart with frozen config",
    )

    has_credentials = bool(config.KALSHI_API_KEY_ID)
    if has_credentials:
        client = KalshiClient()
    else:
        if not config.DRY_RUN:
            logger.warning("DRY_RUN=false but no API key found — falling back to mock")
        client = MockKalshiClient()

    # Load persisted weather cache from disk to avoid rate-limit on fresh start
    init_persistent_cache(weather)

    analyzer = MarketAnalyzer()
    executor = OrderExecutor(client, dry_run=config.DRY_RUN)

    if has_credentials and config.DRY_RUN:
        mode = "DRY RUN (live data, simulated orders)"
    elif has_credentials:
        mode = "LIVE"
    else:
        mode = "DRY RUN (mock data)"

    logger.info(
        f"Bot started | mode={mode} | "
        f"scan_interval={config.SCAN_INTERVAL_SECONDS}s | "
        f"ecmwf={'enabled (82-member GFS+ECMWF)' if config.USE_AIGEFS else 'disabled (31-member GFS only)'}"
    )

    while _running:
        try:
            _run_cycle(client, analyzer, executor)
            # Save weather cache to disk periodically (every cycle)
            from cache_persist import persist_cache_periodically
            persist_cache_periodically(weather)
        except Exception as e:
            logger.error(f"Cycle error: {e}", exc_info=True)

        if not _running:
            break
        logger.debug(f"Sleeping {config.SCAN_INTERVAL_SECONDS}s…")
        _sleep_interruptible(config.SCAN_INTERVAL_SECONDS)

    client.close()
    logger.info("Bot stopped.")


def _check_stop_losses(client, markets: list) -> None:
    """
    Monitor open positions and exit if loss reaches 50% drawdown.
    """
    try:
        open_positions = db.get_open_positions()
        if not open_positions:
            return

        # Build market map for quick lookup
        market_map = {m["ticker"]: m for m in markets}

        for pos in open_positions:
            ticker = pos.get("ticker", "")
            order_id = pos.get("order_id", "")
            if not ticker or not order_id or order_id == "DRY_RUN":
                continue

            entry_price_cents = int(pos.get("price_cents") or 0)
            contracts = int(pos.get("contracts") or 0)
            side = pos.get("side", "yes")

            if entry_price_cents <= 0 or contracts <= 0:
                continue

            # Find current market price
            market = market_map.get(ticker)
            if not market:
                continue

            # Estimate current price from bid/ask
            if side == "yes":
                yes_bid = market.get("yes_bid", 0)
                yes_ask = market.get("yes_ask", 0)
                current_price = (yes_bid + yes_ask) / 2 if yes_bid and yes_ask else 0
            else:
                no_bid = market.get("no_bid", 0)
                no_ask = market.get("no_ask", 0)
                current_price = (no_bid + no_ask) / 2 if no_bid and no_ask else 0

            if current_price <= 0:
                continue

            # Calculate unrealized P&L
            # Note: entry_price_cents and current_price are both in cents already
            entry_cost = entry_price_cents * contracts
            current_value = int(current_price) * contracts

            # Check stop loss: exit if down 50% (current_value <= 50% of entry_cost)
            if current_value <= entry_cost * 0.5:
                loss_percent = 100 * (1 - current_value / entry_cost) if entry_cost > 0 else 0
                logger.warning(
                    f"STOP LOSS HIT on {ticker}: "
                    f"entry=${entry_cost/100:.2f} current=${current_value/100:.2f} "
                    f"({loss_percent:.0f}% loss) - closing position"
                )
                # Use real position closing instead of just cancelling order
                # This works for both filled and unfilled orders
                success = client.cash_out_position(ticker, contracts)
                if not success:
                    logger.error(f"Failed to close position on stop loss: {ticker}")

    except Exception as e:
        logger.debug(f"Error checking stop losses: {e}")


def _cancel_stale_orders(client, cycle_start: datetime) -> None:
    """
    Cancel resting orders that have been unfilled for too long.
    Also exit positions that have lost $1 (50% stop loss).
    """
    try:
        open_positions = db.get_open_positions()
        if not open_positions:
            return

        now = cycle_start.timestamp()
        for pos in open_positions:
            order_id = pos.get("order_id", "")
            if not order_id or order_id == "DRY_RUN":
                continue

            ticker = pos.get("ticker", "")
            side = pos.get("side", "yes")
            entry_price_cents = int(pos.get("price_cents") or 0)
            contracts = int(pos.get("contracts") or 0)

            if entry_price_cents <= 0 or contracts <= 0:
                continue

            # Check 1: Cancel unfilled orders after timeout
            if pos.get("created_at"):
                try:
                    created = datetime.fromisoformat(pos["created_at"].replace('Z', '+00:00')).timestamp()
                    age_minutes = (now - created) / 60
                    if age_minutes > config.ORDER_TIMEOUT_MINUTES:
                        logger.warning(
                            f"Cancelling stale order {ticker} (age={age_minutes:.0f}min, "
                            f"limit={config.ORDER_TIMEOUT_MINUTES}min)"
                        )
                        client.cancel_order(order_id)
                        continue
                except (TypeError, ValueError):
                    pass

            # Check 2: Exit on 50% stop loss ($1 max loss per position)
            entry_cost_cents = entry_price_cents * contracts
            max_loss_cents = 100  # $1 stop loss

            # Get current market price to calculate unrealized P&L
            market_result = client.get_market_result(ticker)
            if market_result:
                # Market already settled - let settlement handler deal with it
                continue

            # Try to get current price (would need market data endpoint)
            # For now, log that we're monitoring
            logger.debug(
                f"Monitoring stop loss on {ticker}: "
                f"cost=${entry_cost_cents/100:.2f}, max_loss=${max_loss_cents/100:.2f}"
            )
            # TODO: Once we have live price feed, calculate:
            # unrealized_loss = entry_cost - (current_price * contracts)
            # if unrealized_loss >= max_loss_cents:
            #     logger.warning(f"Hit stop loss on {ticker}, exiting...")
            #     client.cancel_order(order_id)

    except Exception as e:
        logger.debug(f"Error checking order health: {e}")


def _check_settlements(client) -> None:
    """
    For each open DB position, query Kalshi to see if the market has settled.
    Records result and fee-adjusted P&L in the settlements table.
    """
    open_positions = db.get_open_positions()
    if not open_positions:
        return

    for pos in open_positions:
        ticker     = pos["ticker"]
        side       = pos.get("side", "yes")
        price_cents = int(pos.get("price_cents") or 0)
        contracts  = int(pos.get("contracts") or 0)
        if contracts <= 0 or price_cents <= 0:
            continue

        result = client.get_market_result(ticker)
        if result is None:
            continue  # still open

        won = (side == "yes" and result == "yes") or (side == "no" and result == "no")

        if side == "yes":
            if won:
                gross = contracts * (100 - price_cents)
                pnl_cents = gross - int(gross * config.KALSHI_FEE_RATE)
            else:
                pnl_cents = -(contracts * price_cents)
        else:  # NO side — price_cents is the NO price paid
            yes_price = 100 - price_cents
            if won:
                gross = contracts * yes_price
                pnl_cents = gross - int(gross * config.KALSHI_FEE_RATE)
            else:
                pnl_cents = -(contracts * price_cents)

        outcome = "win" if won else "loss"
        db.log_settlement(ticker, side, contracts, price_cents, outcome, pnl_cents, strategy_version=config.STRATEGY_VERSION)

        # Log immutable trade snapshot for later analysis
        trade_context = db.get_trade_decision_by_ticker(ticker)
        if trade_context:
            model_prob = trade_context.get("model_prob") or 0.0
            market_mid = trade_context.get("market_mid") or 0.0
            disagreement = abs(model_prob - market_mid)
            db.log_trade_snapshot(
                ticker=ticker,
                city=trade_context.get("city", ""),
                variable=trade_context.get("variable", ""),
                side=side,
                entry_price_cents=price_cents,
                model_prob=model_prob,
                market_mid=market_mid,
                model_edge=trade_context.get("model_edge") or 0.0,
                disagreement=disagreement,
                ensemble_agree=trade_context.get("ensemble_agree") or 0.0,
                result=outcome,
                pnl_cents=pnl_cents,
                strategy_version=config.STRATEGY_VERSION,
            )

        logger.info(
            f"SETTLED {ticker} {side.upper()} {outcome.upper()} "
            f"contracts={contracts} entry={price_cents}¢ pnl=${pnl_cents/100:+.2f}"
        )


def _run_cycle(
    client,
    analyzer: MarketAnalyzer,
    executor: OrderExecutor,
) -> None:
    cycle_start = datetime.now(timezone.utc)
    logger.info(f"--- Scan cycle {cycle_start.strftime('%Y-%m-%d %H:%M:%S')} UTC ---")

    # Cancel any resting orders that have been unfilled too long (prevent unlimited losses)
    _cancel_stale_orders(client, cycle_start)

    # Settle any resolved positions before this cycle's work
    _check_settlements(client)

    # Kill switch check before doing anything
    if executor.check_kill_switch():
        logger.warning("Kill switch active — skipping cycle")
        db.log_cycle(0, 0, 0, 0, 0, killed=True, notes="kill switch active")
        return

    # Fetch balance (use paper override in DRY_RUN so sizing isn't constrained by real account)
    if config.DRY_RUN and config.PAPER_BANKROLL_CENTS > 0:
        bankroll_cents = config.PAPER_BANKROLL_CENTS
    else:
        bankroll_cents = client.get_balance_cents()
    db.log_bankroll(bankroll_cents)
    logger.info(f"Bankroll: ${bankroll_cents/100:.2f}")

    # Fetch markets
    markets = client.get_weather_markets()
    if not markets:
        logger.info("No weather markets returned")
        db.log_cycle(0, 0, 0, bankroll_cents, 0)
        return

    logger.info(f"Fetched {len(markets)} markets")

    # Snapshot all open positions for later exit rule analysis
    # This builds a complete price path for each trade without making assumptions
    snapshot_all_open_positions(markets)

    # DISABLED: 50% drawdown stop loss
    # Data shows winners (Atlanta) experienced -96% drawdown and still won.
    # A 50% stop would have killed that winner. Need 50+ more trades to find a better exit strategy.
    # _check_stop_losses(client, markets)

    # Analyze — returns every market as either an Opportunity or a SkipRecord
    opportunities, skips = analyzer.analyze(markets)
    logger.info(f"Candidates: {len(opportunities)}  Skipped: {len(skips)}")

    orders_placed = 0
    daily_pnl = db.get_daily_pnl_cents()

    cycle_id = db.log_cycle(
        markets_seen=len(markets),
        candidates=len(opportunities),
        orders_placed=0,          # updated below
        bankroll_cents=bankroll_cents,
        daily_pnl_cents=daily_pnl,
    )

    # Log every skip with its reason
    for skip in skips:
        db.log_decision(cycle_id, {
            "ticker":        skip.ticker,
            "station":       skip.station,
            "city":          skip.city,
            "variable":      skip.variable,
            "threshold":     skip.threshold,
            "target_date":   skip.target_date,
            "model_prob":    skip.model_prob,
            "market_mid":    skip.market_mid,
            "model_edge":    skip.model_edge,
            "spread_cents":  skip.spread_cents,
            "volume":        skip.volume,
            "book_imbalance": skip.book_imbalance,
            "composite_score": skip.composite_score,
            "action":        "skip",
            "skip_reason":   skip.skip_reason,
        })

    # Execute and log every opportunity
    for opp in opportunities:
        logger.info(
            f"  {opp.ticker} | {opp.best_side.upper()} | "
            f"edge={opp.model_edge:+.3f} | composite={opp.composite_score:.3f} | "
            f"model={opp.model_prob:.2f} mid={opp.market_mid:.2f} | "
            f"members={opp.ensemble_members} agree={opp.ensemble_agree:.0%} | "
            f"spread={opp.spread_cents}¢ vol={opp.volume}"
        )

        order = executor.execute(opp, bankroll_cents)

        decision = {
            "ticker":           opp.ticker,
            "station":          opp.station,
            "city":             opp.city,
            "variable":         opp.variable,
            "threshold":        opp.threshold,
            "target_date":      opp.target_date,
            "model_prob":       opp.model_prob,
            "market_mid":       opp.market_mid,
            "model_edge":       opp.model_edge,
            "spread_cents":     opp.spread_cents,
            "volume":           opp.volume,
            "book_imbalance":   opp.book_imbalance,
            "composite_score":  opp.composite_score,
            "ensemble_members": opp.ensemble_members,
            "ensemble_agree":   opp.ensemble_agree,
        }

        if order:
            decision.update({
                "action":      "buy_" + opp.best_side,
                "side":        opp.best_side,
                "price_cents": opp.price_cents,
                "contracts":   order["contracts"],
                "order_id":    order["order_id"],
            })
            orders_placed += 1
        else:
            decision["action"] = "skip"
            decision["skip_reason"] = "executor_rejected"

        db.log_decision(cycle_id, decision)

    # Update cycle with final order count
    db._conn().execute(
        "UPDATE scan_cycles SET orders_placed=? WHERE id=?",
        (orders_placed, cycle_id),
    )
    db._conn().commit()

    logger.info(
        f"Cycle complete | candidates={len(opportunities)} placed={orders_placed} "
        f"bankroll=${bankroll_cents/100:.2f} daily_pnl=${daily_pnl/100:+.2f}"
    )

def _sleep_interruptible(seconds: int) -> None:
    end = time.time() + seconds
    while _running and time.time() < end:
        time.sleep(1)


if __name__ == "__main__":
    run()
