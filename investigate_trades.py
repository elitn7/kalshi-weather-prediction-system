"""
Trade investigation framework for understanding wins vs losses.

Answers the question: Why do some trades win and others lose?
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
import statistics

import config


def get_trade_details() -> list[dict]:
    """Get complete details on every settled trade."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Join trade_decisions with settlements to get complete picture
    query = """
    SELECT
        s.ts as settlement_ts,
        s.ticker,
        td.order_id,
        td.ts as entry_ts,
        s.side,
        s.contracts,
        s.entry_price as entry_price_cents,
        s.result,
        s.pnl_cents,
        td.model_prob as entry_model_prob,
        td.market_mid as entry_market_mid,
        td.model_edge,
        td.composite_score,
        td.city,
        td.variable
    FROM settlements s
    LEFT JOIN trade_decisions td ON s.ticker = td.ticker
    ORDER BY s.ts DESC
    """

    rows = conn.execute(query).fetchall()
    conn.close()

    return [dict(row) for row in rows]


def check_for_duplicates() -> dict:
    """Verify if 'duplicate' trades are actually duplicates or averaging entries."""
    trades = get_trade_details()

    # Group by ticker
    by_ticker = {}
    for trade in trades:
        ticker = trade['ticker']
        if ticker not in by_ticker:
            by_ticker[ticker] = []
        by_ticker[ticker].append(trade)

    # Find tickers with multiple entries
    potential_duplicates = {t: trades for t, trades in by_ticker.items() if len(trades) > 1}

    if not potential_duplicates:
        return {"status": "no duplicates found"}

    result = {
        "status": "potential duplicates found",
        "details": {}
    }

    for ticker, trades_list in potential_duplicates.items():
        # Sort by timestamp
        sorted_trades = sorted(trades_list, key=lambda x: x['entry_ts'] or '')

        is_duplicate = False
        is_averaging = False
        is_partial_fill = False

        # Check for actual duplicates
        if len(sorted_trades) == 2:
            trade1 = sorted_trades[0]
            trade2 = sorted_trades[1]

            order_id_1 = trade1.get('order_id', '')
            order_id_2 = trade2.get('order_id', '')
            ts_1 = trade1.get('entry_ts', '')
            ts_2 = trade2.get('entry_ts', '')
            price_1 = trade1.get('entry_price_cents', 0)
            price_2 = trade2.get('entry_price_cents', 0)

            # Same order ID = partial fill
            if order_id_1 and order_id_1 == order_id_2:
                is_partial_fill = True
            # Different order IDs but same timestamp = duplicate bug
            elif order_id_1 and order_id_2 and ts_1 and ts_2:
                if order_id_1 != order_id_2:
                    if abs((datetime.fromisoformat(ts_1.replace('Z', '+00:00')) -
                           datetime.fromisoformat(ts_2.replace('Z', '+00:00'))).total_seconds()) < 60:
                        is_duplicate = True
                    else:
                        is_averaging = True

            result["details"][ticker] = {
                "count": len(sorted_trades),
                "trades": [
                    {
                        "timestamp": trade['entry_ts'],
                        "order_id": trade.get('order_id', 'N/A'),
                        "price": f"{trade['entry_price_cents']}¢",
                        "result": trade['result'],
                        "pnl": f"${trade['pnl_cents']/100:+.2f}"
                    }
                    for trade in sorted_trades
                ],
                "classification": (
                    "PARTIAL_FILL" if is_partial_fill else
                    "DUPLICATE_BUG" if is_duplicate else
                    "AVERAGING_ENTRY" if is_averaging else
                    "UNKNOWN"
                )
            }

    return result


def winners_vs_losers_comparison() -> str:
    """Compare winners and losers across all metrics."""
    trades = get_trade_details()

    winners = [t for t in trades if t['result'] == 'win']
    losers = [t for t in trades if t['result'] == 'loss']

    if not winners or not losers:
        return f"Insufficient data: {len(winners)} winners, {len(losers)} losers"

    # Calculate metrics for each group
    def calculate_metrics(trade_list):
        return {
            "count": len(trade_list),
            "win_rate": f"{len([t for t in trade_list if t['result']=='win']) / len(trade_list) * 100:.1f}%" if trade_list else "N/A",
            "avg_entry_price": statistics.mean([t['entry_price_cents'] for t in trade_list if t['entry_price_cents']]),
            "avg_pnl": statistics.mean([t['pnl_cents'] for t in trade_list if t['pnl_cents']]) / 100,
            "avg_model_prob": statistics.mean([t['entry_model_prob'] for t in trade_list if t['entry_model_prob']]),
            "avg_market_mid": statistics.mean([t['entry_market_mid'] for t in trade_list if t['entry_market_mid']]),
            "avg_model_edge": statistics.mean([t['model_edge'] for t in trade_list if t['model_edge']]),
            "avg_composite": statistics.mean([t['composite_score'] for t in trade_list if t['composite_score']]),
            "min_pnl": min([t['pnl_cents'] for t in trade_list if t['pnl_cents']]) / 100,
            "max_pnl": max([t['pnl_cents'] for t in trade_list if t['pnl_cents']]) / 100,
        }

    winner_metrics = calculate_metrics(winners)
    loser_metrics = calculate_metrics(losers)

    # Format as comparison table
    lines = [
        "\nWINNERS vs LOSERS COMPARISON",
        "=" * 70,
        f"Sample size: {winner_metrics['count']} winners, {loser_metrics['count']} losers",
        ""
    ]

    metrics_to_show = [
        ("Entry Price (cents)", "avg_entry_price", lambda x: f"{x:.1f}¢"),
        ("Avg P&L", "avg_pnl", lambda x: f"${x:+.2f}"),
        ("Min/Max P&L", None, lambda x: f"${winner_metrics['min_pnl']:+.2f} / ${winner_metrics['max_pnl']:+.2f}" if x == "winner" else f"${loser_metrics['min_pnl']:+.2f} / ${loser_metrics['max_pnl']:+.2f}"),
        ("Model Prob (%)", "avg_model_prob", lambda x: f"{x*100:.1f}%"),
        ("Market Mid (%)", "avg_market_mid", lambda x: f"{x*100:.1f}%"),
        ("Model Edge (%)", "avg_model_edge", lambda x: f"{x*100:.1f}%"),
        ("Composite Score", "avg_composite", lambda x: f"{x:.3f}"),
    ]

    for label, key, formatter in metrics_to_show:
        if key:
            winner_val = formatter(winner_metrics[key])
            loser_val = formatter(loser_metrics[key])
            diff = winner_metrics[key] - loser_metrics[key]
            diff_str = f"({diff:+.1f})" if abs(diff) > 0.01 else ""
            lines.append(f"{label:25} {winner_val:12} {loser_val:12} {diff_str}")

    return "\n".join(lines)


