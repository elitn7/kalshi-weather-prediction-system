#!/usr/bin/env python3
"""Analyze trade snapshots to find true edge drivers (not just correlation with price)."""

import sqlite3
from collections import defaultdict

conn = sqlite3.connect('weather.db')
conn.row_factory = sqlite3.Row
cursor = conn.cursor()

# Get all snapshots from frozen restart onwards
cursor.execute("""
SELECT *
FROM trade_snapshots
WHERE settlement_ts >= '2026-06-13'
ORDER BY settlement_ts
""")

snapshots = cursor.fetchall()
print(f"Total snapshots: {len(snapshots)}\n")

if len(snapshots) < 20:
    print("Not enough data yet. Collect at least 50 trades before analyzing.")
    conn.close()
    exit()

# ============================================================================
# ANALYSIS 1: Price bucket × Side
# ============================================================================
print("="*120)
print("ANALYSIS 1: Price Bucket × Side")
print("="*120)

price_side_data = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0})

for snap in snapshots:
    entry = snap['entry_price_cents']
    side = snap['side']
    result = snap['result']
    pnl = snap['pnl_cents']

    if entry < 50:
        bucket = '40-50c'
    elif entry < 60:
        bucket = '50-60c'
    elif entry < 70:
        bucket = '60-70c'
    elif entry < 80:
        bucket = '70-80c'
    else:
        bucket = '80-90c'

    key = (bucket, side)
    price_side_data[key]['wins'] += (1 if result == 'win' else 0)
    price_side_data[key]['losses'] += (1 if result == 'loss' else 0)
    price_side_data[key]['pnl'] += pnl

# Print by bucket
for bucket in ['40-50c', '50-60c', '60-70c', '70-80c', '80-90c']:
    yes_stats = price_side_data[(bucket, 'yes')]
    no_stats = price_side_data[(bucket, 'no')]

    yes_wr = yes_stats['wins'] / (yes_stats['wins'] + yes_stats['losses']) * 100 if (yes_stats['wins'] + yes_stats['losses']) > 0 else 0
    no_wr = no_stats['wins'] / (no_stats['wins'] + no_stats['losses']) * 100 if (no_stats['wins'] + no_stats['losses']) > 0 else 0

    if (yes_stats['wins'] + yes_stats['losses']) > 0 or (no_stats['wins'] + no_stats['losses']) > 0:
        print(f"\n{bucket}:")
        if (yes_stats['wins'] + yes_stats['losses']) > 0:
            print(f"  YES: {yes_stats['wins']}W / {yes_stats['losses']}L ({yes_wr:5.1f}%) | ${yes_stats['pnl']/100:+8.2f}")
        if (no_stats['wins'] + no_stats['losses']) > 0:
            print(f"  NO:  {no_stats['wins']}W / {no_stats['losses']}L ({no_wr:5.1f}%) | ${no_stats['pnl']/100:+8.2f}")

# ============================================================================
# ANALYSIS 2: Disagreement bucket × Side
# ============================================================================
print(f"\n\n{'='*120}")
print("ANALYSIS 2: Disagreement Bucket × Side")
print("="*120)

disagree_side_data = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0})

for snap in snapshots:
    disagree = snap['disagreement'] or 0.0
    side = snap['side']
    result = snap['result']
    pnl = snap['pnl_cents']

    if disagree < 0.10:
        bucket = '0.00-0.10'
    elif disagree < 0.20:
        bucket = '0.10-0.20'
    elif disagree < 0.30:
        bucket = '0.20-0.30'
    elif disagree < 0.40:
        bucket = '0.30-0.40'
    else:
        bucket = '0.40+'

    key = (bucket, side)
    disagree_side_data[key]['wins'] += (1 if result == 'win' else 0)
    disagree_side_data[key]['losses'] += (1 if result == 'loss' else 0)
    disagree_side_data[key]['pnl'] += pnl

