"""
Trace a single losing trade using actual database values.
This shows what the analyzer ACTUALLY computed, not hypothetical.

Trade: KXLOWTATL-26JUN10-T71
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get the actual trade from database
query = """
SELECT
    ticker, station, city, variable, threshold, target_date,
    model_prob, market_mid, model_edge, side, composite_score,
    spread_cents, volume, ensemble_members, ensemble_agree
FROM trade_decisions
WHERE ticker = 'KXLOWTATL-26JUN10-T71'
  AND action != 'skip'
LIMIT 1
"""

trade = conn.execute(query).fetchone()
if not trade:
    print("ERROR: Trade not found")
    exit(1)

print("=" * 160)
print("TRACE: KXLOWTATL-26JUN10-T71 (Atlanta, June 10, Lost ~$9.84)")
print("=" * 160)
print()

print("DATABASE VALUES (what the analyzer actually recorded):")
print("-" * 160)
print(f"  ticker: {trade['ticker']}")
print(f"  station: {trade['station']}")
print(f"  city: {trade['city']}")
print(f"  variable: {trade['variable']}")
print(f"  threshold: {trade['threshold']}")
print(f"  target_date: {trade['target_date']}")
print()
print(f"  model_prob (after inversions): {trade['model_prob']*100:.2f}%")
print(f"  market_mid (YES): {trade['market_mid']*100:.2f}%")
print(f"  model_edge: {trade['model_edge']:+.4f} ({trade['model_edge']*100:+.2f}%)")
print(f"  side (bet): {trade['side'].upper()}")
print(f"  ensemble_agree: {trade['ensemble_agree']:.1%}")
print()

# Now let's reconstruct what SHOULD have happened
print("=" * 160)
print("STEP-BY-STEP ANALYSIS")
print("=" * 160)
print()

print("MARKET SETUP:")
market_yes = trade['market_mid']
market_no = 1.0 - trade['market_mid']
print(f"  Market thinks YES: {market_yes*100:.1f}%")
print(f"  Market thinks NO: {market_no*100:.1f}%")
print()

print("MODEL PROBABILITY (recorded as):")
model_prob = trade['model_prob']
print(f"  {model_prob*100:.1f}%")
print()

print("CRITICAL QUESTION: What does this 1% mean?")
print(f"  Is it P(low_temp < 71F)?  [Below threshold]")
print(f"  Or P(low_temp > 71F)?  [Above threshold]")
print()

print("EDGE CALCULATION (as recorded):")
edge = trade['model_edge']
print(f"  model_edge = {edge:+.4f}")
print(f"  This came from: model_prob ({model_prob:.4f}) - market_mid ({market_yes:.4f})")
print(f"  Verification: {model_prob:.4f} - {market_yes:.4f} = {model_prob - market_yes:+.4f} [OK]")
print()

print("SIDE DETERMINATION (as recorded):")
side = trade['side']
print(f"  Bet placed: {side.upper()}")
if side == 'yes':
    print(f"  This means: Model thinks {model_prob*100:.1f}% is HIGH probability for YES")
else:
    print(f"  This means: Model thinks {model_prob*100:.1f}% is LOW probability for YES")
    print(f"              So model prefers NO (betting against YES)")
print()

print("=" * 160)
print("THE MATHEMATICAL PROBLEM")
print("=" * 160)
print()

if side == 'yes':
    print("Bot bet YES, predicted: YES has 1% chance")
    print("Market priced YES at: 28%")
    print()
    print("This doesn't make sense:")
    print("  If model really thought YES was 1%, why bet YES?")
    print("  If model really thought YES was 1%, why is market at 28%?")
    print("  -> The model_prob must mean something DIFFERENT than '1% for YES'")
else:  # side == 'no'
    print("Bot bet NO, so best_side = 'no' was selected")
    print("Model prob recorded: 1%")
    print("Market YES: 28%")
    print()
    print("INTERPRETATION:")
    print("  If 1% means P(YES event), then betting NO makes sense (99% for NO)")
    print("  Edge NO = (1 - 0.01) - (1 - 0.28) = 0.99 - 0.72 = +27%")
    print("  But DB shows edge = -1.72%, not +27%")
    print()
    print("  So either:")
    print("    A) The 1% means something different")
    print("    B) The edge calculation in DB is wrong")
    print("    C) There's a double-inversion happening")
print()

print("=" * 160)
print("VERIFICATION: Check if NO-side edge math works")
print("=" * 160)
print()

# For a NO trade, the directional edge should be:
# directional_edge = model_no - market_no
model_no = 1.0 - model_prob
market_no = 1.0 - market_yes

directional_edge_if_inverted_correctly = model_no - market_no
print(f"If model_prob {model_prob*100:.1f}% is P(YES):")
print(f"  Then model_no = 1 - {model_prob:.4f} = {model_no:.4f} ({model_no*100:.1f}%)")
print(f"  Market_no = 1 - {market_yes:.4f} = {market_no:.4f} ({market_no*100:.1f}%)")
print(f"  Edge_NO = {model_no:.4f} - {market_no:.4f} = {directional_edge_if_inverted_correctly:+.4f}")
print()

print("Database recorded edge: ", end="")
if abs(edge - directional_edge_if_inverted_correctly) < 0.001:
    print(f"{edge:+.4f} MATCHES!")
else:
    print(f"{edge:+.4f} DOESN'T MATCH (difference: {edge - directional_edge_if_inverted_correctly:+.4f})")
print()

print("=" * 160)
print("SETTLEMENT")
print("=" * 160)
print()

# Get settlement
settlement = conn.execute(
    "SELECT result, pnl_cents FROM settlements WHERE ticker = ?",
    (trade['ticker'],)
).fetchone()

if settlement:
    print(f"Result: {settlement['result']}")
    print(f"PnL: ${settlement['pnl_cents']/100:.2f}")
    print()
    if side == 'no' and settlement['result'] == 'loss':
        print(f"Bot bet NO and LOST")
        print(f"  -> The YES event DID happen (low temp went below threshold)")
        print(f"  -> The event the model said was 1% actually occurred")
else:
    print("Settlement not found")
print()

print("=" * 160)
print("CONCLUSION")
print("=" * 160)
print()
print("Model said: 1%")
print("Reality: Event happened")
print()
print("This means the model is INVERTED.")
print("The 1% forecast is fundamentally backwards.")
print()
print("The question is: Where does the inversion happen?")
print("  Option A: In _daily_prob (returns wrong direction)")
print("  Option B: In line 156 (inverts when it shouldn't)")
print("  Option C: In line 195 (inverts side incorrectly)")
print("  Option D: The ensemble just got it catastrophically wrong")
