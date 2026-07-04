"""
Step 2: Analyze settled YES vs NO separately with win rates by edge bucket
Step 3: Check model calibration by probability bucket
"""
import sqlite3
from collections import defaultdict
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

print("=" * 140)
print("STEP 2: YES vs NO PERFORMANCE")
print("=" * 140)
print()

# Get all settled trades
query = """
SELECT
    td.side,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    s.pnl_cents,
    s.result
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND s.pnl_cents IS NOT NULL
"""

rows = conn.execute(query).fetchall()

# Separate by side
yes_trades = [r for r in rows if r['side'] == 'yes']
no_trades = [r for r in rows if r['side'] == 'no']

def summarize(trades, side_name):
    if not trades:
        print(f"{side_name}: No trades")
        return

    winners = sum(1 for t in trades if t['pnl_cents'] > 0)
    losers = sum(1 for t in trades if t['pnl_cents'] < 0)
    total = len(trades)
    pnl = sum(t['pnl_cents'] for t in trades) / 100
    wr = winners / total * 100 if total > 0 else 0
    avg_edge = sum(t['model_edge'] for t in trades) / total

    print(f"{side_name:6s}: {total:3d} trades | {winners:3d} wins ({wr:5.1f}%) | ${pnl:8.2f} | avg_edge={avg_edge:+.4f}")

summarize(yes_trades, "YES")
summarize(no_trades, "NO")

print()
print("=" * 140)
print("STEP 2B: NO TRADES BY EDGE BUCKET (directional edge)")
print("=" * 140)
print()

# For NO trades, the directional_edge is calculated as -model_edge
# So we need to calculate it the same way
no_buckets = defaultdict(list)

for t in no_trades:
    # For NO trades, directional edge = -model_edge (since best_side would be "no" when edge < 0)
    directional_edge = -t['model_edge']

    if directional_edge < 0.15:
        bucket = "0.00-0.15"
    elif directional_edge < 0.25:
        bucket = "0.15-0.25"
    elif directional_edge < 0.40:
        bucket = "0.25-0.40"
    else:
        bucket = "0.40+"

    no_buckets[bucket].append(t)

for bucket in ["0.00-0.15", "0.15-0.25", "0.25-0.40", "0.40+"]:
    trades = no_buckets[bucket]
    if trades:
        winners = sum(1 for t in trades if t['pnl_cents'] > 0)
        total = len(trades)
        wr = winners / total * 100 if total > 0 else 0
        pnl = sum(t['pnl_cents'] for t in trades) / 100
        print(f"{bucket:10s}: {total:3d} trades | {winners:3d} wins ({wr:5.1f}%) | ${pnl:8.2f}")

print()
print("=" * 140)
print("STEP 3: MODEL CALIBRATION BY PROBABILITY BUCKET")
print("=" * 140)
print("Grouping all settled trades by model_prob to check if model is miscalibrated")
print()

prob_buckets = defaultdict(list)
for t in rows:
    model_p = t['model_prob']

    if model_p < 0.10:
        bucket = "0-10%"
    elif model_p < 0.20:
        bucket = "10-20%"
    elif model_p < 0.30:
        bucket = "20-30%"
    elif model_p < 0.40:
        bucket = "30-40%"
    elif model_p < 0.50:
        bucket = "40-50%"
    elif model_p < 0.60:
        bucket = "50-60%"
    elif model_p < 0.70:
        bucket = "60-70%"
    elif model_p < 0.80:
        bucket = "70-80%"
    elif model_p < 0.90:
        bucket = "80-90%"
    else:
        bucket = "90-100%"

    prob_buckets[bucket].append(t)

print(f"{'Model Prob':12s} | {'Trades':6s} | {'Wins':6s} | {'Win%':7s} | {'PnL':10s} | Expected* | Calibrated?")
print("-" * 140)

for bucket in ["0-10%", "10-20%", "20-30%", "30-40%", "40-50%", "50-60%", "60-70%", "70-80%", "80-90%", "90-100%"]:
    trades = prob_buckets[bucket]
    if not trades:
        continue

    winners = sum(1 for t in trades if t['pnl_cents'] > 0)
    total = len(trades)
    wr = winners / total * 100 if total > 0 else 0
    pnl = sum(t['pnl_cents'] for t in trades) / 100

    # Extract the midpoint of the bucket for expected win rate
    bucket_low = int(bucket.split('-')[0])
    bucket_high = int(bucket.split('%')[0].split('-')[1])
    expected_wr = (bucket_low + bucket_high) / 2

    calibrated = "OK" if abs(wr - expected_wr) < 15 else "BAD"

    print(f"{bucket:12s} | {total:6d} | {winners:6d} | {wr:6.1f}% | ${pnl:8.2f} | {expected_wr:7.0f}% | {calibrated}")

print()
print("* Expected win rate = bucket midpoint")
print("  If model is well-calibrated, actual WR should be close to expected")
