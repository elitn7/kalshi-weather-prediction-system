"""
Test: What if Kalshi's KXLOWTXXX markets have the OPPOSITE meaning to what we think?

Current assumption:
  KXLOWTATLT71 = T market = YES if low_temp > 71F

Hypothesis to test:
  What if it actually means: YES if low_temp < 71F (below)
  And the "T" just means "threshold at 71", not "above"

This would explain why:
  - Model predicts only 1.2% (low > 71)
  - Bot bets NO (thinking it's betting against that rare event)
  - But then it LOSES (because actually low WAS > 71)
  - Which would mean bot was actually betting YES by mistake
"""

import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get some KXLOWTXXX trades that won and lost
query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    s.result,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.ticker LIKE 'KXLOWT%'
  AND s.pnl_cents IS NOT NULL
ORDER BY td.model_prob, s.result DESC
LIMIT 20
"""

rows = conn.execute(query).fetchall()

print("=" * 180)
print("HYPOTHESIS TEST: Is KXLOWTXXX market direction inverted?")
print("=" * 180)
print()

print("Sample KXLOWTXXX trades (sorted by model_prob, winners first):")
print("-" * 180)

for row in rows:
    side = row['side']
    model = row['model_prob'] * 100
    market = row['market_mid'] * 100
    result = row['result']
    pnl = row['pnl_cents'] / 100

    print(f"{row['ticker']:28s} | side={side:3s} | model={model:5.1f}% | market={market:5.1f}% | {result:4s} ${pnl:7.2f}")

print()
print("=" * 180)
print("ANALYSIS")
print("=" * 180)
print()

# Separate wins and losses
wins = [r for r in rows if r['pnl_cents'] > 0]
losses = [r for r in rows if r['pnl_cents'] < 0]

if wins:
    print(f"WINNING TRADES ({len(wins)}):")
    yes_wins = sum(1 for r in wins if r['side'] == 'yes')
    no_wins = sum(1 for r in wins if r['side'] == 'no')
    print(f"  YES side: {yes_wins} wins")
    print(f"  NO side: {no_wins} wins")
    if yes_wins > no_wins:
        print(f"  -> YES side is winning more often")
    else:
        print(f"  -> NO side is winning more often")
    print()

if losses:
    print(f"LOSING TRADES ({len(losses)}):")
    yes_losses = sum(1 for r in losses if r['side'] == 'yes')
    no_losses = sum(1 for r in losses if r['side'] == 'no')
    print(f"  YES side: {yes_losses} losses")
    print(f"  NO side: {no_losses} losses")
    if yes_losses > no_losses:
        print(f"  -> YES side is losing more often")
    else:
        print(f"  -> NO side is losing more often")
    print()

# Check correlation
print("=" * 180)
print("PATTERN CHECK")
print("=" * 180)
print()

yes_trades = [r for r in rows if r['side'] == 'yes']
no_trades = [r for r in rows if r['side'] == 'no']

if yes_trades:
    yes_winners = sum(1 for r in yes_trades if r['pnl_cents'] > 0)
    yes_wr = yes_winners / len(yes_trades) * 100
    print(f"YES side: {yes_winners}/{len(yes_trades)} wins ({yes_wr:.1f}%)")

if no_trades:
    no_winners = sum(1 for r in no_trades if r['pnl_cents'] > 0)
    no_wr = no_winners / len(no_trades) * 100
    print(f"NO side: {no_winners}/{len(no_trades)} wins ({no_wr:.1f}%)")
print()

print("IF market direction is CORRECT:")
print("  Both should be ~50% since edge varies")
print()
print("IF market direction is INVERTED:")
print("  One side should be winning WAY MORE than the other")
print("  Because one side would be systematically backwards")
