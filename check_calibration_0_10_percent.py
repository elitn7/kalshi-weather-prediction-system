"""
Statistical calibration check for 0-10% probability trades.

For model to be well-calibrated:
  Trades predicted at X% should win approximately X% of the time.

This script groups all settled trades by model probability
and shows actual win rate vs expected.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all settled trades with model_prob 0-10%
query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    s.result,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.model_prob < 0.10
  AND s.pnl_cents IS NOT NULL
ORDER BY td.model_prob, td.side
"""

rows = conn.execute(query).fetchall()

print("=" * 180)
print(f"CALIBRATION CHECK: 0-10% PROBABILITY TRADES (n={len(rows)})")
print("=" * 180)
print()

print("DISTRIBUTION BY SIDE:")
yes_trades = [r for r in rows if r['side'] == 'yes']
no_trades = [r for r in rows if r['side'] == 'no']
print(f"  YES trades: {len(yes_trades)}")
print(f"  NO trades: {len(no_trades)}")
print()

print("=" * 180)
print("YES-SIDE TRADES (model_prob < 10%)")
print("=" * 180)
if yes_trades:
    winners = sum(1 for t in yes_trades if t['pnl_cents'] > 0)
    total = len(yes_trades)
    win_rate = winners / total * 100
    print(f"Total: {total}")
    print(f"Winners: {winners}")
    print(f"Win rate: {win_rate:.1f}%")
    print()
    print(f"Expected: ~5% (midpoint of 0-10% bucket)")
    print(f"Actual: {win_rate:.1f}%")
    if win_rate > 5:
        print(f"Status: BETTER than expected by {win_rate - 5:.1f}%")
    else:
        print(f"Status: WORSE than expected by {5 - win_rate:.1f}%")
else:
    print("No YES trades in this bucket")
print()

print("=" * 180)
print("NO-SIDE TRADES (model_prob < 10%)")
print("=" * 180)
if no_trades:
    winners = sum(1 for t in no_trades if t['pnl_cents'] > 0)
    total = len(no_trades)
    win_rate = winners / total * 100
    print(f"Total: {total}")
    print(f"Winners: {winners}")
    print(f"Win rate: {win_rate:.1f}%")
    print()
    print(f"Expected: ~95% (1 - 5%, since model says 5% for YES)")
    print(f"Actual: {win_rate:.1f}%")
    if win_rate > 90:
        print(f"Status: REASONABLE")
    else:
        print(f"Status: WAY TOO LOW - should be ~95%, got {win_rate:.1f}%")
        print()
        print("This is the smoking gun:")
        print(f"  Model predicts: 5% for YES, 95% for NO")
        print(f"  Actual result: NO wins only {win_rate:.1f}% of time")
        print(f"  Discrepancy: {95 - win_rate:.1f}% points")
        print()
        if win_rate < 50:
            print(f"HYPOTHESIS: _daily_prob is INVERTED")
            print(f"  If _daily_prob returns P(low < threshold) instead of P(low > threshold):")
            print(f"    Model thinks: NO has 5% chance (low > threshold)")
            print(f"    Actually is: YES has ~{win_rate:.0f}% chance (low > threshold)")
            print(f"    -> Everything would be backwards, which matches observed 44.8% win rate")
else:
    print("No NO trades in this bucket")
print()

print("=" * 180)
print("INDIVIDUAL SAMPLE: NO-SIDE TRADES")
print("=" * 180)
if no_trades:
    for i, t in enumerate(no_trades[:5]):
        result = "WIN" if t['pnl_cents'] > 0 else "LOSS"
        print(f"  {t['ticker']:30s} | model={t['model_prob']:5.1%} | {result:4s} ${t['pnl_cents']/100:7.2f}")
    if len(no_trades) > 5:
        print(f"  ... and {len(no_trades) - 5} more")
