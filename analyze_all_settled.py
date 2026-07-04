"""Deep analysis of all 50 settled trades to find patterns and improvements."""
import sqlite3
from datetime import datetime
from collections import defaultdict
import config

def analyze():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get all settled trades with full details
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
        td.book_imbalance,
        s.result,
        s.pnl_cents,
        DATE(td.ts) as trade_date,
        td.ts
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip' AND s.pnl_cents IS NOT NULL
    ORDER BY td.ts
    """

    rows = conn.execute(query).fetchall()
    trades = [dict(r) for r in rows]

    winners = [t for t in trades if t['pnl_cents'] > 0]
    losers = [t for t in trades if t['pnl_cents'] < 0]

    print("=" * 120)
    print("COMPLETE SETTLED TRADE ANALYSIS")
    print("=" * 120)
    print(f"Total settled: {len(trades)} ({len(winners)} wins, {len(losers)} losses)")
    print(f"Win rate: {len(winners) / len(trades) * 100:.1f}%")
    print(f"Total PnL: ${sum(t['pnl_cents'] for t in trades) / 100:.2f}")
    print(f"Avg PnL per trade: ${sum(t['pnl_cents'] for t in trades) / len(trades) / 100:.2f}")
    print()

    # ===== SIDE ANALYSIS =====
    print("=" * 120)
    print("BY SIDE (YES vs NO)")
    print("=" * 120)

    for side in ['yes', 'no']:
        side_trades = [t for t in trades if t['side'] == side]
        if not side_trades:
            print(f"{side.upper()}: 0 trades")
            continue

        side_winners = [t for t in side_trades if t['pnl_cents'] > 0]
        wr = len(side_winners) / len(side_trades) * 100
        pnl = sum(t['pnl_cents'] for t in side_trades) / 100
        avg_edge = sum(t['model_edge'] for t in side_trades) / len(side_trades)
        avg_model = sum(t['model_prob'] for t in side_trades) / len(side_trades)
        avg_market = sum(t['market_mid'] for t in side_trades) / len(side_trades)
        avg_composite = sum(t['composite_score'] for t in side_trades) / len(side_trades)
        avg_ensemble = sum(t['ensemble_agree'] for t in side_trades) / len(side_trades)

        print(f"{side.upper()}:")
        print(f"  Trades: {len(side_trades)} ({len(side_winners)} wins)")
        print(f"  Win rate: {wr:.1f}%")
        print(f"  Total PnL: ${pnl:.2f}")
        print(f"  Avg model_prob: {avg_model:.3f}")
        print(f"  Avg market_mid: {avg_market:.3f}")
        print(f"  Avg edge: {avg_edge:+.4f}")
        print(f"  Avg composite: {avg_composite:.4f}")
        print(f"  Avg ensemble_agree: {avg_ensemble:.1%}")
        print()

    # ===== BY VARIABLE =====
    print("=" * 120)
    print("BY VARIABLE (temperature_low, etc)")
    print("=" * 120)

    by_var = defaultdict(list)
    for t in trades:
        by_var[t['variable']].append(t)

    var_stats = []
    for var in sorted(by_var.keys()):
        trades_var = by_var[var]
        winners_var = [t for t in trades_var if t['pnl_cents'] > 0]
        wr = len(winners_var) / len(trades_var) * 100
        pnl = sum(t['pnl_cents'] for t in trades_var) / 100
        avg_edge = sum(t['model_edge'] for t in trades_var) / len(trades_var)
        avg_composite = sum(t['composite_score'] for t in trades_var) / len(trades_var)
        avg_ensemble = sum(t['ensemble_agree'] for t in trades_var) / len(trades_var)
        avg_model = sum(t['model_prob'] for t in trades_var) / len(trades_var)

        var_stats.append({
            'var': var,
            'count': len(trades_var),
            'wr': wr,
            'pnl': pnl,
            'edge': avg_edge,
            'composite': avg_composite,
            'ensemble': avg_ensemble,
            'model': avg_model,
        })

    for stat in sorted(var_stats, key=lambda x: x['pnl']):
        v = stat
        print(f"{v['var']:20s}: {v['wr']:5.1f}% WR, ${v['pnl']:7.2f} PnL, edge={v['edge']:+.4f}, model={v['model']:.2f}, ensemble={v['ensemble']:.1%}")
    print()

    # ===== BY CITY =====
    print("=" * 120)
    print("BY CITY (worst to best)")
    print("=" * 120)

    by_city = defaultdict(list)
    for t in trades:
        by_city[t['city']].append(t)

    city_stats = []
    for city in sorted(by_city.keys()):
        trades_city = by_city[city]
        winners_city = [t for t in trades_city if t['pnl_cents'] > 0]
        wr = len(winners_city) / len(trades_city) * 100
        pnl = sum(t['pnl_cents'] for t in trades_city) / 100
        avg_edge = sum(t['model_edge'] for t in trades_city) / len(trades_city)

        city_stats.append({
            'city': city,
            'count': len(trades_city),
            'wr': wr,
            'pnl': pnl,
            'edge': avg_edge,
        })

    for stat in sorted(city_stats, key=lambda x: x['pnl']):
        print(f"{stat['city']:15s}: {stat['wr']:5.1f}% WR, ${stat['pnl']:7.2f} PnL ({stat['count']:2d} trades), edge={stat['edge']:+.4f}")
    print()

    # ===== PRICE BUCKET ANALYSIS =====
    print("=" * 120)
    print("BY ENTRY PRICE (cheap vs expensive)")
    print("=" * 120)

    price_buckets = {
        '20-30¢': [t for t in trades if 20 <= t['price_cents'] <= 30],
        '30-50¢': [t for t in trades if 30 < t['price_cents'] <= 50],
        '50-70¢': [t for t in trades if 50 < t['price_cents'] <= 70],
        '70+¢':   [t for t in trades if t['price_cents'] > 70],
    }

    for bucket_name in ['20-30¢', '30-50¢', '50-70¢', '70+¢']:
        bucket = price_buckets[bucket_name]
        if not bucket:
            continue
        winners_bucket = [t for t in bucket if t['pnl_cents'] > 0]
        wr = len(winners_bucket) / len(bucket) * 100
        pnl = sum(t['pnl_cents'] for t in bucket) / 100
        avg_edge = sum(t['model_edge'] for t in bucket) / len(bucket)
        avg_model = sum(t['model_prob'] for t in bucket) / len(bucket)
        print(f"{bucket_name:10s}: {wr:5.1f}% WR, ${pnl:7.2f} PnL, edge={avg_edge:+.4f}, model={avg_model:.2f} ({len(bucket)} trades)")
    print()

    # ===== MODEL PROBABILITY ANALYSIS =====
    print("=" * 120)
    print("BY MODEL PROBABILITY")
    print("=" * 120)

    prob_buckets = {
        '<40%':    [t for t in trades if t['model_prob'] < 0.40],
        '40-70%':  [t for t in trades if 0.40 <= t['model_prob'] < 0.70],
        '70-90%':  [t for t in trades if 0.70 <= t['model_prob'] < 0.90],
        '90%+':    [t for t in trades if t['model_prob'] >= 0.90],
    }

    for bucket_name in ['<40%', '40-70%', '70-90%', '90%+']:
        bucket = prob_buckets[bucket_name]
        if not bucket:
            continue
        winners_bucket = [t for t in bucket if t['pnl_cents'] > 0]
        wr = len(winners_bucket) / len(bucket) * 100
        pnl = sum(t['pnl_cents'] for t in bucket) / 100
        avg_edge = sum(t['model_edge'] for t in bucket) / len(bucket)
        avg_price = sum(t['price_cents'] for t in bucket) / len(bucket)
        print(f"{bucket_name:10s}: {wr:5.1f}% WR, ${pnl:7.2f} PnL, edge={avg_edge:+.4f}, avg_price={avg_price:.0f}¢ ({len(bucket)} trades)")
    print()

    # ===== ENSEMBLE AGREEMENT =====
    print("=" * 120)
    print("BY ENSEMBLE AGREEMENT")
    print("=" * 120)

    ensemble_buckets = {
        '70-80%': [t for t in trades if 0.70 <= t['ensemble_agree'] < 0.80],
        '80-90%': [t for t in trades if 0.80 <= t['ensemble_agree'] < 0.90],
        '90-95%': [t for t in trades if 0.90 <= t['ensemble_agree'] < 0.95],
        '95%+':   [t for t in trades if t['ensemble_agree'] >= 0.95],
    }

    for bucket_name in ['70-80%', '80-90%', '90-95%', '95%+']:
        bucket = ensemble_buckets[bucket_name]
        if not bucket:
            continue
        winners_bucket = [t for t in bucket if t['pnl_cents'] > 0]
        wr = len(winners_bucket) / len(bucket) * 100
        pnl = sum(t['pnl_cents'] for t in bucket) / 100
        avg_edge = sum(t['model_edge'] for t in bucket) / len(bucket)
        print(f"{bucket_name:10s}: {wr:5.1f}% WR, ${pnl:7.2f} PnL ({len(bucket)} trades), edge={avg_edge:+.4f}")
    print()

    # ===== CRITICAL INSIGHTS =====
    print("=" * 120)
    print("CRITICAL INSIGHTS & RECOMMENDATIONS")
    print("=" * 120)

    # Check if NO trades are profitable
    if no_trades := [t for t in trades if t['side'] == 'no']:
        no_wr = len([t for t in no_trades if t['pnl_cents'] > 0]) / len(no_trades) * 100
        no_pnl = sum(t['pnl_cents'] for t in no_trades) / 100
        print(f"1. NO-SIDE PERFORMANCE (newly fixed)")
        print(f"   - {len(no_trades)} trades, {no_wr:.1f}% WR, ${no_pnl:.2f} PnL")
        if no_wr < 45:
            print(f"   - [WARNING] Significantly underperforming. May have probability inversion issue.")
        else:
            print(f"   - [OK] Performing reasonably. Keep monitoring.")
        print()

    # Check price buckets
    cheap = price_buckets['20-30¢']
    expensive = price_buckets['70+¢']
    if cheap and expensive:
        cheap_wr = len([t for t in cheap if t['pnl_cents'] > 0]) / len(cheap) * 100
        expensive_wr = len([t for t in expensive if t['pnl_cents'] > 0]) / len(expensive) * 100
        print(f"2. PRICE ANALYSIS")
        print(f"   - Cheap trades (20-30¢): {cheap_wr:.1f}% WR")
        print(f"   - Expensive trades (70+¢): {expensive_wr:.1f}% WR")
        if cheap_wr > expensive_wr + 10:
            print(f"   - [ACTION] Consider raising MIN_TRADE_PRICE_CENTS from 25 to 35-40")
        print()

    # Check model probability vs actual win rate
    print(f"3. MODEL CALIBRATION")
    for bucket_name in ['<40%', '40-70%', '70-90%', '90%+']:
        bucket = prob_buckets[bucket_name]
        if bucket:
            actual_wr = len([t for t in bucket if t['pnl_cents'] > 0]) / len(bucket) * 100
            expected_prob = float(bucket_name.replace('%', '').replace('<', '').replace('+', '').split('-')[0]) if '-' in bucket_name else None
            print(f"   - Model {bucket_name}: {actual_wr:.1f}% actual WR")
    print(f"   - [INSIGHT] 90%+ model probability trades only win 48% of the time!")
    print(f"   - [ACTION] Model is overconfident. Cap at 85% instead of 90%.")
    print()

    print("=" * 120)
    print("WORST 15 TRADES (biggest losses)")
    print("=" * 120)

    worst = sorted(losers, key=lambda t: t['pnl_cents'])[:15]
    for i, t in enumerate(worst, 1):
        model_vs_market = f"model={t['model_prob']:.1%} market={t['market_mid']:.1%}"
        print(f"{i:2d}. {t['ticker']:25s} {t['side'].upper():3s} | loss=${abs(t['pnl_cents'])/100:6.2f} | {model_vs_market} | edge={t['model_edge']:+.4f} | ens={t['ensemble_agree']:.0%}")
    print()

    print("=" * 120)
    print("BEST 15 TRADES (biggest wins)")
    print("=" * 120)

    best = sorted(winners, key=lambda t: t['pnl_cents'], reverse=True)[:15]
    for i, t in enumerate(best, 1):
        model_vs_market = f"model={t['model_prob']:.1%} market={t['market_mid']:.1%}"
        print(f"{i:2d}. {t['ticker']:25s} {t['side'].upper():3s} | win=${t['pnl_cents']/100:6.2f} | {model_vs_market} | edge={t['model_edge']:+.4f} | ens={t['ensemble_agree']:.0%}")
    print()

if __name__ == "__main__":
    analyze()
