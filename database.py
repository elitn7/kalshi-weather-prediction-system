"""SQLite persistence — logs every scan cycle, trade decision, and skip reason."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

import config

_local = threading.local()


def _conn() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        _local.conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL")
    return _local.conn


def init_db() -> None:
    c = _conn()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS scan_cycles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ts          TEXT NOT NULL,
            markets_seen INTEGER,
            candidates  INTEGER,
            orders_placed INTEGER,
            bankroll_cents INTEGER,
            daily_pnl_cents INTEGER,
            killed      INTEGER DEFAULT 0,
            notes       TEXT
        );

        CREATE TABLE IF NOT EXISTS trade_decisions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            cycle_id        INTEGER REFERENCES scan_cycles(id),
            ts              TEXT NOT NULL,
            ticker          TEXT NOT NULL,
            station         TEXT,
            city            TEXT,
            variable        TEXT,
            threshold       REAL,
            target_date     TEXT,
            model_prob      REAL,
            market_mid      REAL,
            model_edge      REAL,
            spread_cents    INTEGER,
            volume          INTEGER,
            book_imbalance  REAL,
            composite_score REAL,
            action          TEXT,  -- 'buy_yes' | 'buy_no' | 'skip'
            skip_reason     TEXT,
            side            TEXT,
            price_cents     INTEGER,
            contracts       INTEGER,
            order_id        TEXT,
            ensemble_members INTEGER,
            ensemble_agree  REAL,
            strategy        TEXT DEFAULT 'main'
        );

        CREATE TABLE IF NOT EXISTS settlements (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            ts              TEXT NOT NULL,
            ticker          TEXT NOT NULL,
            side            TEXT,
            contracts       INTEGER,
            entry_price     INTEGER,
            result          TEXT,
            pnl_cents       INTEGER,
            strategy_version TEXT
        );

        CREATE TABLE IF NOT EXISTS bankroll_snapshots (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            ts      TEXT NOT NULL,
            cents   INTEGER
        );

        CREATE TABLE IF NOT EXISTS restart_markers (
            id                              INTEGER PRIMARY KEY AUTOINCREMENT,
            ts                              TEXT NOT NULL,
            strategy_version                TEXT,
            min_trade_price_cents           INTEGER,
            min_model_edge_daily            REAL,
            max_model_market_disagreement   REAL,
            min_ensemble_agree              REAL,
            dry_run                         INTEGER,
            notes                           TEXT
        );

        CREATE TABLE IF NOT EXISTS trade_snapshots (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            settlement_ts       TEXT NOT NULL,
            ticker              TEXT NOT NULL,
            city                TEXT,
            variable            TEXT,
            side                TEXT,
            entry_price_cents   INTEGER,
            model_prob          REAL,
            market_mid          REAL,
            model_edge          REAL,
            disagreement        REAL,
            ensemble_agree      REAL,
            result              TEXT,
            pnl_cents           INTEGER,
            strategy_version    TEXT
        );

        CREATE TABLE IF NOT EXISTS position_snapshots (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            ts                      TEXT NOT NULL,
            ticker                  TEXT NOT NULL,
            side                    TEXT,
            entry_price_cents       INTEGER,
            entry_ts                TEXT,
            current_bid_cents       INTEGER,
            current_ask_cents       INTEGER,
            current_mid_cents       INTEGER,
            entry_model_prob        REAL,
            current_model_prob      REAL,
            market_mid              REAL,
            model_edge              REAL,
            disagreement            REAL,
            hours_to_expiration     REAL,
            seconds_since_entry     INTEGER,
            unrealized_pnl_cents    INTEGER,
            forecast_temp           REAL,
            volume                  INTEGER,
            open_interest           INTEGER,
            strategy                TEXT
        );
    """)
    c.commit()
    # Migration: add strategy column to trade_decisions
    try:
        c.execute("ALTER TABLE trade_decisions ADD COLUMN strategy TEXT DEFAULT 'main'")
        c.commit()
    except sqlite3.OperationalError:
        pass  # column already exists
    # Migration: add strategy_version to settlements
    try:
        c.execute("ALTER TABLE settlements ADD COLUMN strategy_version TEXT")
        c.commit()
    except sqlite3.OperationalError:
        pass  # column already exists
    # Migration: add restart_markers table
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS restart_markers (
            id                              INTEGER PRIMARY KEY AUTOINCREMENT,
            ts                              TEXT NOT NULL,
            strategy_version                TEXT,
            min_trade_price_cents           INTEGER,
            min_model_edge_daily            REAL,
            max_model_market_disagreement   REAL,
            min_ensemble_agree              REAL,
            dry_run                         INTEGER,
            notes                           TEXT
        )""")
        c.commit()
    except sqlite3.OperationalError:
        pass  # table already exists
    # Migration: add strategy_version to restart_markers if it doesn't have it
    try:
        c.execute("ALTER TABLE restart_markers ADD COLUMN strategy_version TEXT")
        c.commit()
    except sqlite3.OperationalError:
        pass  # column already exists
    # Migration: add trade_snapshots table
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS trade_snapshots (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            settlement_ts       TEXT NOT NULL,
            ticker              TEXT NOT NULL,
            city                TEXT,
            variable            TEXT,
            side                TEXT,
            entry_price_cents   INTEGER,
            model_prob          REAL,
            market_mid          REAL,
            model_edge          REAL,
            disagreement        REAL,
            ensemble_agree      REAL,
            result              TEXT,
            pnl_cents           INTEGER,
            strategy_version    TEXT
        )""")
        c.commit()
    except sqlite3.OperationalError:
        pass  # table already exists


