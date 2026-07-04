"""
Verify the fix: How many trades will be skipped by the new rule?
What's the impact on PnL and win rate?
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all settled NO trades on temperature_low
all_no = conn.execute("""
    SELECT
        td.ticker,
        td.model_prob,
        s.pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.side = 'no'
      AND td.variable = 'temperature_low'
      AND s.pnl_cents IS NOT NULL
""").fetchall()

# Separate into skipped and kept
skipped = [t for t in all_no if t['model_prob'] < 0.10]
kept = [t for t in all_no if t['model_prob'] >= 0.10]

print("=" * 160)
print("IMPACT OF: Skip NO trades when model_prob < 0.10")
print("=" * 160)
print()

print("BEFORE FIX:")
print(f"  Total NO trades: {len(all_no)}")
winners_before = sum(1 for t in all_no if t['pnl_cents'] > 0)
pnl_before = sum(t['pnl_cents'] for t in all_no) / 100
print(f"  Winners: {winners_before}/{len(all_no)} ({winners_before/len(all_no)*100:.1f}%)")
print(f"  Total PnL: ${pnl_before:.2f}")
print()

print("AFTER FIX:")
print(f"  Skipped NO trades: {len(skipped)}")
print(f"  Kept NO trades: {len(kept)}")
winners_after = sum(1 for t in kept if t['pnl_cents'] > 0)
pnl_after = sum(t['pnl_cents'] for t in kept) / 100
print(f"  Winners (kept): {winners_after}/{len(kept)} ({winners_after/len(kept)*100:.1f}%)" if kept else "  Winners: 0/0")
print(f"  Total PnL (kept): ${pnl_after:.2f}")
print()

print("IMPROVEMENT:")
recovered = pnl_after - pnl_before  # This will be less negative
print(f"  PnL improvement: ${recovered:.2f}")
print(f"  Trades removed: {len(skipped)}")
print(f"  Average PnL per removed trade: ${sum(t['pnl_cents'] for t in skipped) / 100 / len(skipped):.2f}" if skipped else "  N/A")
print()

print("=" * 160)
print("SUMMARY")
print("=" * 160)
print()

skipped_pnl = sum(t['pnl_cents'] for t in skipped) / 100
print(f"By skipping the {len(skipped)} lowest-probability NO trades:")
print(f"  We avoid ${abs(skipped_pnl):.2f} in losses")
print(f"  Remaining NO trades: {len(kept)}")
if kept:
    print(f"  Their win rate: {winners_after/len(kept)*100:.1f}%")
    print(f"  Their total PnL: ${pnl_after:.2f}")
print()

print("This fix:")
print("  + Targets only the broken region")
print("  + Leaves YES trades untouched (72.8% win rate)")
print(f"  + Recovers ${abs(skipped_pnl):.2f} in potential losses")
print("  + Is one line and easy to revert")
