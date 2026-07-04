"""
The definitive test: Does _daily_prob return P(value > threshold) or P(value < threshold)?

Pick three LOSING NO trades and three WINNING NO trades.
For each, print raw ensemble members and calculate BOTH probabilities.
Compare to what's stored in database.

This proves whether the comparison operator is wrong, or if the model is just wrong.
"""
import sqlite3
import config
from weather import get_ensemble
from analyzer import SPREAD_INFLATION

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get 3 losing and 3 winning NO-side temperature_low trades
losing = conn.execute("""
    SELECT td.*, s.result, s.pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.side = 'no'
      AND td.variable = 'temperature_low'
      AND s.pnl_cents < 0
    ORDER BY s.pnl_cents ASC
    LIMIT 3
""").fetchall()

winning = conn.execute("""
    SELECT td.*, s.result, s.pnl_cents
    FROM trade_decisions td
    LEFT JOIN settlements s ON td.ticker = s.ticker
    WHERE td.action != 'skip'
      AND td.side = 'no'
      AND td.variable = 'temperature_low'
      AND s.pnl_cents > 0
    ORDER BY s.pnl_cents DESC
    LIMIT 3
""").fetchall()

trades_to_test = [("LOSING", t) for t in losing] + [("WINNING", t) for t in winning]

print("=" * 200)
print("VERIFY _daily_prob DIRECTION")
print("=" * 200)
print()

for category, trade in trades_to_test:
    ticker = trade['ticker']
    station = trade['station']
    threshold = trade['threshold']
    target_date = trade['target_date']
    model_prob_stored = trade['model_prob']
    pnl = trade['pnl_cents'] / 100

    print("=" * 200)
    print(f"{category}: {ticker} (PnL: ${pnl:.2f})")
    print("=" * 200)

    # Get ensemble
    ens = get_ensemble(station)
    if not ens:
        print(f"  ERROR: No ensemble data for {station}")
        continue

    members = ens.temperature_low.get(target_date)
    if not members:
        print(f"  ERROR: No temperature_low for {target_date}")
        continue

    print(f"Ensemble members ({len(members)} total):")
    print(f"  Raw: {members}")
    print(f"  Min: {min(members):.1f}F, Max: {max(members):.1f}F, Mean: {sum(members)/len(members):.1f}F")
    print()

    # Apply inflation like the code does
    mean = sum(members) / len(members)
    inflated = [mean + (v - mean) * SPREAD_INFLATION for v in members]

    print(f"After inflation (factor {SPREAD_INFLATION}):")
    print(f"  Min: {min(inflated):.1f}F, Max: {max(inflated):.1f}F, Mean: {sum(inflated)/len(inflated):.1f}F")
    print()

    # Calculate BOTH directions
    p_above = sum(1 for v in inflated if v > threshold) / len(inflated)
    p_below = sum(1 for v in inflated if v <= threshold) / len(inflated)

    print(f"Threshold: {threshold}F")
    print()
    print(f"P(value > {threshold}) = {p_above*100:.2f}%")
    print(f"P(value <= {threshold}) = {p_below*100:.2f}%")
    print()
    print(f"Database stored model_prob: {model_prob_stored*100:.2f}%")
    print()

    # Check which matches
    match_above = abs(p_above - model_prob_stored) < 0.001
    match_below = abs(p_below - model_prob_stored) < 0.001

    if match_above:
        print(f"MATCH: Database matches P(value > threshold)")
        print(f"  -> _daily_prob IS returning P(value > threshold)")
        print(f"  -> Comparison operator IS correct")
    elif match_below:
        print(f"MATCH: Database matches P(value <= threshold)")
        print(f"  -> _daily_prob IS returning P(value < threshold)")
        print(f"  -> Comparison operator IS WRONG (should be < not >)")
    else:
        print(f"NO MATCH: Database doesn't match either calculation")
        print(f"  Difference from P(above): {abs(p_above - model_prob_stored)*100:.2f}%")
        print(f"  Difference from P(below): {abs(p_below - model_prob_stored)*100:.2f}%")

    print()

print("=" * 200)
print("SUMMARY")
print("=" * 200)
print()
print("If ALL losing trades match P(below): The > operator is wrong")
print("If ALL losing trades match P(above): The code is correct, ensemble is just bad")
print("If mixed: Something else is going on")
