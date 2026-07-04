"""
Order execution:
  - Fractional Kelly sizing
  - Kill switch (max daily loss)
  - Per-city exposure cap (max 2 open positions per city)
  - Max total deployed capital
  - Dedup (one open order per ticker per day)
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from loguru import logger

import config
import database as db
from analyzer import Opportunity


class OrderExecutor:

    def __init__(self, kalshi_client, dry_run: bool = True) -> None:
        self._client = kalshi_client
        self._dry_run = dry_run
        self._today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self._killed = False
        # Restore from DB so restarts don't re-trade today's markets
        self._ordered_today: set[str] = db.get_todays_traded_tickers(self._today_date)
        self._city_count_today: dict[str, int] = db.get_todays_city_counts(self._today_date)
        logger.info(
            f"OrderExecutor init: {len(self._ordered_today)} tickers already ordered today, "
            f"city counts: {dict(self._city_count_today)}"
        )

    # ------------------------------------------------------------------
    # Kill switch
    # ------------------------------------------------------------------

    def check_kill_switch(self) -> bool:
        """Return True if daily loss limit has been breached and trading should halt."""
        if self._killed:
            return True
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        daily_loss = -db.get_daily_pnl_cents(today)   # positive = loss
        if daily_loss >= config.MAX_DAILY_LOSS_CENTS:
            logger.warning(
                f"KILL SWITCH: daily loss {daily_loss/100:.2f} >= "
                f"limit {config.MAX_DAILY_LOSS_CENTS/100:.2f}. Halting for today."
            )
            self._killed = True
        return self._killed

    def reset_daily_state(self) -> None:
        """Call at the start of each UTC day."""
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self._today_date:
            self._today_date = today
            self._ordered_today = db.get_todays_traded_tickers(today)
            self._city_count_today = db.get_todays_city_counts(today)
            self._killed = False

    # ------------------------------------------------------------------
    # Execution
    # ------------------------------------------------------------------

    def execute(
        self,
        opp: Opportunity,
        bankroll_cents: int,
    ) -> Optional[dict]:
        """
        Size and place an order for the opportunity.
        Returns order dict on success, None on skip/error.
        """
        self.reset_daily_state()

        # Kill switch
        if self.check_kill_switch():
            return None

        # Dedup
        if opp.ticker in self._ordered_today:
            logger.debug(f"SKIP {opp.ticker}: already ordered today")
            return None

        # Per-city cap
        city_count = self._city_count_today.get(opp.city, 0)
        if city_count >= config.MAX_POSITIONS_PER_CITY:
            logger.debug(f"SKIP {opp.ticker}: city cap reached for {opp.city} ({city_count}/{config.MAX_POSITIONS_PER_CITY})")
            return None

        # Total deployed cap
        if config.MAX_TOTAL_DEPLOYED_CENTS > 0:
            deployed = db.get_total_deployed_cents()
            if deployed >= config.MAX_TOTAL_DEPLOYED_CENTS:
                logger.debug(f"SKIP {opp.ticker}: total deployed cap reached (${deployed/100:.2f} >= ${config.MAX_TOTAL_DEPLOYED_CENTS/100:.2f})")
                return None

        # Kelly sizing
        contracts = self._kelly_size(opp, bankroll_cents)
        if contracts <= 0:
            logger.debug(f"SKIP {opp.ticker}: Kelly size = 0")
            return None

        # Cap by MAX_POSITION_VALUE
        cost_cents = contracts * opp.price_cents
        if cost_cents > config.MAX_POSITION_VALUE_CENTS:
            contracts = config.MAX_POSITION_VALUE_CENTS // opp.price_cents
            if contracts <= 0:
                return None
            cost_cents = contracts * opp.price_cents

        # Place order
        result = self._place_order(opp, contracts)
        if result is None and not self._dry_run:
            return None

        # Extract order_id from response dict
        order_id = ""
        if isinstance(result, dict):
            order_id = result.get("order", {}).get("order_id", "")

        self._ordered_today.add(opp.ticker)
        self._city_count_today[opp.city] = city_count + 1

        result = {
            "ticker":    opp.ticker,
            "side":      opp.best_side,
            "contracts": contracts,
            "price":     opp.price_cents,
            "cost":      cost_cents,
            "order_id":  order_id or "DRY_RUN",
            "dry_run":   self._dry_run,
        }
        directional_edge = abs(opp.model_edge)
        logger.info(
            f"{'[DRY RUN] ' if self._dry_run else ''}ORDER {opp.ticker} "
            f"{opp.best_side.upper()} {contracts}@{opp.price_cents}¢ "
            f"composite={opp.composite_score:.3f} edge=+{directional_edge:.3f} "
            f"members={opp.ensemble_members} agree={opp.ensemble_agree:.0%}"
        )
        return result

    # ------------------------------------------------------------------
    # Kelly formula
    # ------------------------------------------------------------------

    def _kelly_size(self, opp: Opportunity, bankroll_cents: int) -> int:
        """
        Fractional Kelly sizing.
        f = (p*b - q) / b  where b = (1-price)/price (decimal odds)
        Kelly fraction automatically scales with bankroll (fetched fresh each cycle).
        """
        p = opp.model_prob
        q = 1 - p
        price = opp.price_cents / 100

        if opp.best_side == "no":
            # Buying NO at no_price means we win if prob < threshold
            p = 1 - opp.model_prob
            q = opp.model_prob
            price = opp.price_cents / 100

        if price <= 0 or price >= 1:
            return 0

        b = (1 - price) * (1 - config.KALSHI_FEE_RATE) / price  # net odds per dollar bet (after 7% taker fee)
        f = (p * b - q) / b      # Kelly fraction of bankroll

        if f <= 0:
            return 0

        f = min(f * config.KELLY_FRACTION, config.MAX_KELLY_CAP)
        bet_cents = int(bankroll_cents * f)
        contracts = bet_cents // opp.price_cents

        logger.debug(
            f"Kelly sizing {opp.ticker}: bankroll=${bankroll_cents/100:.2f} "
            f"kelly_f={f:.3f} bet=${bet_cents/100:.2f} "
            f"price={opp.price_cents}¢ → {contracts} contracts"
        )
        return max(0, contracts)

    # ------------------------------------------------------------------
    # Order placement
    # ------------------------------------------------------------------

    def _place_order(self, opp: Opportunity, contracts: int) -> Optional[str]:
        if self._dry_run:
            return "DRY_RUN"

        action = "buy"
        side   = opp.best_side
        price_field = "yes_price" if side == "yes" else "no_price"
        payload = {
            "ticker":      opp.ticker,
            "action":      action,
            "side":        side,
            "count":       contracts,
            price_field:   opp.price_cents,
        }
        try:
            resp = self._client.create_order(payload)
            if resp is None:
                return None
            order_id = resp.get("order", {}).get("order_id", "")
            # Return full response dict, not just order_id string
            return {"order": {"order_id": order_id}} if order_id else None
        except Exception as e:
            logger.error(f"Order placement failed for {opp.ticker}: {e}")
            return None
