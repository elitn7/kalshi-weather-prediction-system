"""Analyze just yesterday's settled trades to find why we're losing."""
import sqlite3
from datetime import datetime, timedelta
from collections import defaultdict
import config

def analyze_yesterday():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Yesterday was June 9
    yesterday = "2026-06-09"

    query = """
    SELECT
        td.ticker,
        td.city,
        td.variable,
        td.side,
        td.price_cents,
        td.contracts,
        td.model_prob,
        td.market_mid,
        td.model_edge,
        td.composite_score,
        td.ensemble_agree,
        s.result,
        s.pnl_cents,
        td.ts
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE DATE(td.ts) = ? AND s.pnl_cents IS NOT NULL
    ORDER BY td.ts
    """

    rows = conn.execute(query, (yesterday,)).fetchall()
    trades = [dict(r) for r in rows]

    if not trades:
        print(f"No settled trades found for {yesterday}")
        return

    winners = [t for t in trades if t['pnl_cents'] > 0]
    losers = [t for t in trades if t['pnl_cents'] < 0]

    total_pnl = sum(t['pnl_cents'] for t in trades)
    avg_return = (total_pnl / 100) / len(trades) if trades else 0

    print("=" * 120)
    print(f"YESTERDAY ({yesterday}) SETTLED TRADES ANALYSIS")
    print("=" * 120)
    print(f"Total trades: {len(trades)} ({len(winners)} wins, {len(losers)} losses)")
    print(f"Win rate: {len(winners) / len(trades) * 100:.1f}%")
    print(f"Total PnL: ${total_pnl / 100:.2f}")
    print(f"Avg PnL per trade: ${avg_return:.2f}")
    print()

    # By side
    print("=" * 120)
    print("BY SIDE (YES vs NO)")
    print("=" * 120)

    for side in ['yes', 'no']:
        side_trades = [t for t in trades if t['side'] == side]
        if not side_trades:
            continue

        side_winners = [t for t in side_trades if t['pnl_cents'] > 0]
        side_pnl = sum(t['pnl_cents'] for t in side_trades) / 100
        wr = len(side_winners) / len(side_trades) * 100
        avg_edge = sum(t['model_edge'] for t in side_trades) / len(side_trades)
        avg_model = sum(t['model_prob'] for t in side_trades) / len(side_trades)
        avg_composite = sum(t['composite_score'] for t in side_trades) / len(side_trades)

        print(f"{side.upper()}: {len(side_trades)} trades")
        print(f"  Win rate: {wr:.1f}% ({len(side_winners)} wins)")
        print(f"  PnL: ${side_pnl:.2f}")
        print(f"  Avg edge: {avg_edge:+.4f}")
        print(f"  Avg model prob: {avg_model:.3f}")
        print(f"  Avg market mid: {sum(t['market_mid'] for t in side_trades) / len(side_trades):.3f}")
        print()

    # By model edge bucket
    print("=" * 120)
    print("BY MODEL EDGE (where are the losses coming from?)")
    print("=" * 120)

    edge_buckets = {
        '<10%':    [t for t in trades if t['model_edge'] < 0.10],
        '10-20%':  [t for t in trades if 0.10 <= t['model_edge'] < 0.20],
        '20-30%':  [t for t in trades if 0.20 <= t['model_edge'] < 0.30],
        '30%+':    [t for t in trades if t['model_edge'] >= 0.30],
    }

    for bucket_name in ['<10%', '10-20%', '20-30%', '30%+']:
        bucket = edge_buckets[bucket_name]
        if not bucket:
            continue

        winners_bucket = len([t for t in bucket if t['pnl_cents'] > 0])
        pnl = sum(t['pnl_cents'] for t in bucket) / 100
        wr = winners_bucket / len(bucket) * 100
        avg_model = sum(t['model_prob'] for t in bucket) / len(bucket)

        print(f"{bucket_name:10s}: {winners_bucket}/{len(bucket)} wins ({wr:.1f}%), ${pnl:7.2f} PnL, avg_model={avg_model:.1%}")

    print()

    # Worst 10 trades
    print("=" * 120)
    print("WORST 10 LOSING TRADES")
    print("=" * 120)

    worst = sorted(losers, key=lambda t: t['pnl_cents'])[:10]
    for i, t in enumerate(worst, 1):
        print(f"{i:2d}. {t['ticker']:25s} {t['side'].upper():3s} | loss=${abs(t['pnl_cents'])/100:6.2f} | "
              f"edge={t['model_edge']:+.4f} model={t['model_prob']:.1%} market={t['market_mid']:.1%} | ens={t['ensemble_agree']:.0%}")

    print()

    # Best 10 trades
    if winners:
        print("=" * 120)
        print("BEST 10 WINNING TRADES")
        print("=" * 120)

        best = sorted(winners, key=lambda t: t['pnl_cents'], reverse=True)[:10]
        for i, t in enumerate(best, 1):
            print(f"{i:2d}. {t['ticker']:25s} {t['side'].upper():3s} | win=${t['pnl_cents']/100:6.2f} | "
                  f"edge={t['model_edge']:+.4f} model={t['model_prob']:.1%} market={t['market_mid']:.1%} | ens={t['ensemble_agree']:.0%}")

if __name__ == "__main__":
    analyze_yesterday()
