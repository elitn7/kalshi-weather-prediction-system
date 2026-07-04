"""
Trace a single losing trade completely from forecast through settlement.
Pick: KXLOWTATL-26JUN10-T71 (June 10, Seattle, lost $9.84)

This will show:
- What _daily_prob actually returned
- How model_prob was transformed
- The edge calculation
- The side selection
- The final bet
- The actual settlement
"""
import sys
sys.path.insert(0, '/weather')

from datetime import datetime
from weather import get_ensemble, temp_c_to_f
import config
from analyzer import SPREAD_INFLATION
from statistics import NormalDist

# Hardcoded trade details from database
ticker = "KXLOWTATL-26JUN10-T71"
station = "KATL"  # Atlanta
variable = "temperature_low"
threshold = 71.0
target_date = "2026-06-10"
yes_bid = 21  # cents
yes_ask = 22  # cents
is_hourly = False
is_above = False  # B market (below threshold)

print("=" * 140)
print(f"COMPLETE TRACE: {ticker}")
print("=" * 140)
print()

print("MARKET DETAILS:")
print(f"  Ticker: {ticker}")
print(f"  Station: {station} (Atlanta)")
print(f"  Variable: {variable}")
print(f"  Threshold: {threshold}°F")
print(f"  Target Date: {target_date}")
print(f"  Is Hourly: {is_hourly}")
print(f"  Is Above (T market): {is_above}")
print(f"  Market YES Bid: {yes_bid}¢")
print(f"  Market YES Ask: {yes_ask}¢")
print()

# ===== STEP 1: Get ensemble forecast =====
print("=" * 140)
print("STEP 1: ENSEMBLE FORECAST")
print("=" * 140)

ens = get_ensemble(station)
if not ens:
    print("ERROR: No ensemble data")
    sys.exit(1)

members = ens.temperature_low.get(target_date)
if not members:
    print("ERROR: No temperature_low data for target date")
    sys.exit(1)

print(f"Number of ensemble members: {len(members)}")
print(f"Member forecasts (raw): {members[:10]}... (showing first 10 of {len(members)})")
print()

# ===== STEP 2: Calculate _daily_prob =====
print("=" * 140)
print("STEP 2: _daily_prob CALCULATION")
print("=" * 140)

mean = sum(members) / len(members)
inflated = [mean + (v - mean) * SPREAD_INFLATION for v in members]

print(f"Mean: {mean:.2f}°F")
print(f"SPREAD_INFLATION factor: {SPREAD_INFLATION}")
print(f"Inflated mean: {mean:.2f}°F (unchanged)")
print(f"Sample inflated values: {[f'{v:.1f}' for v in inflated[:5]]}... (first 5 of {len(inflated)})")
print()

raw_daily_prob = sum(1 for v in inflated if v > threshold) / len(inflated)
print(f"Calculation: sum(1 for v in inflated if v > {threshold}) / {len(inflated)}")
print(f"Raw daily_prob = {raw_daily_prob:.4f} ({raw_daily_prob*100:.2f}%)")
print(f"Interpretation: P(low_temp > {threshold}°F) = {raw_daily_prob*100:.2f}%")
print()

# ===== STEP 3: Model probability before any flips =====
print("=" * 140)
print("STEP 3: MODEL PROB BEFORE INVERSIONS")
print("=" * 140)

model_prob_before_flip = raw_daily_prob
if model_prob_before_flip > 0.90:
    model_prob_before_flip = 0.90
    print(f"CLAMPED from {raw_daily_prob*100:.2f}% to 90%")
elif model_prob_before_flip < 0.005:
    model_prob_before_flip = 0.01
    print(f"CLAMPED from {raw_daily_prob*100:.2f}% to 1%")

print(f"model_prob_before_flip = {model_prob_before_flip*100:.2f}%")
print(f"Meaning: P(low_temp > {threshold}°F) = {model_prob_before_flip*100:.2f}%")
print()

# ===== STEP 4: B-market inversion (line 155-156) =====
print("=" * 140)
print("STEP 4: B-MARKET INVERSION (analyzer.py line 155-156)")
print("=" * 140)

print(f"Code: if not is_above: model_prob = 1.0 - model_prob")
print(f"is_above = {is_above}")
print(f"not is_above = {not is_above}")
print()

if not is_above:
    model_prob_after_flip = 1.0 - model_prob_before_flip
    print(f"INVERSION APPLIED")
    print(f"  Before: {model_prob_before_flip*100:.2f}%")
    print(f"  After:  {model_prob_after_flip*100:.2f}%")
    print(f"  Meaning shifts from: P(low_temp > 71) = {model_prob_before_flip*100:.1f}%")
    print(f"                  to: P(low_temp < 71) = {model_prob_after_flip*100:.1f}%")
