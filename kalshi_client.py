"""Kalshi API client — weather market focused."""
from __future__ import annotations

from typing import Any
import json
import base64
from pathlib import Path
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.backends import default_backend

from pykalshi import KalshiClient as _PyKalshi, MarketStatus, Action, Side
from loguru import logger
import httpx

import config


# All series to scan: daily + any hourly series not already in WEATHER_SERIES
WEATHER_SERIES: list[str] = list(
    dict.fromkeys(
        list(config.WEATHER_SERIES.keys()) +
        list(config.HOURLY_WEATHER_SERIES.keys())
    )
)


class KalshiClient:

    def __init__(self) -> None:
        self._client = _PyKalshi(
            api_key_id=config.KALSHI_API_KEY_ID,
            private_key_path=str(config.KALSHI_PRIVATE_KEY_PATH.resolve()),
        )
        logger.info("KalshiClient initialised")

    # ------------------------------------------------------------------
    # Market fetching
    # ------------------------------------------------------------------

    def get_weather_markets(self) -> list[dict[str, Any]]:
        seen: set[str] = set()
        result: list[dict[str, Any]] = []

        for series in WEATHER_SERIES:
            try:
                markets = self._client.get_markets(
                    status=MarketStatus.OPEN,
                    series_ticker=series,
                    fetch_all=True,
                )
                count_before = len(result)
                for m in markets:
                    d = self._to_dict(m, series)
                    if d["ticker"] and d["ticker"] not in seen:
                        result.append(d)
                        seen.add(d["ticker"])
                added = len(result) - count_before
                if added > 0:
                    logger.info(f"  Series {series}: {added} markets")
                else:
                    logger.warning(f"  Series {series}: 0 markets (series may not exist or have no open contracts)")
            except Exception as e:
                logger.warning(f"  Series {series}: fetch error — {e}")

        logger.info(f"Fetched {len(result)} weather markets")
        return result

    # ------------------------------------------------------------------
    # Portfolio
    # ------------------------------------------------------------------

    def get_balance_cents(self) -> int:
        try:
            bal = self._client.portfolio.get_balance()
            balance_value = getattr(bal, "balance", 0) or 0
            # DEBUG: Print raw value to see what API returns
            logger.info(f"DEBUG: Raw balance from API: {balance_value} (type: {type(balance_value).__name__})")
            # Kalshi API returns balance as integer in cents
            # Don't multiply by 100 if it's already in cents
            cents = int(balance_value)
            logger.info(f"DEBUG: Converted to cents: {cents} → ${cents/100:.2f}")
            return cents
        except Exception as e:
            logger.error(f"Balance fetch failed: {e}")
            return 0

    def get_open_positions(self) -> list[dict[str, Any]]:
        try:
            positions = self._client.portfolio.get_positions()
            return [
                {
                    "ticker":   getattr(p, "ticker", ""),
                    "position": getattr(p, "position", 0) or 0,
                }
                for p in positions
            ]
        except Exception as e:
            logger.error(f"Positions fetch failed: {e}")
            return []

    def get_market_result(self, ticker: str) -> str | None:
        """Return 'yes' or 'no' if the market has settled/finalized, else None."""
        try:
            market = self._client.get_market(ticker)
            if market.status in (
                MarketStatus.SETTLED,
                MarketStatus.FINALIZED,
                MarketStatus.DETERMINED,
            ):
                result = market.result
                if result in ("yes", "no"):
                    return result
            return None
        except Exception as e:
            logger.warning(f"get_market_result({ticker}): {e}")
            return None

    # ------------------------------------------------------------------
    # Orders
    # ------------------------------------------------------------------

    def create_order(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Place order using V2 API with correct endpoint and format."""
        try:
            # Convert side: "yes"/"no" to V2 format "bid"/"ask"
            # "bid" = buy YES, "ask" = sell YES (buy NO)
            v2_side = "bid" if payload["side"] == "yes" else "ask"

            # Convert price from cents to dollars as string with exactly 2 decimal places
            price_cents = payload.get("yes_price", payload.get("no_price", 0))
            if price_cents <= 0 or price_cents > 10000:
                logger.error(f"Invalid price in payload: {price_cents} cents")
                return None
            price_dollars = f"{price_cents / 100.0:.2f}"

            # Build V2 order request with correct format
            order_body = {
                "ticker": payload["ticker"],
                "side": v2_side,
                "count": str(payload["count"]) + ".00",
                "price": price_dollars,
                "time_in_force": "good_till_canceled",
                "self_trade_prevention_type": "taker_at_cross",
            }

            body_json = json.dumps(order_body, separators=(',', ':'), sort_keys=True)

            # Generate V2 signature: timestamp + method + full_path
            import time
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding

            timestamp_ms = str(int(time.time() * 1000))
            # IMPORTANT: Full path including /trade-api/v2 and /events
            full_path = "/trade-api/v2/portfolio/events/orders"
            message = f"{timestamp_ms}POST{full_path}"

            # RSA-PSS with SHA256 signature
            signature_bytes = self._client.private_key.sign(
                message.encode(),
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=32
                ),
                hashes.SHA256()
            )
            signature = base64.b64encode(signature_bytes).decode()

            # Build headers with correct V2 names
            headers = {
                "KALSHI-ACCESS-KEY": self._client.api_key_id,
                "KALSHI-ACCESS-SIGNATURE": signature,
                "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
                "Content-Type": "application/json",
            }

            with httpx.Client() as client:
                resp = client.post(
                    "https://external-api.kalshi.com/trade-api/v2/portfolio/events/orders",
                    content=body_json,
                    headers=headers,
                    timeout=10.0,
                )

                if resp.status_code == 201:
                    data = resp.json()
                    order_id = data.get("order_id", "")
                    logger.info(f"Order {payload['ticker']} placed: status={resp.status_code} order_id={order_id}")

                    if not order_id:
                        logger.warning(f"Order {payload['ticker']}: status 201 but no order_id in response: {data}")
                        return None

                    # CRITICAL: Verify the order actually exists on Kalshi before returning success
                    # Some API responses return 201 with an order_id but the order doesn't actually exist
                    import time
                    time.sleep(0.5)  # brief delay to ensure order is indexed
                    try:
                        order = self._client.portfolio.get_order(order_id)
                        if order and getattr(order, "order_id", None) == order_id:
                            logger.info(f"Order verification passed for {payload['ticker']}: order {order_id} exists on Kalshi")
                            return {"order": {"order_id": order_id}}
                        else:
                            logger.error(f"Order verification FAILED for {payload['ticker']}: API returned 201 with order_id={order_id} but order doesn't exist on Kalshi")
                            return None
                    except Exception as e:
                        logger.error(f"Order verification error for {payload['ticker']} (order_id={order_id}): {e}")
                        return None

                logger.error(f"V2 API {resp.status_code}: {resp.text}")
                return None

        except Exception as e:
            logger.error(f"Order placement failed: {e}")
            return None

    def cancel_order(self, order_id: str) -> None:
        try:
            self._client.portfolio.cancel_order(order_id)
        except Exception as e:
            logger.warning(f"Cancel order {order_id} failed: {e}")

    def cash_out_position(self, ticker: str, contracts: int) -> bool:
        """
        Close/exit a position by cashing out at market price.
        This is equivalent to the "Cash out" button in Kalshi mobile app.

        Returns True if successful, False otherwise.
        """
        try:
            # Standard Kalshi V2 API endpoint for position cash-out
            import time
            timestamp_ms = str(int(time.time() * 1000))
            full_path = "/trade-api/v2/portfolio/events/cash-out"
            message = f"{timestamp_ms}POST{full_path}"

            signature_bytes = self._client.private_key.sign(
                message.encode(),
                padding.PSS(
                    mgf=padding.MGF1(hashes.SHA256()),
                    salt_length=32
                ),
                hashes.SHA256()
            )
            signature = base64.b64encode(signature_bytes).decode()

            headers = {
                "KALSHI-ACCESS-KEY": self._client.api_key_id,
                "KALSHI-ACCESS-SIGNATURE": signature,
                "KALSHI-ACCESS-TIMESTAMP": timestamp_ms,
                "Content-Type": "application/json",
            }

            body = {
                "ticker": ticker,
                "count": contracts,
            }
            body_json = json.dumps(body, separators=(',', ':'), sort_keys=True)

            with httpx.Client() as client:
                resp = client.post(
                    "https://external-api.kalshi.com/trade-api/v2/portfolio/events/cash-out",
                    content=body_json,
                    headers=headers,
                    timeout=10.0,
                )

                if resp.status_code in (200, 201):
                    logger.info(f"Position {ticker} cashed out: {contracts} contracts")
                    return True
                else:
                    logger.error(f"Cash-out failed {resp.status_code}: {resp.text}")
                    return False

        except Exception as e:
            logger.error(f"Cash-out position {ticker} failed: {e}")
            return False

    def close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _to_dict(self, m: Any, series_ticker: str) -> dict[str, Any]:
        data = m.data if hasattr(m, "data") else m
        d = data.__dict__ if hasattr(data, "__dict__") else {}

        yes_ask = self._cents(d.get("yes_ask_dollars"))
        yes_bid = self._cents(d.get("yes_bid_dollars"))
        no_ask  = self._cents(d.get("no_ask_dollars"))
        no_bid  = self._cents(d.get("no_bid_dollars"))

        # Estimate yes/no volume from open interest split (not always available)
        open_interest = int(d.get("open_interest", 0) or 0)
        volume        = int(d.get("volume", 0) or 0)

        return {
            "ticker":        getattr(m, "ticker", "") or "",
            "title":         getattr(m, "title", "") or "",
            "subtitle":      getattr(m, "subtitle", "") or "",
            "series_ticker": series_ticker,
            "yes_ask":       yes_ask,
            "yes_bid":       yes_bid,
            "no_ask":        no_ask,
            "no_bid":        no_bid,
            "close_time":    str(getattr(m, "close_time", "") or ""),
            "volume":        volume,
            "open_interest": open_interest,
            # yes_volume / no_volume not always in API — estimate symmetrically if missing
            "yes_volume":    d.get("yes_volume", volume // 2) or volume // 2,
            "no_volume":     d.get("no_volume", volume // 2) or volume // 2,
        }

    @staticmethod
    def _cents(val: Any) -> int:
        if val is None:
            return 0
        try:
            return max(0, min(99, round(float(val) * 100)))
        except (TypeError, ValueError):
            return 0


class MockKalshiClient:
    """Dry-run client for testing without API credentials."""

    def __init__(self) -> None:
        self._balance = 50_000  # $500 paper bankroll
        self._order_counter = 0
        logger.info("MockKalshiClient (DRY RUN) initialised — $500 paper bankroll")

    def get_weather_markets(self) -> list[dict]:
        # Return empty list; real testing should mock specific markets
        return []

    def get_balance_cents(self) -> int:
        return self._balance

    def get_open_positions(self) -> list[dict]:
        return []

    def create_order(self, payload: dict) -> dict:
        self._order_counter += 1
        fake_id = f"dry-run-{self._order_counter:04d}"
        cost = payload.get("count", 1) * (
            payload.get("yes_price") or payload.get("no_price") or 50
        )
        self._balance -= cost
        return {"order": {"order_id": fake_id}}

    def get_market_result(self, ticker: str) -> str | None:
        return None

    def cancel_order(self, order_id: str) -> None:
        pass

    def close(self) -> None:
        pass
