"""Analyze performance of the current running strategy: temperature_low, price >= 50¢"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

query = """
SELECT
    td.variable,
    td.price_cents,
    td.side,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip' AND s.pnl_cents IS NOT NULL
ORDER BY td.ts
"""

rows = conn.execute(query).fetchall()
all_trades = [dict(r) for r in rows]

# Filter to the strategy we're actually running
strategy_trades = [t for t in all_trades if t['variable'] == 'temperature_low' and t['price_cents'] >= 50]

print("=" * 100)
print("ANALYSIS OF CURRENT RUNNING STRATEGY")
print("temperature_low ONLY | price >= 50¢")
print("=" * 100)

if not strategy_trades:
    print("No trades match this strategy yet")
    exit(1)

winners = [t for t in strategy_trades if t['pnl_cents'] > 0]
losers = [t for t in strategy_trades if t['pnl_cents'] < 0]

print(f"\nTotal settled trades: {len(strategy_trades)}")
print(f"  Winners: {len(winners)}")
print(f"  Losers: {len(losers)}")
print(f"Win rate: {len(winners) / len(strategy_trades) * 100:.1f}%")
print(f"Total PnL: ${sum(t['pnl_cents'] for t in strategy_trades) / 100:.2f}")
print(f"Avg PnL: ${sum(t['pnl_cents'] for t in strategy_trades) / len(strategy_trades) / 100:.2f}")
print()

# By price bucket
print("=" * 100)
print("BY PRICE BUCKET (within temperature_low >= 50¢)")
print("=" * 100)

buckets = {
    '50-70¢': [t for t in strategy_trades if 50 <= t['price_cents'] <= 70],
    '70+¢':   [t for t in strategy_trades if t['price_cents'] > 70],
}

for bucket_name in ['50-70¢', '70+¢']:
    bucket = buckets[bucket_name]
    if not bucket:
        print(f"{bucket_name}: 0 trades")
        continue

    bucket_winners = [t for t in bucket if t['pnl_cents'] > 0]
    wr = len(bucket_winners) / len(bucket) * 100
    pnl = sum(t['pnl_cents'] for t in bucket) / 100

    print(f"{bucket_name}: {wr:.1f}% WR ({len(bucket_winners)}/{len(bucket)}), ${pnl:.2f} PnL")
print()

# By side
print("=" * 100)
print("BY SIDE (YES vs NO)")
print("=" * 100)

for side in ['yes', 'no']:
    side_trades = [t for t in strategy_trades if t['side'] == side]
    if not side_trades:
        print(f"{side.upper()}: 0 trades")
        continue

    side_winners = [t for t in side_trades if t['pnl_cents'] > 0]
    wr = len(side_winners) / len(side_trades) * 100
    pnl = sum(t['pnl_cents'] for t in side_trades) / 100

    print(f"{side.upper()}: {wr:.1f}% WR ({len(side_winners)}/{len(side_trades)}), ${pnl:.2f} PnL")
print()

# YES by price
print("=" * 100)
print("YES SIDE: BY PRICE BUCKET")
print("=" * 100)

yes_trades = [t for t in strategy_trades if t['side'] == 'yes']
if yes_trades:
    yes_buckets = {
        '50-70¢': [t for t in yes_trades if 50 <= t['price_cents'] <= 70],
        '70+¢':   [t for t in yes_trades if t['price_cents'] > 70],
    }
    for bucket_name in ['50-70¢', '70+¢']:
        bucket = yes_buckets[bucket_name]
        if bucket:
            bucket_winners = [t for t in bucket if t['pnl_cents'] > 0]
            wr = len(bucket_winners) / len(bucket) * 100
            pnl = sum(t['pnl_cents'] for t in bucket) / 100
            print(f"  {bucket_name}: {wr:.1f}% WR ({len(bucket_winners)}/{len(bucket)}), ${pnl:.2f} PnL")
else:
    print("No YES trades")
print()

# NO by price
print("=" * 100)
print("NO SIDE: BY PRICE BUCKET")
print("=" * 100)

no_trades = [t for t in strategy_trades if t['side'] == 'no']
if no_trades:
    no_buckets = {
        '50-70¢': [t for t in no_trades if 50 <= t['price_cents'] <= 70],
        '70+¢':   [t for t in no_trades if t['price_cents'] > 70],
    }
    for bucket_name in ['50-70¢', '70+¢']:
        bucket = no_buckets[bucket_name]
        if bucket:
            bucket_winners = [t for t in bucket if t['pnl_cents'] > 0]
            wr = len(bucket_winners) / len(bucket) * 100
            pnl = sum(t['pnl_cents'] for t in bucket) / 100
            print(f"  {bucket_name}: {wr:.1f}% WR ({len(bucket_winners)}/{len(bucket)}), ${pnl:.2f} PnL")
else:
    print("No NO trades (yet—they're still settling)")
print()

print("=" * 100)
print("CONCLUSION")
print("=" * 100)

if len(strategy_trades) < 10:
    print(f"Sample size {len(strategy_trades)} is too small. Need at least 20+ trades to draw conclusions.")
else:
    wr = len(winners) / len(strategy_trades) * 100
    if wr >= 60:
        print(f"PROMISING: {wr:.1f}% win rate. Strategy appears viable.")
    elif wr >= 50:
        print(f"NEUTRAL: {wr:.1f}% win rate. Needs more data to assess.")
    else:
        print(f"CONCERNING: {wr:.1f}% win rate below breakeven. Price filter alone may not be enough.")
