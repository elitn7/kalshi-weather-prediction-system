"""Analyze price buckets for temperature_low only (post-fix)."""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

query = """
SELECT
    td.price_cents,
    td.variable,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip' AND s.pnl_cents IS NOT NULL
ORDER BY td.ts
"""

rows = conn.execute(query).fetchall()
trades = [dict(r) for r in rows]

print("=" * 100)
print("PRICE BUCKET ANALYSIS BY VARIABLE")
print("=" * 100)

for variable in ['temperature_high', 'temperature_low']:
    var_trades = [t for t in trades if t['variable'] == variable]
    if not var_trades:
        print(f"\n{variable.upper()}: 0 trades")
        continue

    print(f"\n{variable.upper()} ({len(var_trades)} trades):")
    print("-" * 100)

    price_buckets = {
        '20-30¢': [t for t in var_trades if 20 <= t['price_cents'] <= 30],
        '30-50¢': [t for t in var_trades if 30 < t['price_cents'] <= 50],
        '50-70¢': [t for t in var_trades if 50 < t['price_cents'] <= 70],
        '70+¢':   [t for t in var_trades if t['price_cents'] > 70],
    }

    for bucket_name in ['20-30¢', '30-50¢', '50-70¢', '70+¢']:
        bucket = price_buckets[bucket_name]
        if not bucket:
            print(f"  {bucket_name:10s}: 0 trades")
            continue

        winners = [t for t in bucket if t['pnl_cents'] > 0]
        wr = len(winners) / len(bucket) * 100
        pnl = sum(t['pnl_cents'] for t in bucket) / 100

        print(f"  {bucket_name:10s}: {wr:5.1f}% WR ({len(winners)}/{len(bucket)}), ${pnl:7.2f} PnL")

print("\n" + "=" * 100)
print("KEY QUESTION: Does temperature_low show the same price effect?")
print("=" * 100)

temp_low = [t for t in trades if t['variable'] == 'temperature_low']
if temp_low:
    cheap = [t for t in temp_low if 20 <= t['price_cents'] <= 30]
    expensive = [t for t in temp_low if t['price_cents'] >= 70]

    if cheap:
        cheap_wr = len([t for t in cheap if t['pnl_cents'] > 0]) / len(cheap) * 100
        cheap_pnl = sum(t['pnl_cents'] for t in cheap) / 100
        print(f"temperature_low 20-30¢: {cheap_wr:.1f}% WR, ${cheap_pnl:.2f} PnL ({len(cheap)} trades)")

    if expensive:
        expensive_wr = len([t for t in expensive if t['pnl_cents'] > 0]) / len(expensive) * 100
        expensive_pnl = sum(t['pnl_cents'] for t in expensive) / 100
        print(f"temperature_low 70+¢:   {expensive_wr:.1f}% WR, ${expensive_pnl:.2f} PnL ({len(expensive)} trades)")

    if cheap and expensive:
        print(f"\nConclusion: If cheap <<< expensive, MIN_TRADE_PRICE_CENTS=50 is the move.")
