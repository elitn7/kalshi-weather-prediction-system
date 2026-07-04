"""
Step 1: Audit NO-side math completely
For every NO trade, verify the probability calculations are correct
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    s.pnl_cents,
    s.result,
    DATE(td.ts) as trade_date
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND s.pnl_cents IS NOT NULL
ORDER BY td.ts
LIMIT 50
"""

rows = conn.execute(query).fetchall()

print("=" * 160)
print("STEP 1: NO-SIDE MATH AUDIT")
print("=" * 160)
print()
print(f"{'Ticker':25s} | {'Model':7s} | {'Market':7s} | {'Edge':7s} | {'Model_NO':8s} | {'Market_NO':9s} | {'Edge_NO':8s} | Result | PnL")
print("-" * 160)

for row in rows:
    model_prob = row['model_prob']
    market_yes = row['market_mid']
    market_no = 1.0 - market_yes

    # What the model thinks about NO side
    model_no = 1.0 - model_prob

    # Raw edge calculations
    edge_yes = model_prob - market_yes
    edge_no = model_no - market_no

    # What's being used (from the database)
    stored_edge = row['model_edge']

    pnl = row['pnl_cents'] / 100 if row['pnl_cents'] else 0
    result = row['result'] or '?'

    print(f"{row['ticker']:25s} | {model_prob:6.1%} | {market_yes:6.1%} | {stored_edge:+6.2%} | {model_no:+7.1%} | {market_no:+8.1%} | {edge_no:+7.2%} | {result:6s} | ${pnl:7.2f}")

print()
print("KEY QUESTIONS:")
print("  1. Is edge_no calculation correct? (should be model_no - market_no)")
print("  2. Are the NO trades with very high edge_no losing?")
print("  3. Is the model_edge in DB actually the YES-side edge, not NO-side?")