def log_cycle(
    markets_seen: int,
    candidates: int,
    orders_placed: int,
    bankroll_cents: int,
    daily_pnl_cents: int,
    killed: bool = False,
    notes: str = "",
) -> int:
    c = _conn()
    cur = c.execute(
        """INSERT INTO scan_cycles
           (ts, markets_seen, candidates, orders_placed, bankroll_cents,
            daily_pnl_cents, killed, notes)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            _now(), markets_seen, candidates, orders_placed,
            bankroll_cents, daily_pnl_cents, int(killed), notes,
        ),
    )
    c.commit()
    return cur.lastrowid  # type: ignore[return-value]


def log_decision(cycle_id: int, d: dict[str, Any]) -> None:
    c = _conn()
    c.execute(
        """INSERT INTO trade_decisions
           (cycle_id, ts, ticker, station, city, variable, threshold,
            target_date, model_prob, market_mid, model_edge,
            spread_cents, volume, book_imbalance, composite_score,
            action, skip_reason, side, price_cents, contracts, order_id,
            ensemble_members, ensemble_agree, strategy)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            cycle_id, _now(),
            d.get("ticker", ""),
            d.get("station", ""),
            d.get("city", ""),
            d.get("variable", ""),
            d.get("threshold"),
            d.get("target_date", ""),
            d.get("model_prob"),
            d.get("market_mid"),
            d.get("model_edge"),
            d.get("spread_cents"),
            d.get("volume"),
            d.get("book_imbalance"),
            d.get("composite_score"),
            d.get("action", "skip"),
            d.get("skip_reason", ""),
            d.get("side", ""),
            d.get("price_cents"),
            d.get("contracts"),
            d.get("order_id", ""),
            d.get("ensemble_members"),
            d.get("ensemble_agree"),
            d.get("strategy", "main"),
        ),
    )
    c.commit()


def log_settlement(
    ticker: str,
    side: str,
    contracts: int,
    entry_price: int,
    result: str,
    pnl_cents: int,
    strategy_version: str = "",
) -> None:
    c = _conn()
    c.execute(
        """INSERT INTO settlements (ts, ticker, side, contracts, entry_price, result, pnl_cents, strategy_version)
           VALUES (?,?,?,?,?,?,?,?)""",
        (_now(), ticker, side, contracts, entry_price, result, pnl_cents, strategy_version),
    )
    c.commit()


