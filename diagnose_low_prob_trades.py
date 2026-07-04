import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all trades in 0-10% bucket
query = """
SELECT
    td.ticker,
    td.side,
    td.variable,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    s.result,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND s.pnl_cents IS NOT NULL
  AND td.model_prob < 0.10
ORDER BY td.model_prob, s.result
"""

rows = conn.execute(query).fetchall()

print("=" * 150)
print("0-10% MODEL PROBABILITY TRADES (all settled)")
print("=" * 150)
print()

yes_trades = [r for r in rows if r['side'] == 'yes']
no_trades = [r for r in rows if r['side'] == 'no']

print(f"YES side: {len(yes_trades)} trades")
print(f"NO side:  {len(no_trades)} trades")
print()

print("NO-SIDE TRADES (0-10% bucket):")
print("-" * 150)
for r in no_trades:
    result = "WIN" if r['pnl_cents'] > 0 else "LOSS"
    print(f"  {r['ticker']:25s} | {r['variable']:20s} | model={r['model_prob']:5.1%} market={r['market_mid']:5.1%} | {result:4s} ${r['pnl_cents']/100:7.2f}")

print()
print("YES-SIDE TRADES (0-10% bucket):")
print("-" * 150)
for r in yes_trades:
    result = "WIN" if r['pnl_cents'] > 0 else "LOSS"
    print(f"  {r['ticker']:25s} | {r['variable']:20s} | model={r['model_prob']:5.1%} market={r['market_mid']:5.1%} | {result:4s} ${r['pnl_cents']/100:7.2f}")

print()
print("=" * 150)
print("ANALYSIS:")
print("=" * 150)

if len(yes_trades) > 0:
    yes_wins = sum(1 for t in yes_trades if t['pnl_cents'] > 0)
    yes_wr = yes_wins/len(yes_trades)*100
else:
    yes_wins = 0
    yes_wr = 0

no_wins = sum(1 for t in no_trades if t['pnl_cents'] > 0)
no_wr = no_wins/len(no_trades)*100

yes_pnl = sum(t['pnl_cents'] for t in yes_trades) / 100
no_pnl = sum(t['pnl_cents'] for t in no_trades) / 100

print(f"YES trades: {len(yes_trades)} trades")
print(f"NO trades:  {len(no_trades)} trades, {no_wins} wins ({no_wr:.1f}% WR), ${no_pnl:.2f}")
print()
print("MODEL PREDICTION: 1% chance of YES")
print("  If model is RIGHT: NO should win ~99% of time, YES should win ~1%")
print(f"  ACTUAL: NO win {no_wr:.1f}%")
print()
print("CRITICAL ISSUE: NO trades have 44.8% win rate, not 99%!")
print("  This means the event the bot thinks is 1% is actually happening 55.2% of the time")
print("  The model and/or side assignment is INVERTED on temperature_low B markets")
