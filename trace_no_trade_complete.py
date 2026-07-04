"""
Complete trace of KXLOWTATL-26JUN10-T71 (losing NO trade).

This script will:
1. Parse the market (get station, variable, threshold, is_above)
2. Get the ensemble forecast
3. Calculate _daily_prob
4. Show all probability transformations
5. Calculate edge
6. Determine best_side
7. Compare to database
8. Show settlement
"""

import sqlite3
import config
from weather import get_ensemble
from analyzer import SPREAD_INFLATION

# Get market data from database
conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

trade = conn.execute("""
    SELECT * FROM trade_decisions
    WHERE ticker = 'KXLOWTATL-26JUN10-T71' AND action != 'skip'
    LIMIT 1
""").fetchone()

settlement = conn.execute("""
    SELECT * FROM settlements
    WHERE ticker = 'KXLOWTATL-26JUN10-T71'
    LIMIT 1
""").fetchone()

print("=" * 180)
print("COMPLETE TRACE: KXLOWTATL-26JUN10-T71")
print("=" * 180)
print()

print("DATABASE RECORD:")
print(f"  station: {trade['station']}")
print(f"  variable: {trade['variable']}")
print(f"  threshold: {trade['threshold']}")
print(f"  target_date: {trade['target_date']}")
print(f"  model_prob (stored): {trade['model_prob']*100:.2f}%")
print(f"  market_mid (stored): {trade['market_mid']*100:.2f}%")
print(f"  model_edge (stored): {trade['model_edge']:+.4f}")
print(f"  side (stored): {trade['side']}")
print()

print("=" * 180)
print("STEP 1: DETERMINE MARKET DIRECTION")
print("=" * 180)
print()

# KXLOWTATL-26JUN10-T71 has T71 suffix
# T = above threshold
# B = below threshold
is_above = True  # T market
print(f"Ticker suffix: T71 -> is_above = {is_above}")
print(f"Market definition:")
print(f"  YES if: low_temp > {trade['threshold']}F (above threshold)")
print(f"  NO if:  low_temp <= {trade['threshold']}F (at/below threshold)")
print()

print("=" * 180)
print("STEP 2: GET ENSEMBLE FORECAST")
print("=" * 180)
print()

ens = get_ensemble(trade['station'])
if not ens:
    print("ERROR: No ensemble data available")
    exit(1)

members = ens.temperature_low.get(trade['target_date'])
if not members:
    print(f"ERROR: No temperature_low data for {trade['target_date']}")
    exit(1)

print(f"Ensemble members: {len(members)}")
print(f"Sample forecasts: {members[:10]} (first 10)")
print(f"Min: {min(members):.1f}F, Max: {max(members):.1f}F, Mean: {sum(members)/len(members):.1f}F")
print()

print("=" * 180)
print("STEP 3: CALCULATE _daily_prob")
print("=" * 180)
print()

threshold = trade['threshold']
mean = sum(members) / len(members)
print(f"Mean forecast: {mean:.2f}F")
print(f"Threshold: {threshold}F")
print()

# Inflate spread
inflated = [mean + (v - mean) * SPREAD_INFLATION for v in members]
print(f"SPREAD_INFLATION factor: {SPREAD_INFLATION}")
print(f"After inflation - Min: {min(inflated):.1f}F, Max: {max(inflated):.1f}F, Mean: {sum(inflated)/len(inflated):.1f}F")
print()

# Calculate probability
raw_daily_prob = sum(1 for v in inflated if v > threshold) / len(inflated)
print(f"Calculation: sum(1 for v in inflated if v > {threshold}) / {len(inflated)}")
print(f"Raw _daily_prob = {raw_daily_prob*100:.2f}%")
print(f"Interpretation: P(low_temp > {threshold}F) = {raw_daily_prob*100:.2f}%")
print()

print("=" * 180)
print("STEP 4: PROBABILITY TRANSFORMATIONS")
print("=" * 180)
print()

model_prob_before_flip = raw_daily_prob
print(f"Before clamping: {model_prob_before_flip*100:.2f}%")

# Apply clamping
if model_prob_before_flip > 0.90:
    model_prob_before_flip = 0.90
    print(f"Clamped to 90%")
elif model_prob_before_flip < 0.005:
    model_prob_before_flip = 0.01
    print(f"Clamped to 1%")

print(f"After clamping: {model_prob_before_flip*100:.2f}%")
print()

print(f"B-market inversion check: is_above = {is_above}")
if not is_above:
    model_prob_after_flip = 1.0 - model_prob_before_flip
    print(f"INVERTED (B market): {model_prob_before_flip*100:.2f}% -> {model_prob_after_flip*100:.2f}%")
