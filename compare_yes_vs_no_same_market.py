"""
Final test: For the SAME market (same threshold, date, location),
do we have both YES and NO trades?

If yes: Compare their performance and see if there's a pattern.
If NO: One side is never traded, which might be the real insight.
"""
import sqlite3
from collections import defaultdict
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all temperature_low trades (settled), group by date and city
query = """
SELECT
    DATE(td.ts) as trade_date,
    td.station,
    td.threshold,
    td.variable,
    td.side,
    td.model_prob,
    td.market_mid,
    s.pnl_cents,
    s.result
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.variable = 'temperature_low'
  AND s.pnl_cents IS NOT NULL
ORDER BY trade_date, td.station
"""

rows = conn.execute(query).fetchall()

# Group by (date, station, threshold)
markets = defaultdict(list)
for row in rows:
    key = (row['trade_date'], row['station'], row['threshold'])
    markets[key].append(row)

print("=" * 200)
print("COMPARING YES VS NO FOR SAME MARKETS")
print("=" * 200)
print()

same_market_both_sides = 0
yes_only = 0
no_only = 0

for (date, station, threshold), trades in sorted(markets.items()):
    sides = set(t['side'] for t in trades)

    if len(sides) == 2:  # Both YES and NO traded
        same_market_both_sides += 1
        yes_trades = [t for t in trades if t['side'] == 'yes']
        no_trades = [t for t in trades if t['side'] == 'no']

        yes_wins = sum(1 for t in yes_trades if t['pnl_cents'] > 0)
        no_wins = sum(1 for t in no_trades if t['pnl_cents'] > 0)

        yes_wr = yes_wins / len(yes_trades) * 100 if yes_trades else 0
        no_wr = no_wins / len(no_trades) * 100 if no_trades else 0

        if yes_wr > 60 or no_wr > 60:  # Show when one side is strong
            side_str = "YES better" if yes_wr > no_wr else "NO better"
            print(f"{date} {station:6s} T{threshold:5.0f} | YES {yes_wr:5.1f}% ({len(yes_trades):2d}), NO {no_wr:5.1f}% ({len(no_trades):2d}) | {side_str}")
    elif 'yes' in sides:
        yes_only += 1
    else:
        no_only += 1

print()
print(f"Markets with both YES and NO: {same_market_both_sides}")
print(f"Markets with only YES: {yes_only}")
print(f"Markets with only NO: {no_only}")
print()

if same_market_both_sides > 0:
    print("KEY INSIGHT:")
    print("  If YES and NO trades on the same market show different win rates,")
    print("  it means one side's logic is wrong")
    print()
    print("  If they show similar win rates,")
    print("  it means the ensemble is just bad for that market")
else:
    print("KEY INSIGHT:")
    print("  Most markets only have trades from ONE side (not both)")
    print()
    print("  This means:")
    print("    - For some markets, model_edge is always positive -> YES trades")
    print("    - For other markets, model_edge is always negative -> NO trades")
    print()
    print("  This could explain the discrepancy:")
    print("    - YES trades (67/92 = 72.8%): model is good")
    print("    - NO trades (11/25 = 44%): model is bad")
    print()
    print("  The ensemble might just be WORSE at predicting low temperatures")
    print("  that the market prices as undervalued (low probability)")