def environment_changed_check() -> str:
    """Compare environment between winning (Jun 24-27) and losing (Jun 28-30) periods."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    winning_period = conn.execute("""
        SELECT
            COUNT(*) as trades,
            AVG(market_mid) as avg_market_mid,
            AVG(model_prob) as avg_model_prob,
            AVG(ABS(model_prob - market_mid)) as avg_disagreement,
            AVG(model_edge) as avg_edge,
            AVG(composite_score) as avg_composite
        FROM trade_decisions
        WHERE ts >= '2026-06-24' AND ts < '2026-06-28'
          AND action != 'skip'
    """).fetchone()

    losing_period = conn.execute("""
        SELECT
            COUNT(*) as trades,
            AVG(market_mid) as avg_market_mid,
            AVG(model_prob) as avg_model_prob,
            AVG(ABS(model_prob - market_mid)) as avg_disagreement,
            AVG(model_edge) as avg_edge,
            AVG(composite_score) as avg_composite
        FROM trade_decisions
        WHERE ts >= '2026-06-28' AND ts <= '2026-06-30'
          AND action != 'skip'
    """).fetchone()

    conn.close()

    if not winning_period or not losing_period:
        return "Insufficient data for environment comparison"

    lines = [
        "\nENVIRONMENT COMPARISON: Winning Period vs Losing Period",
        "=" * 70,
        f"Winning (Jun 24-27):  {winning_period['trades']} trades analyzed",
        f"Losing (Jun 28-30):   {losing_period['trades']} trades analyzed",
        ""
    ]

    metrics = [
        ("Avg Market Mid", "avg_market_mid", lambda x: f"{x*100:.1f}%"),
        ("Avg Model Prob", "avg_model_prob", lambda x: f"{x*100:.1f}%"),
        ("Avg Disagreement", "avg_disagreement", lambda x: f"{x*100:.1f}%"),
        ("Avg Model Edge", "avg_edge", lambda x: f"{x*100:.1f}%"),
        ("Avg Composite Score", "avg_composite", lambda x: f"{x:.3f}"),
    ]

    for label, key, formatter in metrics:
        winning_val = formatter(winning_period[key]) if winning_period[key] else "N/A"
        losing_val = formatter(losing_period[key]) if losing_period[key] else "N/A"
        lines.append(f"{label:25} {winning_val:12} {losing_val:12}")

    return "\n".join(lines)


def main():
    print("\n" + "="*70)
    print("TRADE INVESTIGATION REPORT")
    print("="*70)

    # Check for duplicates
    print("\n1. DUPLICATE TRADE ANALYSIS")
    print("-" * 70)
    dup_result = check_for_duplicates()
    if dup_result["status"] == "no duplicates found":
        print("No duplicate tickets found.")
    else:
        for ticker, details in dup_result.get("details", {}).items():
            print(f"\n{ticker} → {details['classification']}")
            for trade in details['trades']:
                print(f"  {trade['timestamp']}: Order {trade['order_id']}, "
                      f"{trade['price']}, {trade['result']} {trade['pnl']}")

    # Winners vs losers
    print("\n2. WINNERS vs LOSERS METRICS")
    print("-" * 70)
    print(winners_vs_losers_comparison())

    # Environment changes
    print("\n3. DID THE ENVIRONMENT CHANGE?")
    print("-" * 70)
    print(environment_changed_check())

    print("\n" + "="*70)
    print("NEXT STEPS:")
    print("="*70)
    print("""
1. If duplicates are PARTIAL_FILL: normal behavior, not a bug
2. If duplicates are DUPLICATE_BUG: need to fix order placement logic
3. If duplicates are AVERAGING: check if this is intentional

4. Compare the two metrics tables:
   - Which variables most separate winners from losers?
   - Is disagreement actually different?
   - Is model edge actually predictive?

5. Environment comparison shows:
   - Did market conditions actually change?
   - Was the model exposed to different regime?
   - Or is this just variance?
""")


if __name__ == "__main__":
    main()
