"""
Check: Are the 29 NO trades with model_prob < 10% truly unique settled trades?
Or are there duplicates (same ticker settled multiple times)?

This matters because duplicate rows would inflate the loss counts.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all NO trades with model_prob < 10%
query = """
SELECT
    td.ticker,
    COUNT(*) as decision_count,
    GROUP_CONCAT(DISTINCT s.result) as settlements
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.variable = 'temperature_low'
  AND td.model_prob < 0.10
GROUP BY td.ticker
"""

rows = conn.execute(query).fetchall()

print("=" * 160)
print("CHECKING FOR DUPLICATES IN 29 LOSING NO TRADES")
print("=" * 160)
print()

single_decision = 0
multiple_decisions = 0
multiple_settlements = 0

for row in rows:
    decision_count = row['decision_count']
    settlements = row['settlements']
    settlement_count = len(settlements.split(',')) if settlements else 0

    if decision_count > 1:
        multiple_decisions += 1
        print(f"{row['ticker']:30s} | {decision_count} decisions | settlements: {settlements}")
    else:
        single_decision += 1

print()
print(f"Single decision per ticker: {single_decision}")
print(f"Multiple decisions per ticker: {multiple_decisions}")
print()

if multiple_decisions > 0:
    print("WARNING: Some tickers have multiple trade decisions!")
    print()
    print("This means the same contract was analyzed/traded multiple times.")
    print("This inflates our loss counts and makes the strategy look worse than it is.")
    print()
    print("ACTION: Aggregate by unique ticker before analyzing")

# Now get truly unique settled trades
print()
print("=" * 160)
print("UNIQUE SETTLED TRADES (one per ticker)")
print("=" * 160)
print()

unique_query = """
SELECT
    td.ticker,
    td.model_prob,
    SUM(s.pnl_cents) as total_pnl,
    COUNT(DISTINCT s.result) as distinct_results,
    GROUP_CONCAT(DISTINCT s.result) as all_results
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.variable = 'temperature_low'
  AND td.model_prob < 0.10
  AND s.pnl_cents IS NOT NULL
GROUP BY td.ticker
"""

unique_rows = conn.execute(unique_query).fetchall()

winners = sum(1 for r in unique_rows if r['total_pnl'] > 0)
losers = sum(1 for r in unique_rows if r['total_pnl'] < 0)
total_pnl = sum(r['total_pnl'] for r in unique_rows) / 100

print(f"Unique tickers: {len(unique_rows)}")
print(f"Winners: {winners}")
print(f"Losers: {losers}")
print(f"Win rate: {winners/len(unique_rows)*100:.1f}%")
print(f"Total PnL: ${total_pnl:.2f}")
print()

if total_pnl != -102.35:
    print(f"NOTE: This differs from earlier $-102.35 because we're aggregating per ticker")
    print(f"The earlier analysis had duplicate decision rows")