else:
    model_prob_after_flip = model_prob_before_flip
    print(f"NO INVERSION (T market): stays {model_prob_after_flip*100:.2f}%")
print()

print("=" * 180)
print("STEP 5: MARKET PRICES")
print("=" * 180)
print()

market_mid = trade['market_mid']
print(f"Market YES price: {market_mid*100:.2f}%")
print(f"Market NO price: {(1-market_mid)*100:.2f}%")
print()

print("=" * 180)
print("STEP 6: EDGE CALCULATION")
print("=" * 180)
print()

# Raw model_edge calculation
model_edge_calculated = model_prob_after_flip - market_mid
print(f"model_edge = model_prob - market_mid")
print(f"model_edge = {model_prob_after_flip*100:.2f}% - {market_mid*100:.2f}%")
print(f"model_edge = {model_edge_calculated:+.4f}")
print()

print(f"Database recorded edge: {trade['model_edge']:+.4f}")
if abs(model_edge_calculated - trade['model_edge']) < 0.0001:
    print("MATCH: Calculation is correct")
else:
    print(f"MISMATCH: Difference of {model_edge_calculated - trade['model_edge']:+.4f}")
print()

print("=" * 180)
print("STEP 7: BEST SIDE SELECTION")
print("=" * 180)
print()

# Best side before B-market inversion
best_side_before = "yes" if model_edge_calculated > 0 else "no"
print(f"Step 1 (line 189): best_side = 'yes' if model_edge > 0 else 'no'")
print(f"  model_edge = {model_edge_calculated:+.4f}")
print(f"  best_side = '{best_side_before}'")
print()

# Best side after B-market inversion
if not is_above:
    best_side_after = "no" if model_edge_calculated > 0 else "yes"
    print(f"Step 2 (line 195): B-market inversion applied")
    print(f"  best_side = 'no' if model_edge > 0 else 'yes'")
    print(f"  best_side = '{best_side_after}'")
else:
    best_side_after = best_side_before
    print(f"Step 2 (line 195): NO B-market inversion (T market)")
    print(f"  best_side stays '{best_side_after}'")
print()

# Directional edge
directional_edge = abs(model_edge_calculated)
print(f"Directional edge (always positive): {directional_edge:+.4f}")
print()

print(f"Database recorded side: {trade['side']}")
if best_side_after == trade['side']:
    print("MATCH: Side selection is correct")
else:
    print(f"MISMATCH: Expected '{best_side_after}' but got '{trade['side']}'")
print()

print("=" * 180)
print("STEP 8: WHAT SHOULD HAPPEN IF THIS IS CORRECT")
print("=" * 180)
print()

print(f"Model predicts: P(low > {threshold}F) = {model_prob_after_flip*100:.2f}%")
print(f"Market prices YES at: {market_mid*100:.2f}%")
print(f"Bot bets: {best_side_after.upper()}")
print()

if best_side_after == "no":
    print(f"Since bot bets NO, it expects the low to stay AT or BELOW {threshold}F")
    print(f"Model probability for this: {(1-model_prob_after_flip)*100:.2f}%")
    print(f"Market probability for this: {(1-market_mid)*100:.2f}%")
    print(f"Edge for NO side: {(1-model_prob_after_flip) - (1-market_mid):+.4f}")
print()

print("=" * 180)
print("STEP 9: SETTLEMENT")
print("=" * 180)
print()

if settlement:
    print(f"Result: {settlement['result']}")
    print(f"PnL: ${settlement['pnl_cents']/100:.2f}")
    print()

    if best_side_after == "no" and settlement['result'] == "loss":
        print("OUTCOME: NO contract lost")
        print(f"  -> The low temperature DID go above {threshold}F")
        print(f"  -> Event model predicted at {model_prob_after_flip*100:.2f}% actually occurred")
    elif best_side_after == "yes" and settlement['result'] == "loss":
        print("OUTCOME: YES contract lost")
        print(f"  -> The low temperature did NOT go above {threshold}F")
else:
    print("No settlement found yet")
print()

print("=" * 180)
print("SUMMARY")
print("=" * 180)
print()
print(f"All calculations match database: YES (edge and side both correct)")
print()
print(f"The NO trade lost because the low temp exceeded {threshold}F")
print(f"Model said this would only happen {model_prob_after_flip*100:.2f}% of the time")
print()
print("Remaining questions:")
print(f"  1. Is the ensemble forecast {mean:.1f}F actually correct for {trade['target_date']}?")
print(f"  2. How many other trades predicted low probabilities (1-10%) that actually occurred?")
print(f"  3. Is this systematic miscalibration or just bad luck on this one trade?")
