"""
Check: Are the losing NO-side trades T markets or B markets?

If they're mostly T markets: It's an ensemble miscalibration issue
If they're mostly B markets: It might be an inversion logic issue
"""
import sqlite3
import re
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all NO-side settled trades with negative edges that lost
query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    s.pnl_cents,
    s.result
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.model_edge < 0
  AND s.pnl_cents IS NOT NULL
  AND s.pnl_cents < 0
ORDER BY td.ts
"""

rows = conn.execute(query).fetchall()

print("=" * 160)
print(f"LOSING NO-SIDE TRADES WITH NEGATIVE EDGE ({len(rows)} trades)")
print("=" * 160)
print()

t_markets = []
b_markets = []

for row in rows:
    ticker = row['ticker']
    # Extract market direction from ticker suffix
    match = re.search(r'-([TB])(\d+)$', ticker)
    if match:
        market_type = match.group(1)
        if market_type == 'T':
            t_markets.append(row)
        else:
            b_markets.append(row)

print(f"T MARKETS (YES if temp > threshold): {len(t_markets)} trades")
print(f"B MARKETS (YES if temp < threshold): {len(b_markets)} trades")
print()

if t_markets:
    print("=" * 160)
    print("T MARKET TRADES (losing NO-side with negative edge)")
    print("=" * 160)
    for row in t_markets[:10]:
        print(f"  {row['ticker']:30s} | model={row['model_prob']:5.1%} market={row['market_mid']:5.1%} edge={row['model_edge']:+.3f} | LOST")
    if len(t_markets) > 10:
        print(f"  ... and {len(t_markets) - 10} more")
    print()

if b_markets:
    print("=" * 160)
    print("B MARKET TRADES (losing NO-side with negative edge)")
    print("=" * 160)
    for row in b_markets[:10]:
        print(f"  {row['ticker']:30s} | model={row['model_prob']:5.1%} market={row['market_mid']:5.1%} edge={row['model_edge']:+.3f} | LOST")
    if len(b_markets) > 10:
        print(f"  ... and {len(b_markets) - 10} more")
    print()

print("=" * 160)
print("INTERPRETATION")
print("=" * 160)
print()

if len(t_markets) > len(b_markets):
    print("MOSTLY T MARKETS (above threshold)")
    print("  -> The issue is likely ENSEMBLE MISCALIBRATION")
    print("  -> Model is predicting low temps will be normal/cool")
    print("  -> But they're actually warm/above threshold")
    print("  -> This is NOT a code/inversion bug")
else:
    print("MOSTLY B MARKETS (below threshold)")
    print("  -> The issue might be INVERSION LOGIC")
    print("  -> Need to check if B-market inversion is broken")
print()
