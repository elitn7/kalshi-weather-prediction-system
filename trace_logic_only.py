"""
Trace the logic using database-stored values.
This shows what the code ACTUALLY did, not what it would do now.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get the trade and settlement
trade = conn.execute("""
    SELECT * FROM trade_decisions
    WHERE ticker = 'KXLOWTATL-26JUN10-T71' AND action != 'skip'
    LIMIT 1
""").fetchone()

settlement = conn.execute("""
    SELECT * FROM settlements
    WHERE ticker = 'KXLOWTATL-26JUN10-T71'
""").fetchall()

print("=" * 180)
print("LOGIC TRACE: KXLOWTATL-26JUN10-T71 (Losing NO trade)")
print("=" * 180)
print()

print("STEP 1: MARKET PARSING")
print("-" * 180)
station = trade['station']
variable = trade['variable']
threshold = trade['threshold']
target_date = trade['target_date']
is_above = True  # T71 = T market = above threshold

print(f"Station: {station} (Atlanta)")
print(f"Variable: {variable}")
print(f"Threshold: {threshold}F")
print(f"Target: {target_date}")
print(f"Market type: T (is_above={is_above})")
print(f"Meaning: YES if low_temp > {threshold}F, NO if low_temp <= {threshold}F")
print()

print("=" * 180)
print("STEP 2: PROBABILITY FLOW")
print("-" * 180)

# The database stores the final model_prob after all transformations
model_prob_final = trade['model_prob']
model_edge_stored = trade['model_edge']
market_mid = trade['market_mid']

print(f"Database shows final model_prob: {model_prob_final*100:.2f}%")
print(f"Database shows market_mid: {market_mid*100:.2f}%")
print(f"Database shows model_edge: {model_edge_stored:+.4f}")
print()

print("Verify edge calculation:")
print(f"  model_edge = model_prob - market_mid")
print(f"  {model_edge_stored:+.4f} = {model_prob_final*100:.2f}% - {market_mid*100:.2f}%")
calculated_edge = model_prob_final - market_mid
print(f"  Verification: {calculated_edge:+.4f} == {model_edge_stored:+.4f}? {abs(calculated_edge - model_edge_stored) < 0.0001}")
print()

print("=" * 180)
print("STEP 3: SIDE SELECTION LOGIC")
print("-" * 180)

# Line 189: best_side  = "yes" if model_edge > 0 else "no"
best_side_line_189 = "yes" if model_edge_stored > 0 else "no"
print(f"Line 189: best_side = 'yes' if model_edge > 0 else 'no'")
print(f"  model_edge = {model_edge_stored:+.4f}")
print(f"  Result: best_side = '{best_side_line_189}'")
print()

# Line 193-195: For B markets, invert the side
# But this is a T market (is_above=True), so no inversion
if not is_above:
    best_side_final = "no" if model_edge_stored > 0 else "yes"
    print(f"Line 193-195: B-market inversion APPLIED")
    print(f"  Result: best_side = '{best_side_final}'")
else:
    best_side_final = best_side_line_189
    print(f"Line 193-195: NO B-market inversion (T market)")
    print(f"  Result: best_side = '{best_side_final}'")
print()

stored_side = trade['side']
print(f"Database stored side: {stored_side}")
print(f"Match? {best_side_final == stored_side}")
print()

print("=" * 180)
print("STEP 4: DIRECTIONAL EDGE")
print("-" * 180)

# Line 224: abs_edge = directional_edge (after the directional_edge check)
# But in the database, model_edge is stored as the raw edge (before directional flip)
# For a NO trade, the directional edge should be positive

# If the trade was placed as NO with negative model_edge:
# The directional_edge for NO would be: -model_edge = -(-0.2028) = +0.2028

if best_side_final == "no":
    directional_edge_for_no = -model_edge_stored
    print(f"For NO trade:")
    print(f"  directional_edge = -model_edge = -({model_edge_stored:+.4f}) = {directional_edge_for_no:+.4f}")
    print()
    print(f"This means:")
    print(f"  Model says NO has a {directional_edge_for_no*100:+.2f}% edge over market price")
    print(f"  This would be a GOOD edge to bet on")
else:
    print(f"For YES trade: directional_edge = {model_edge_stored:+.4f}")
print()

print("=" * 180)
print("STEP 5: SETTLEMENT")
print("-" * 180)

if settlement:
    for i, s in enumerate(settlement):
        print(f"Settlement {i+1}:")
        print(f"  Result: {s['result']}")
        print(f"  PnL: ${s['pnl_cents']/100:.2f}")
        print()

        if best_side_final == "no" and s['result'] == "loss":
            print("  OUTCOME: The NO contract lost")
            print(f"    -> The low temp EXCEEDED {threshold}F")
            print(f"    -> The event with model probability {model_prob_final*100:.2f}% HAPPENED")
            print()
            print(f"  QUESTION: Is {model_prob_final*100:.2f}% the right probability?")
            print(f"    If model says only {model_prob_final*100:.2f}% chance, losing 50% of the time suggests...")
            print(f"    ...either ensemble is wrong OR model_prob interpretation is wrong")
else:
    print("No settlement found")
print()

print("=" * 180)
print("KEY FINDING")
print("=" * 180)
print()
print(f"The code logic appears CORRECT:")
print(f"  1. _daily_prob calculated: P(low > {threshold}) = {model_prob_final*100:.2f}%")
print(f"  2. model_edge = {model_prob_final*100:.2f}% - {market_mid*100:.2f}% = {model_edge_stored:+.4f}")
print(f"  3. negative edge -> best_side = NO")
print(f"  4. NO trade with edge {directional_edge_for_no if best_side_final == 'no' else model_edge_stored:+.4f} was placed")
print()
print(f"The trade lost because the event actually occurred.")
print()
print(f"This could mean:")
print(f"  a) The ensemble's {model_prob_final*100:.2f}% forecast was WRONG")
print(f"  b) The _daily_prob calculation is INVERTED (returns P(low < threshold) not P(low > threshold))")
print(f"  c) The market prices are inconsistent with the actual outcome")
print()
print("To determine which, we need:")
print(f"  1. Statistical check: Of all trades predicting <10%, how many actually occurred?")
print(f"  2. Or: Verify _daily_prob by checking a forecast we know the outcome for")