else:
    model_prob_after_flip = model_prob_before_flip
    print(f"NO INVERSION (T market)")
print()

# ===== STEP 5: Market price =====
print("=" * 140)
print("STEP 5: MARKET PRICE")
print("=" * 140)

market_mid = (yes_bid + yes_ask) / 2 / 100
print(f"Market YES mid: ({yes_bid} + {yes_ask}) / 2 / 100 = {market_mid:.4f} ({market_mid*100:.2f}%)")
print(f"Market NO mid: 1 - {market_mid:.4f} = {1-market_mid:.4f} ({(1-market_mid)*100:.2f}%)")
print()

# ===== STEP 6: Model edge =====
print("=" * 140)
print("STEP 6: MODEL EDGE")
print("=" * 140)

model_edge = model_prob_after_flip - market_mid
print(f"model_edge = model_prob - market_mid")
print(f"model_edge = {model_prob_after_flip*100:.2f}% - {market_mid*100:.2f}%")
print(f"model_edge = {model_edge*100:.2f}%")
print()
if model_edge > 0:
    print(f"model_edge > 0: Model is more bullish than market on YES")
else:
    print(f"model_edge < 0: Model is more bearish than market on YES")
print()

# ===== STEP 7: Best side before B-market flip (line 189) =====
print("=" * 140)
print("STEP 7: BEST SIDE BEFORE B-MARKET INVERSION (line 189)")
print("=" * 140)

best_side_before_flip = "yes" if model_edge > 0 else "no"
print(f"Code: best_side = 'yes' if model_edge > 0 else 'no'")
print(f"model_edge = {model_edge*100:.2f}%")
print(f"best_side_before_flip = '{best_side_before_flip}'")
print()

# ===== STEP 8: Best side after B-market flip (line 193-195) =====
print("=" * 140)
print("STEP 8: BEST SIDE AFTER B-MARKET INVERSION (line 193-195)")
print("=" * 140)

print(f"Code: if not is_above:")
print(f"        best_side = 'no' if model_edge > 0 else 'yes'")
print(f"is_above = {is_above}")
print(f"not is_above = {not is_above}")
print()

if not is_above:
    best_side_after_flip = "no" if model_edge > 0 else "yes"
    print(f"B-MARKET INVERSION APPLIED")
    print(f"  Before: {best_side_before_flip}")
    print(f"  After:  {best_side_after_flip}")
else:
    best_side_after_flip = best_side_before_flip
    print(f"NO INVERSION (T market)")
print()

# ===== STEP 9: Actual settlement =====
print("=" * 140)
print("STEP 9: WHAT ACTUALLY HAPPENED")
print("=" * 140)

print(f"Bot placed order: BUY {best_side_after_flip.upper()}")
print(f"Market midpoint on YES: {market_mid*100:.1f}%")
print(f"Market midpoint on NO: {(1-market_mid)*100:.1f}%")
print()
print(f"Settlement result: LOSS (-$9.84 to -$9.24)")
print(f"Meaning: The {best_side_after_flip.upper()} contract LOST")
print()
if best_side_after_flip == "yes":
    print("Since YES lost, that means the event did NOT happen")
    print(f"  Low temp did NOT go below {threshold}°F")
else:
    print("Since NO lost, that means the event DID happen")
    print(f"  Low temp DID go below {threshold}°F")
print()

# ===== FINAL ANALYSIS =====
print("=" * 140)
print("ANALYSIS")
print("=" * 140)
print()
print(f"Model predicted: {model_prob_after_flip*100:.1f}% for the winning side")
print(f"Actual outcome: The opposite happened (contract lost)")
print()
print("THREE POSSIBILITIES:")
print()
print("CASE 1: _daily_prob returns P(temp > threshold) correctly")
print(f"  Then B-market inversion should flip it to P(temp < threshold)")
print(f"  Then best_side inversion should pick the correct side")
print(f"  -> If this is happening correctly, the ensemble forecast was just WRONG")
print()
print("CASE 2: _daily_prob already returns P(temp < threshold)")
print(f"  Then the B-market inversion at line 156 would be double-inverting")
print(f"  -> This would make model_prob backwards, best_side backwards")
print()
print("CASE 3: The inversion logic is backwards")
print(f"  -> best_side inversion might be inverted the wrong way")
print()
print(f"VERDICT FROM THIS TRADE:")
print(f"  Model said: {model_prob_after_flip*100:.1f}%")
print(f"  Bet on: {best_side_after_flip.upper()}")
print(f"  Result: {best_side_after_flip.upper()} LOST")
print(f"  -> The side selection appears BACKWARDS from the model probability")