def log_trade_snapshot(
    ticker: str,
    city: str,
    variable: str,
    side: str,
    entry_price_cents: int,
    model_prob: float,
    market_mid: float,
    model_edge: float,
    disagreement: float,
    ensemble_agree: float,
    result: str,
    pnl_cents: int,
    strategy_version: str = "",
) -> None:
    """Immutable snapshot of a settled trade with full context for later analysis."""
    c = _conn()
    c.execute(
        """INSERT INTO trade_snapshots
           (settlement_ts, ticker, city, variable, side, entry_price_cents,
            model_prob, market_mid, model_edge, disagreement, ensemble_agree,
            result, pnl_cents, strategy_version)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            _now(), ticker, city, variable, side, entry_price_cents,
            model_prob, market_mid, model_edge, disagreement, ensemble_agree,
            result, pnl_cents, strategy_version,
        ),
    )
    c.commit()


def log_bankroll(cents: int) -> None:
    c = _conn()
    c.execute("INSERT INTO bankroll_snapshots (ts, cents) VALUES (?,?)", (_now(), cents))
    c.commit()


def get_daily_pnl_cents(utc_date: str | None = None) -> int:
    """Sum of PnL for settlements resolved today (UTC)."""
    if utc_date is None:
        utc_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c = _conn()
    row = c.execute(
        "SELECT COALESCE(SUM(pnl_cents),0) FROM settlements WHERE ts LIKE ?",
        (f"{utc_date}%",),
    ).fetchone()
    return int(row[0])


def get_open_positions() -> list[dict[str, Any]]:
    """Trade decisions with action != 'skip' that have no settlement yet."""
    c = _conn()
    rows = c.execute(
        """SELECT td.ticker, td.city, td.side, td.contracts, td.price_cents, td.order_id, td.ts
           FROM trade_decisions td
           WHERE td.action != 'skip'
             AND td.order_id != ''
             AND td.ticker NOT IN (SELECT ticker FROM settlements)
        """
    ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        d["created_at"] = d.get("ts")  # Alias ts as created_at for compatibility
        result.append(d)
    return result


def get_todays_traded_tickers(utc_date: str | None = None) -> set[str]:
    """All tickers with a buy order placed today across all strategies (for dedup)."""
    if utc_date is None:
        utc_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c = _conn()
    rows = c.execute(
        "SELECT DISTINCT ticker FROM trade_decisions WHERE action != 'skip' AND ts LIKE ?",
        (f"{utc_date}%",),
    ).fetchall()
    return {r[0] for r in rows}


def get_todays_strategy_trade_count(strategy: str, utc_date: str | None = None) -> int:
    """Number of buy orders placed today for a specific strategy."""
    if utc_date is None:
        utc_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c = _conn()
    row = c.execute(
        "SELECT COUNT(*) FROM trade_decisions WHERE action != 'skip' AND strategy=? AND ts LIKE ?",
        (strategy, f"{utc_date}%"),
    ).fetchone()
    return int(row[0])


def get_todays_city_counts(utc_date: str | None = None) -> dict[str, int]:
    """Buy orders placed today grouped by city (all strategies — used for per-city cap)."""
    if utc_date is None:
        utc_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    c = _conn()
    rows = c.execute(
        """SELECT city, COUNT(*) FROM trade_decisions
           WHERE action != 'skip' AND city != '' AND ts LIKE ?
           GROUP BY city""",
        (f"{utc_date}%",),
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def get_total_deployed_cents() -> int:
    """Sum of (contracts × price_cents) for all open (unsettled) positions."""
    positions = get_open_positions()
    return sum((p.get("contracts") or 0) * (p.get("price_cents") or 0) for p in positions)


def get_positions_per_city() -> dict[str, int]:
    """Count of open positions keyed by city name."""
    positions = get_open_positions()
    counts: dict[str, int] = {}
    for p in positions:
        city = p.get("city", "")
        counts[city] = counts.get(city, 0) + 1
    return counts


def get_recent_cycles(n: int = 50) -> list[dict[str, Any]]:
    c = _conn()
    rows = c.execute(
        "SELECT * FROM scan_cycles ORDER BY id DESC LIMIT ?", (n,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_recent_decisions(n: int = 100) -> list[dict[str, Any]]:
    c = _conn()
    rows = c.execute(
        "SELECT * FROM trade_decisions ORDER BY id DESC LIMIT ?", (n,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_recent_settlements(n: int = 50) -> list[dict[str, Any]]:
    c = _conn()
    rows = c.execute(
        "SELECT * FROM settlements ORDER BY id DESC LIMIT ?", (n,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_trade_decision_by_ticker(ticker: str) -> dict[str, Any] | None:
    """Get the most recent trade decision for a ticker (for context when settlement occurs)."""
    c = _conn()
    row = c.execute(
        "SELECT * FROM trade_decisions WHERE ticker = ? ORDER BY id DESC LIMIT 1",
        (ticker,),
    ).fetchone()
    if not row:
        return None
    try:
        # Convert sqlite3.Row to dict
        return {key: row[key] for key in row.keys()}
    except (TypeError, AttributeError):
        return None


def get_bankroll_history(n: int = 200) -> list[dict[str, Any]]:
    c = _conn()
    rows = c.execute(
        "SELECT * FROM bankroll_snapshots ORDER BY id DESC LIMIT ?", (n,)
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


def log_restart_marker(
    strategy_version: str,
    min_trade_price_cents: int,
    min_model_edge_daily: float,
    max_model_market_disagreement: float,
    min_ensemble_agree: float,
    dry_run: bool,
    notes: str = "",
) -> int:
    """Log a bot restart with the active configuration."""
    c = _conn()
    cur = c.execute(
        """INSERT INTO restart_markers
           (ts, strategy_version, min_trade_price_cents, min_model_edge_daily,
            max_model_market_disagreement, min_ensemble_agree, dry_run, notes)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            _now(),
            strategy_version,
            min_trade_price_cents,
            min_model_edge_daily,
            max_model_market_disagreement,
            min_ensemble_agree,
            int(dry_run),
            notes,
        ),
    )
    c.commit()
    return cur.lastrowid  # type: ignore[return-value]


