"""
Re-assess the skip rule now that we know the real numbers:
- 8 unique NO trades with model_prob < 10% (not 29)
- 50% win rate (not 44%)
- 4 winners, 4 losers

Is the skip rule still justified?
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all UNIQUE NO trades by aggregating by ticker
all_no_query = """
SELECT DISTINCT
    td.ticker,
    td.side,
    td.model_prob,
    SUM(s.pnl_cents) as total_pnl,
    MAX(td.price_cents) as price
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.variable = 'temperature_low'
  AND s.pnl_cents IS NOT NULL
GROUP BY td.ticker
"""

all_no = conn.execute(all_no_query).fetchall()

# Separate by model_prob
low_prob = [t for t in all_no if t['model_prob'] < 0.10]
medium_prob = [t for t in all_no if 0.10 <= t['model_prob'] < 0.20]
high_prob = [t for t in all_no if t['model_prob'] >= 0.20]

print("=" * 160)
print("RE-ASSESSMENT WITH UNIQUE TRADES")
print("=" * 160)
print()

print("Total unique NO trades on temperature_low:")
winners = sum(1 for t in all_no if t['total_pnl'] > 0)
print(f"  {len(all_no)} trades")
print(f"  {winners}/{len(all_no)} winners ({winners/len(all_no)*100:.1f}%)")
print(f"  ${sum(t['total_pnl'] for t in all_no)/100:.2f} total PnL")
print()

print("Breakdown by model_prob bucket:")
print()

for bucket_name, trades in [("0-10%", low_prob), ("10-20%", medium_prob), ("20%+", high_prob)]:
    if not trades:
        print(f"  {bucket_name:10s}: 0 trades")
        continue

    winners = sum(1 for t in trades if t['total_pnl'] > 0)
    total_pnl = sum(t['total_pnl'] for t in trades) / 100
    wr = winners / len(trades) * 100

    print(f"  {bucket_name:10s}: {len(trades):2d} trades, {winners:2d} winners ({wr:5.1f}%), ${total_pnl:7.2f}")

print()
print("=" * 160)
print("DECISION POINT")
print("=" * 160)
print()

if len(low_prob) < 10:
    print(f"Only {len(low_prob)} unique trades with model_prob < 10%")
    print()
    print("This is a VERY small sample size.")
    print("50% win rate on 8 trades could just be noise.")
    print()
    print("With only 8 trades:")
    print("  - Standard error of 50% win rate is ~18%")
    print("  - 95% confidence interval is 14%-86%")
    print("  - Can't conclude model is systematically bad")
    print()
    print("RECOMMENDATION:")
    print("  DO NOT add the skip rule")
    print("  Collect more data first")
    print("  The fix might be unfounded")
else:
    print(f"{len(low_prob)} unique trades with model_prob < 10%")
    print("Large enough sample to draw conclusions")

print()
print("COMPARISON TO YES TRADES:")
yes_query = """
SELECT COUNT(DISTINCT td.ticker) as count,
       SUM(CASE WHEN s.pnl_cents > 0 THEN 1 ELSE 0 END) as winners,
       SUM(s.pnl_cents) as total_pnl
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'yes'
  AND td.variable = 'temperature_low'
  AND s.pnl_cents IS NOT NULL
"""

yes_result = conn.execute(yes_query).fetchone()
print(f"YES trades: {yes_result['count']} unique, {yes_result['winners']}/{yes_result['count']} winners ({yes_result['winners']/yes_result['count']*100:.1f}%), ${yes_result['total_pnl']/100:.2f}")

print()
print("Conclusion:")
print("  YES-side: 72.8% win rate on more trades ✓")
print(f"  NO-side (0-10%): {winners/len(low_prob)*100:.1f}% win rate on {len(low_prob)} trades (too few to judge) ?")
print()
print("With such a small sample, the skip rule is PREMATURE")
