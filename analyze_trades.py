"""Comprehensive trade analysis: extract winners/losers and find patterns."""
import sqlite3
from datetime import datetime
from collections import defaultdict
import config

def analyze_all_trades():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get all settled trades with their decision metadata
    query = """
    SELECT
        td.ticker,
        td.city,
        td.variable,
        td.threshold,
        td.target_date,
        td.model_prob,
        td.market_mid,
        td.model_edge,
        td.composite_score,
        td.side,
        td.price_cents,
        td.contracts,
        td.ensemble_members,
        td.ensemble_agree,
        td.spread_cents,
        td.volume,
        s.result,
        s.pnl_cents,
        DATE(td.ts) as trade_date
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
    ORDER BY td.ts
    """

    rows = conn.execute(query).fetchall()
    trades = [dict(r) for r in rows]

    # Separate winners and losers
    winners = [t for t in trades if t['pnl_cents'] is not None and t['pnl_cents'] > 0]
    losers = [t for t in trades if t['pnl_cents'] is not None and t['pnl_cents'] < 0]
    pending = [t for t in trades if t['pnl_cents'] is None]

    print("=" * 100)
    print("TRADE ANALYSIS SUMMARY")
    print("=" * 100)
    print(f"Total trades: {len(trades)} ({len(winners)} winners, {len(losers)} losers, {len(pending)} pending)")
    print(f"Win rate: {len(winners) / (len(winners) + len(losers)) * 100:.1f}%")
    settled_pnl = sum((t.get('pnl_cents') or 0) for t in trades if t.get('pnl_cents') is not None)
    print(f"Total PnL: ${settled_pnl / 100:.2f}")
    print()

    # =========== WINNERS ANALYSIS ===========
    if winners:
        print("=" * 100)
        print("WINNERS ANALYSIS")
        print("=" * 100)

        avg_model_edge = sum(t['model_edge'] for t in winners) / len(winners)
        avg_market_mid = sum(t['market_mid'] for t in winners) / len(winners)
        avg_model_prob = sum(t['model_prob'] for t in winners) / len(winners)
        avg_composite = sum(t['composite_score'] for t in winners) / len(winners)
        avg_ensemble_agree = sum(t['ensemble_agree'] for t in winners) / len(winners)
        avg_edge_by_side = {}

        for side in ['yes', 'no']:
            side_trades = [t for t in winners if t['side'] == side]
            if side_trades:
                avg_edge_by_side[side] = sum(t['model_edge'] for t in side_trades) / len(side_trades)

        print(f"Avg model_edge:      {avg_model_edge:+.4f}")
        print(f"Avg market_mid:      {avg_market_mid:.4f}")
        print(f"Avg model_prob:      {avg_model_prob:.4f}")
        print(f"Avg composite_score: {avg_composite:.4f}")
        print(f"Avg ensemble_agree:  {avg_ensemble_agree:.4f}")
        print(f"By side: {avg_edge_by_side}")
        print()

        # By variable
        by_var = defaultdict(list)
        for t in winners:
            by_var[t['variable']].append(t)

        print("By variable:")
        for var, trades_var in sorted(by_var.items()):
            avg_edge = sum(t['model_edge'] for t in trades_var) / len(trades_var)
            avg_composite = sum(t['composite_score'] for t in trades_var) / len(trades_var)
            print(f"  {var:20s}: {len(trades_var):2d} trades, avg_edge={avg_edge:+.4f}, composite={avg_composite:.4f}")
        print()

    # =========== LOSERS ANALYSIS ===========
    if losers:
        print("=" * 100)
        print("LOSERS ANALYSIS")
        print("=" * 100)

        avg_model_edge = sum(t['model_edge'] for t in losers) / len(losers)
        avg_market_mid = sum(t['market_mid'] for t in losers) / len(losers)
        avg_model_prob = sum(t['model_prob'] for t in losers) / len(losers)
        avg_composite = sum(t['composite_score'] for t in losers) / len(losers)
        avg_ensemble_agree = sum(t['ensemble_agree'] for t in losers) / len(losers)
        avg_edge_by_side = {}

        for side in ['yes', 'no']:
            side_trades = [t for t in losers if t['side'] == side]
            if side_trades:
                avg_edge_by_side[side] = sum(t['model_edge'] for t in side_trades) / len(side_trades)

        print(f"Avg model_edge:      {avg_model_edge:+.4f}")
        print(f"Avg market_mid:      {avg_market_mid:.4f}")
        print(f"Avg model_prob:      {avg_model_prob:.4f}")
        print(f"Avg composite_score: {avg_composite:.4f}")
        print(f"Avg ensemble_agree:  {avg_ensemble_agree:.4f}")
        print(f"By side: {avg_edge_by_side}")
        print()

        # By variable
        by_var = defaultdict(list)
        for t in losers:
            by_var[t['variable']].append(t)

        print("By variable (worst performers):")
        var_stats = []
        for var, trades_var in sorted(by_var.items()):
            avg_edge = sum(t['model_edge'] for t in trades_var) / len(trades_var)
            avg_composite = sum(t['composite_score'] for t in trades_var) / len(trades_var)
            total_loss = sum(t['pnl_cents'] for t in trades_var)
            var_stats.append((var, len(trades_var), avg_edge, avg_composite, total_loss))

        for var, count, avg_edge, avg_composite, total_loss in sorted(var_stats, key=lambda x: x[4]):
            print(f"  {var:20s}: {count:2d} trades, avg_edge={avg_edge:+.4f}, composite={avg_composite:.4f}, total_loss=${total_loss/100:.2f}")
        print()

    # =========== DIRECTION ANALYSIS ===========
    print("=" * 100)
    print("DIRECTION ANALYSIS (YES vs NO)")
    print("=" * 100)

    for side in ['yes', 'no']:
        side_winners = [t for t in winners if t['side'] == side]
        side_losers = [t for t in losers if t['side'] == side]
        total = len(side_winners) + len(side_losers)
        if total > 0:
            wr = len(side_winners) / total * 100
            total_pnl = sum(t['pnl_cents'] for t in side_winners + side_losers) / 100
            avg_edge = (sum(t['model_edge'] for t in side_winners + side_losers) / total) if total > 0 else 0
            print(f"{side.upper():3s}: {len(side_winners)}/{total} ({wr:.1f}%), ${total_pnl:.2f} total, {avg_edge:+.4f} avg_edge")
    print()

    # =========== EDGE QUALITY ANALYSIS ===========
    print("=" * 100)
    print("EDGE QUALITY ANALYSIS")
    print("=" * 100)

    settled = winners + losers

    # Bucket by model_edge
    edge_buckets = {
        '0.00-0.10': [],
        '0.10-0.20': [],
        '0.20-0.30': [],
        '0.30+': [],
    }

    for t in settled:
        edge = t['model_edge']
        if edge < 0.10:
            edge_buckets['0.00-0.10'].append(t)
        elif edge < 0.20:
            edge_buckets['0.10-0.20'].append(t)
        elif edge < 0.30:
            edge_buckets['0.20-0.30'].append(t)
        else:
            edge_buckets['0.30+'].append(t)

    print("By model_edge bucket:")
    for bucket, trades_bucket in edge_buckets.items():
        if not trades_bucket:
            continue
        winners_bucket = len([t for t in trades_bucket if t['pnl_cents'] > 0])
        total_bucket = len(trades_bucket)
        wr = winners_bucket / total_bucket * 100 if total_bucket > 0 else 0
        total_pnl = sum(t['pnl_cents'] for t in trades_bucket) / 100
        avg_ensemble = sum(t['ensemble_agree'] for t in trades_bucket) / len(trades_bucket)
        avg_composite = sum(t['composite_score'] for t in trades_bucket) / len(trades_bucket)
        print(f"  {bucket:10s}: {winners_bucket}/{total_bucket} ({wr:5.1f}%), ${total_pnl:7.2f}, ensemble={avg_ensemble:.1%}, composite={avg_composite:.3f}")
    print()

    # =========== ENSEMBLE AGREEMENT ANALYSIS ===========
    print("=" * 100)
    print("ENSEMBLE AGREEMENT ANALYSIS")
    print("=" * 100)

    agree_buckets = {
        '0.70-0.80': [],
        '0.80-0.90': [],
        '0.90+': [],
    }

    for t in settled:
        agree = t['ensemble_agree']
        if agree < 0.80:
            agree_buckets['0.70-0.80'].append(t)
        elif agree < 0.90:
            agree_buckets['0.80-0.90'].append(t)
        else:
            agree_buckets['0.90+'].append(t)

    print("By ensemble_agree bucket:")
    for bucket, trades_bucket in agree_buckets.items():
        if not trades_bucket:
            continue
        winners_bucket = len([t for t in trades_bucket if t['pnl_cents'] > 0])
        total_bucket = len(trades_bucket)
        wr = winners_bucket / total_bucket * 100 if total_bucket > 0 else 0
        total_pnl = sum(t['pnl_cents'] for t in trades_bucket) / 100
        avg_edge = sum(t['model_edge'] for t in trades_bucket) / len(trades_bucket)
        print(f"  {bucket:10s}: {winners_bucket}/{total_bucket} ({wr:5.1f}%), ${total_pnl:7.2f}, avg_edge={avg_edge:+.4f}")
    print()

    # =========== INDIVIDUAL TRADE DETAILS ===========
    print("=" * 100)
    print("WORST 10 LOSING TRADES")
    print("=" * 100)

    worst = sorted(losers, key=lambda t: t['pnl_cents'])[:10]
    for i, t in enumerate(worst, 1):
        print(f"{i:2d}. {t['ticker']:20s} {t['side'].upper():3s} | "
              f"pnl=${t['pnl_cents']/100:7.2f} | "
              f"edge={t['model_edge']:+.4f} model_p={t['model_prob']:.3f} market={t['market_mid']:.3f} | "
              f"ensemble={t['ensemble_agree']:.1%} composite={t['composite_score']:.3f}")
    print()

    print("=" * 100)
    print("BEST 10 WINNING TRADES")
    print("=" * 100)

    best = sorted(winners, key=lambda t: t['pnl_cents'], reverse=True)[:10]
    for i, t in enumerate(best, 1):
        print(f"{i:2d}. {t['ticker']:20s} {t['side'].upper():3s} | "
              f"pnl=${t['pnl_cents']/100:7.2f} | "
              f"edge={t['model_edge']:+.4f} model_p={t['model_prob']:.3f} market={t['market_mid']:.3f} | "
              f"ensemble={t['ensemble_agree']:.1%} composite={t['composite_score']:.3f}")
    print()

if __name__ == "__main__":
    analyze_all_trades()