def analyze_disagreement_buckets(strategy_version: str = "") -> dict[str, Any]:
    """
    Analyze settlements grouped by disagreement in 10% buckets.
    Returns a dict keyed by bucket (0.00-0.10, 0.10-0.20, etc.) with:
      - trades: count of trades
      - wins: count of winning trades
      - losses: count of losing trades
      - win_rate: wins / trades
      - total_pnl_cents: sum of pnl_cents
      - avg_pnl_cents: mean PnL per trade
      - total_pnl_dollars: total_pnl_cents / 100
    """
    c = _conn()

    # Query trade_snapshots grouped by disagreement bucket
    # Use CASE to bucket disagreement into 10% buckets: 0.00-0.10, 0.10-0.20, etc.
    where_clause = ""
    params: list[Any] = []
    if strategy_version:
        where_clause = "WHERE strategy_version = ?"
        params = [strategy_version]

    query = f"""
        SELECT
            CASE
                WHEN disagreement < 0.10 THEN '0.00-0.10'
                WHEN disagreement < 0.20 THEN '0.10-0.20'
                WHEN disagreement < 0.30 THEN '0.20-0.30'
                WHEN disagreement < 0.40 THEN '0.30-0.40'
                WHEN disagreement < 0.50 THEN '0.40-0.50'
                ELSE '0.50+'
            END as bucket,
            COUNT(*) as trades,
            SUM(CASE WHEN result = 'win' THEN 1 ELSE 0 END) as wins,
            SUM(CASE WHEN result = 'loss' THEN 1 ELSE 0 END) as losses,
            SUM(pnl_cents) as total_pnl_cents
        FROM trade_snapshots
        {where_clause}
        GROUP BY bucket
        ORDER BY bucket
    """

    rows = c.execute(query, params).fetchall()

    result: dict[str, Any] = {}
    for row in rows:
        bucket = row[0]
        trades = row[1]
        wins = row[2] or 0
        losses = row[3] or 0
        total_pnl_cents = row[4] or 0

        win_rate = (wins / trades * 100) if trades > 0 else 0
        avg_pnl_cents = total_pnl_cents / trades if trades > 0 else 0

        result[bucket] = {
            "trades": trades,
            "wins": wins,
            "losses": losses,
            "win_rate": f"{win_rate:.1f}%",
            "total_pnl_cents": total_pnl_cents,
            "total_pnl_dollars": f"${total_pnl_cents / 100:+.2f}",
            "avg_pnl_cents": f"{avg_pnl_cents:+.0f}¢",
            "avg_pnl_dollars": f"${avg_pnl_cents / 100:+.2f}",
        }

    return result


def log_position_snapshot(
    ticker: str,
    side: str,
    entry_price_cents: int,
    entry_ts: str,
    current_bid_cents: int,
    current_ask_cents: int,
    entry_model_prob: float,
    current_model_prob: float,
    market_mid: float,
    model_edge: float,
    disagreement: float,
    hours_to_expiration: float,
    seconds_since_entry: int,
    unrealized_pnl_cents: int,
    forecast_temp: float,
    volume: int,
    open_interest: int,
    strategy: str = "main",
) -> None:
    """Log a snapshot of an open position at a point in time."""
    c = _conn()
    current_mid_cents = (current_bid_cents + current_ask_cents) // 2
    c.execute(
        """INSERT INTO position_snapshots
           (ts, ticker, side, entry_price_cents, entry_ts, current_bid_cents,
            current_ask_cents, current_mid_cents, entry_model_prob, current_model_prob,
            market_mid, model_edge, disagreement, hours_to_expiration, seconds_since_entry,
            unrealized_pnl_cents, forecast_temp, volume, open_interest, strategy)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            _now(), ticker, side, entry_price_cents, entry_ts,
            current_bid_cents, current_ask_cents, current_mid_cents, entry_model_prob, current_model_prob,
            market_mid, model_edge, disagreement, hours_to_expiration, seconds_since_entry,
            unrealized_pnl_cents, forecast_temp, volume, open_interest, strategy,
        ),
    )
    c.commit()


def get_open_positions_with_details() -> list[dict[str, Any]]:
    """Get open positions with their latest snapshot data."""
    c = _conn()
    rows = c.execute(
        """SELECT td.ticker, td.city, td.side, td.contracts, td.price_cents,
                  td.order_id, td.ts as entry_ts, td.model_prob, td.market_mid
           FROM trade_decisions td
           WHERE td.action != 'skip'
             AND td.order_id != ''
             AND td.ticker NOT IN (SELECT ticker FROM settlements)
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_position_history(ticker: str) -> list[dict[str, Any]]:
    """Get all snapshots for a closed trade (for post-mortem analysis)."""
    c = _conn()
    rows = c.execute(
        "SELECT * FROM position_snapshots WHERE ticker = ? ORDER BY ts",
        (ticker,),
    ).fetchall()
    return [dict(r) for r in rows]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