# Print by disagreement bucket
for bucket in ['0.00-0.10', '0.10-0.20', '0.20-0.30', '0.30-0.40', '0.40+']:
    yes_stats = disagree_side_data[(bucket, 'yes')]
    no_stats = disagree_side_data[(bucket, 'no')]

    yes_wr = yes_stats['wins'] / (yes_stats['wins'] + yes_stats['losses']) * 100 if (yes_stats['wins'] + yes_stats['losses']) > 0 else 0
    no_wr = no_stats['wins'] / (no_stats['wins'] + no_stats['losses']) * 100 if (no_stats['wins'] + no_stats['losses']) > 0 else 0

    if (yes_stats['wins'] + yes_stats['losses']) > 0 or (no_stats['wins'] + no_stats['losses']) > 0:
        print(f"\n{bucket}:")
        if (yes_stats['wins'] + yes_stats['losses']) > 0:
            print(f"  YES: {yes_stats['wins']}W / {yes_stats['losses']}L ({yes_wr:5.1f}%) | ${yes_stats['pnl']/100:+8.2f}")
        if (no_stats['wins'] + no_stats['losses']) > 0:
            print(f"  NO:  {no_stats['wins']}W / {no_stats['losses']}L ({no_wr:5.1f}%) | ${no_stats['pnl']/100:+8.2f}")

# ============================================================================
# ANALYSIS 3: City-level performance
# ============================================================================
print(f"\n\n{'='*120}")
print("ANALYSIS 3: City Performance (All Sides)")
print("="*120)

city_data = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0})

for snap in snapshots:
    city = snap['city'] or 'Unknown'
    result = snap['result']
    pnl = snap['pnl_cents']

    city_data[city]['wins'] += (1 if result == 'win' else 0)
    city_data[city]['losses'] += (1 if result == 'loss' else 0)
    city_data[city]['pnl'] += pnl

cities_sorted = sorted(city_data.items(), key=lambda x: x[1]['pnl'], reverse=True)
print(f"\n{'City':<15} {'Trades':>8} {'Win %':>8} {'P&L':>12}")
print(f"{'-'*50}")
for city, stats in cities_sorted:
    wr = stats['wins'] / (stats['wins'] + stats['losses']) * 100 if (stats['wins'] + stats['losses']) > 0 else 0
    print(f"{city:<15} {stats['wins'] + stats['losses']:>8} {wr:>7.1f}% ${stats['pnl']/100:>11.2f}")

# ============================================================================
# SUMMARY
# ============================================================================
print(f"\n\n{'='*120}")
print("SUMMARY")
print("="*120)

total_wins = sum(1 for s in snapshots if s['result'] == 'win')
total_losses = sum(1 for s in snapshots if s['result'] == 'loss')
total_pnl = sum(s['pnl_cents'] for s in snapshots)
avg_win = sum(s['pnl_cents'] for s in snapshots if s['result'] == 'win') / total_wins if total_wins > 0 else 0
avg_loss = sum(s['pnl_cents'] for s in snapshots if s['result'] == 'loss') / total_losses if total_losses > 0 else 0

print(f"\nTotal trades: {len(snapshots)}")
print(f"Win rate: {total_wins / len(snapshots) * 100:.1f}% ({total_wins}W / {total_losses}L)")
print(f"Total P&L: ${total_pnl/100:+.2f}")
print(f"Avg win: ${avg_win/100:+.2f}")
print(f"Avg loss: ${avg_loss/100:+.2f}")
print(f"Risk/reward ratio: {abs(avg_loss/avg_win):.2f}x" if avg_win != 0 else "N/A")

print(f"\nKey insight to test next: Is the problem caused by")
print(f"  - A specific side (YES vs NO)?")
print(f"  - A specific disagreement range?")
print(f"  - A specific city?")
print(f"\nDo NOT add filters until you have clear evidence.")

conn.close()
