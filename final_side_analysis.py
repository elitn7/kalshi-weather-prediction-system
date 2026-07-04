"""
Final analysis for launch decision:

Of ALL temperature_low trades with price >= 50¢ (the filtered set),
what's the win rate and PnL by SIDE?

This will show whether NO trades are actually broken
or whether the problem was just low-quality trades
that the 50¢ filter removed.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all UNIQUE temperature_low trades with price >= 50¢
query = """
SELECT DISTINCT
    td.ticker,
    td.side,
    td.variable,
    td.price_cents,
    td.model_prob,
    SUM(s.pnl_cents) as total_pnl,
    MAX(td.ts) as trade_date
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.variable = 'temperature_low'
  AND td.price_cents >= 50
  AND s.pnl_cents IS NOT NULL
GROUP BY td.ticker
"""

rows = conn.execute(query).fetchall()

# Separate by side
yes_trades = [r for r in rows if r['side'] == 'yes']
no_trades = [r for r in rows if r['side'] == 'no']

print("=" * 160)
print("FINAL ANALYSIS: Trades that Survive Current Filters")
print("=" * 160)
print()
print("Filters applied:")
print("  - variable = temperature_low")
print("  - price_cents >= 50")
print("  - hourly disabled (already in data)")
print("  - temperature_high disabled (already in data)")
print()

print("=" * 160)
print("OVERALL PERFORMANCE")
print("=" * 160)
print()

total_trades = len(rows)
total_winners = sum(1 for r in rows if r['total_pnl'] > 0)
total_pnl = sum(r['total_pnl'] for r in rows) / 100

print(f"Total unique trades: {total_trades}")
print(f"Winners: {total_winners}/{total_trades} ({total_winners/total_trades*100:.1f}%)")
print(f"Total PnL: ${total_pnl:.2f}")
print()

print("=" * 160)
print("BREAKDOWN BY SIDE")
print("=" * 160)
print()

print(f"{'Side':6s} | {'Trades':8s} | {'Winners':8s} | {'Win%':7s} | {'Total PnL':12s} | {'Avg PnL':10s}")
print("-" * 160)

for side_name, trades in [("YES", yes_trades), ("NO", no_trades)]:
    if not trades:
        print(f"{side_name:6s} | {'0':8s} | {'0':8s} | {'N/A':>7s} | {'$0.00':>11s} | {'N/A':>9s}")
        continue

    count = len(trades)
    winners = sum(1 for t in trades if t['total_pnl'] > 0)
    wr = winners / count * 100
    total_pnl_side = sum(t['total_pnl'] for t in trades) / 100
    avg_pnl = total_pnl_side / count

    print(f"{side_name:6s} | {count:8d} | {winners:8d} | {wr:6.1f}% | ${total_pnl_side:10.2f} | ${avg_pnl:9.2f}")

print()

print("=" * 160)
print("INTERPRETATION")
print("=" * 160)
print()

yes_wr = sum(1 for t in yes_trades if t['total_pnl'] > 0) / len(yes_trades) * 100 if yes_trades else 0
no_wr = sum(1 for t in no_trades if t['total_pnl'] > 0) / len(no_trades) * 100 if no_trades else 0

print(f"YES win rate: {yes_wr:.1f}%")
print(f"NO win rate: {no_wr:.1f}%")
print()

if abs(yes_wr - no_wr) < 10:
    print("CONCLUSION: NO trades are performing similarly to YES trades")
    print("  The side itself is not the problem")
    print("  The low-quality NO trades were filtered out by price floor")
    print()
    print("  RECOMMENDATION: Keep NO trades enabled")
else:
    print(f"CONCLUSION: Significant performance gap of {abs(yes_wr - no_wr):.1f} percentage points")
    print("  NO trades are consistently underperforming YES trades")
    print("  Even after filtering for price >= 50¢")
    print()
    print("  RECOMMENDATION: Consider adding side-specific rules")

print()
print("=" * 160)
print("LAUNCH READINESS")
print("=" * 160)
print()

print("Configuration to deploy:")
print("  ✓ temperature_high: DISABLED")
print("  ✓ hourly trading: DISABLED")
print("  ✓ MIN_TRADE_PRICE_CENTS: 50")
print("  ✓ MAX_MODEL_MARKET_DISAGREEMENT: 0.50")
print("  ✓ MIN_MODEL_EDGE_DAILY: 0.15")
print("  ✓ NO trades: ENABLED (pending side analysis)")
print()

print("Post-launch monitoring:")
print("  - Track YES win rate (should be ~75%)")
print("  - Track NO win rate (should be >60% if price filter worked)")
print("  - If NO drops below 50%, disable it")
