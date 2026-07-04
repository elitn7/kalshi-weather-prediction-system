"""
Analyze the 29 losing NO trades with model_prob < 10%.

Show entry prices and group them to see if the real pattern is:
- Low-probability NO trades
- At cheap prices

which would mean MIN_TRADE_PRICE_CENTS = 50 already fixed it.
"""
import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get all NO trades with model_prob < 10% (the problematic ones)
query = """
SELECT
    td.ticker,
    td.model_prob,
    td.market_mid,
    td.price_cents,
    td.composite_score,
    s.pnl_cents,
    s.result,
    DATE(td.ts) as trade_date
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND td.side = 'no'
  AND td.variable = 'temperature_low'
  AND td.model_prob < 0.10
  AND s.pnl_cents IS NOT NULL
ORDER BY td.price_cents, td.model_prob
"""

rows = conn.execute(query).fetchall()

print("=" * 180)
print("ALL 29 LOSING NO TRADES WITH MODEL_PROB < 10%")
print("=" * 180)
print()

print(f"{'Ticker':30s} | {'Model%':7s} | {'Market%':7s} | {'Price¢':7s} | {'Result':6s} | {'PnL':8s}")
print("-" * 180)

for row in rows:
    print(f"{row['ticker']:30s} | {row['model_prob']*100:6.1f}% | {row['market_mid']*100:6.1f}% | {row['price_cents']:6d}¢ | {row['result']:6s} | ${row['pnl_cents']/100:7.2f}")

print()
print("=" * 180)
print("ANALYSIS BY PRICE BUCKET")
print("=" * 180)
print()

# Group by price
buckets = {
    "20-30¢": [],
    "30-50¢": [],
    "50-70¢": [],
    "70¢+": [],
}

for row in rows:
    price = row['price_cents']
    if price < 30:
        buckets["20-30¢"].append(row)
    elif price < 50:
        buckets["30-50¢"].append(row)
    elif price < 70:
        buckets["50-70¢"].append(row)
    else:
        buckets["70¢+"].append(row)

print(f"{'Price Bucket':15s} | {'Count':6s} | {'Total Loss':12s} | {'Avg Loss':12s} | {'Notes'}")
print("-" * 180)

for bucket_name in ["20-30¢", "30-50¢", "50-70¢", "70¢+"]:
    trades = buckets[bucket_name]
    if not trades:
        print(f"{bucket_name:15s} | {'0':6s} | {'$0.00':>11s} | {'N/A':>11s} |")
        continue

    count = len(trades)
    total_loss = sum(t['pnl_cents'] for t in trades) / 100
    avg_loss = total_loss / count

    print(f"{bucket_name:15s} | {count:6d} | ${total_loss:10.2f} | ${avg_loss:10.2f} |")

print()
print("=" * 180)
print("KEY QUESTION")
print("=" * 180)
print()

cheap_trades = buckets["20-30¢"] + buckets["30-50¢"]
expensive_trades = buckets["50-70¢"] + buckets["70¢+"]

if len(cheap_trades) > len(expensive_trades):
    print(f"RESULT: Losses concentrated in CHEAP contracts (< 50¢)")
    print(f"  Cheap (< 50¢): {len(cheap_trades)} trades, ${sum(t['pnl_cents'] for t in cheap_trades)/100:.2f} loss")
    print(f"  Expensive (50¢+): {len(expensive_trades)} trades, ${sum(t['pnl_cents'] for t in expensive_trades)/100:.2f} loss")
    print()
    print("IMPLICATION:")
    print("  The problem was likely already fixed by MIN_TRADE_PRICE_CENTS = 50")
    print("  No need to add a new skip rule")
    print()
    print("ACTION:")
    print("  Do NOT deploy the skip rule")
    print("  Monitor if future NO trades stay in 50¢+ range")
else:
    print(f"RESULT: Losses concentrated in EXPENSIVE contracts (50¢+)")
    print(f"  Cheap (< 50¢): {len(cheap_trades)} trades, ${sum(t['pnl_cents'] for t in cheap_trades)/100:.2f} loss")
    print(f"  Expensive (50¢+): {len(expensive_trades)} trades, ${sum(t['pnl_cents'] for t in expensive_trades)/100:.2f} loss")
    print()
    print("IMPLICATION:")
    print("  The problem is NOT about cheap contracts")
    print("  It's about model miscalibration for low-prob NO trades")
    print("  Even expensive NO trades are failing")
    print()
    print("ACTION:")
    print("  The skip rule becomes more justified")
    print("  But still remove only the worst region (model_prob < 5% or < 10%)")
