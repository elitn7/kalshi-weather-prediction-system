"""
Mathematical proof using settlement results.

If we know:
- What the model predicted (in database)
- What the market priced it at
- What actually happened (settlement)

We can work backwards to determine which direction the model was using.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get losing NO-side trades where model_prob is very low (1-5%)
trades = conn.execute("""
    SELECT
        td.ticker,
        td.variable,
        td.threshold,
        td.model_prob,
        td.market_mid,
        td.side,
        s.result,
        s.pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.side = 'no'
      AND td.variable = 'temperature_low'
      AND td.model_prob < 0.05
      AND s.pnl_cents IS NOT NULL
    ORDER BY s.result DESC, s.pnl_cents
""").fetchall()

print("=" * 200)
print("MATHEMATICAL DIRECTION PROOF")
print("=" * 200)
print()

print("Setup:")
print("  All trades: NO-side bets on temperature_low")
print("  All have very low model_prob (1-5%)")
print("  Model predicted: YES has ~2.5%, NO has ~97.5%")
print()

# Separate wins and losses
wins = [t for t in trades if t['pnl_cents'] > 0]
losses = [t for t in trades if t['pnl_cents'] < 0]

print(f"Results: {len(wins)} wins, {len(losses)} losses")
print()

if losses:
    print("=" * 200)
    print("LOSING NO TRADES (model predicted 97.5% for NO, but NO lost)")
    print("=" * 200)
    print()
    for t in losses[:5]:
        print(f"{t['ticker']:30s} | model_prob={t['model_prob']*100:4.1f}% | result={t['result']}")
    print()
    print("What this means:")
    print("  Bot bet NO (expecting 97.5% win)")
    print("  Settlement came back LOSS (meaning YES event happened)")
    print()
    print("Interpretation 1: If model_prob = P(low > threshold)")
    print("  Model said: Only 2.5% chance low > threshold")
    print("  Actually: Low temp DID exceed threshold (the rare event happened)")
    print("  -> Ensemble just got the forecast badly wrong")
    print()
    print("Interpretation 2: If model_prob = P(low <= threshold)")
    print("  Model said: Only 2.5% chance low <= threshold, 97.5% chance low > threshold")
    print("  Model would have bet YES (97.5% edge)")
    print("  But bot bet NO -> there's an inversion bug")
    print()

if wins:
    print("=" * 200)
    print("WINNING NO TRADES (model predicted 97.5% for NO, and NO won)")
    print("=" * 200)
    print()
    for t in wins[:5]:
        print(f"{t['ticker']:30s} | model_prob={t['model_prob']*100:4.1f}% | result={t['result']}")
    print()
    print("What this means:")
    print("  Bot bet NO (expecting 97.5% win)")
    print("  Settlement came back WIN (YES event did NOT happen)")
    print()
    print("Interpretation 1: If model_prob = P(low > threshold)")
    print("  Model said: Only 2.5% chance low > threshold")
    print("  Actually: Low temp stayed below threshold (as expected)")
    print("  -> This matches! Model was right.")
    print()
    print("Interpretation 2: If model_prob = P(low <= threshold)")
    print("  Model said: Only 2.5% chance low <= threshold")
    print("  Actually: Low temp stayed below threshold (99% of the time it would)")
    print("  -> This is coincidence, doesn't match the 2.5% prediction")
    print()

print("=" * 200)
print("VERDICT")
print("=" * 200)
print()

if wins and losses:
    win_rate = len(wins) / (len(wins) + len(losses)) * 100
    print(f"NO-side win rate: {win_rate:.1f}%")
    print()

    if win_rate > 80:
        print("CONCLUSION: Model direction is CORRECT")
        print("  -> P(low > threshold) interpretation is right")
        print("  -> Comparison operator > is CORRECT")
        print("  -> The ensemble is just badly miscalibrated")
    elif win_rate < 30:
        print("CONCLUSION: Model direction is INVERTED")
        print("  -> _daily_prob must be returning P(low < threshold)")
        print("  -> Comparison operator should be < not >")
        print("  -> BUG IN LINE 606")
    else:
        print("CONCLUSION: UNCLEAR - need more data")
        print(f"  Win rate {win_rate:.1f}% is inconclusive")
print()

# Additional sanity check
print("=" * 200)
print("SANITY CHECK: YES-SIDE TRADES")
print("=" * 200)
print()

yes_trades = conn.execute("""
    SELECT
        td.side,
        s.result,
        s.pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.side = 'yes'
      AND td.variable = 'temperature_low'
      AND s.pnl_cents IS NOT NULL
""").fetchall()

if yes_trades:
    yes_wins = sum(1 for t in yes_trades if t['pnl_cents'] > 0)
    yes_wr = yes_wins / len(yes_trades) * 100
    print(f"YES-side: {yes_wins}/{len(yes_trades)} wins ({yes_wr:.1f}%)")
    print()

    if yes_wr > 50:
        print("YES-side is winning -> The model is being applied correctly for YES")
        print("  -> If there's an inversion bug, it's not affecting YES trades")
        print("  -> More likely: NO-side interpretation is different from YES-side")
