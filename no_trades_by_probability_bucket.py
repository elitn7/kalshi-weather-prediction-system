"""
Analyze NO trades by model probability bucket.

This will show if the disaster is concentrated in one region
(e.g., model_prob < 10%) or spread across all low probabilities.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all settled NO trades on temperature_low
query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    s.pnl_cents,
    s.result
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.variable = 'temperature_low'
  AND s.pnl_cents IS NOT NULL
ORDER BY td.model_prob
"""

rows = conn.execute(query).fetchall()

print("=" * 160)
print("NO-SIDE TEMPERATURE_LOW TRADES BY PROBABILITY BUCKET")
print("=" * 160)
print()

# Group by probability bucket
buckets = {
    "0-5%": [],
    "5-10%": [],
    "10-20%": [],
    "20%+": [],
}

for row in rows:
    prob = row['model_prob']
    if prob < 0.05:
        buckets["0-5%"].append(row)
    elif prob < 0.10:
        buckets["5-10%"].append(row)
    elif prob < 0.20:
        buckets["10-20%"].append(row)
    else:
        buckets["20%+"].append(row)

# Analyze each bucket
print(f"{'Bucket':10s} | {'Count':6s} | {'Wins':6s} | {'WR%':7s} | {'Total PnL':10s} | {'Avg PnL':10s}")
print("-" * 160)

for bucket_name in ["0-5%", "5-10%", "10-20%", "20%+"]:
    trades = buckets[bucket_name]
    if not trades:
        print(f"{bucket_name:10s} | {'0':6s} | {'0':6s} | {'N/A':>7s} | {'$0.00':>10s} | {'N/A':>10s}")
        continue

    count = len(trades)
    wins = sum(1 for t in trades if t['pnl_cents'] > 0)
    wr = wins / count * 100
    total_pnl = sum(t['pnl_cents'] for t in trades) / 100
    avg_pnl = total_pnl / count

    print(f"{bucket_name:10s} | {count:6d} | {wins:6d} | {wr:6.1f}% | ${total_pnl:9.2f} | ${avg_pnl:9.2f}")

print()

print("=" * 160)
print("ANALYSIS")
print("=" * 160)
print()

# Find where losses are concentrated
losses_by_bucket = {}
for bucket_name, trades in buckets.items():
    if trades:
        total_pnl = sum(t['pnl_cents'] for t in trades) / 100
        losses_by_bucket[bucket_name] = total_pnl

print("Loss distribution:")
for bucket, pnl in sorted(losses_by_bucket.items(), key=lambda x: x[1]):
    print(f"  {bucket:10s}: ${pnl:8.2f}")
print()

# Calculate concentration
zero_to_five = losses_by_bucket.get("0-5%", 0)
total_loss = sum(losses_by_bucket.values())
if total_loss != 0:
    concentration = zero_to_five / total_loss * 100
    print(f"Losses in 0-5% bucket: {concentration:.1f}% of total NO losses")
    print()

print("RECOMMENDATION:")
print()
if concentration > 70:
    print("The disaster is CONCENTRATED in 0-5% bucket.")
    print("Safe fix: Skip NO trades when model_prob < 0.05 or < 0.10")
    print()
    print("This will:")
    print("  - Not touch YES trades")
    print("  - Only remove the clearly broken NO trades")
    print("  - Be easy to revert if needed")
else:
    print("The disaster is SPREAD across all probability ranges.")
    print("Not as surgical a problem - may need broader fix")
print()

# Show specific examples
print("=" * 160)
print("SAMPLE TRADES FROM WORST BUCKET")
print("=" * 160)
print()

worst_bucket = "0-5%"
worst_trades = sorted(buckets[worst_bucket], key=lambda t: t['pnl_cents'])[:5]

for t in worst_trades:
    print(f"  {t['ticker']:30s} | model={t['model_prob']*100:4.1f}% | market={t['market_mid']*100:5.1f}% | {t['result']:4s} | ${t['pnl_cents']/100:7.2f}")
