import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Look at NO-side trades with negative edges
query = """
SELECT
    td.ticker,
    td.side,
    td.model_prob,
    td.market_mid,
    td.model_edge,
    ABS(td.model_prob - td.market_mid) as disagreement,
    td.composite_score,
    s.pnl_cents
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND DATE(td.ts) >= '2026-06-10'
  AND td.side = 'no'
  AND td.model_edge < 0
ORDER BY td.ts
"""

rows = conn.execute(query).fetchall()
print("NO-SIDE TRADES WITH NEGATIVE MODEL_EDGE (June 10-11)")
print("=" * 130)
print(f"Found {len(rows)} trades")
print()

total_loss = 0
for row in rows:
    pnl = row['pnl_cents']/100 if row['pnl_cents'] else 0
    total_loss += pnl
    print(f"{row['ticker']:25s} | model_p={row['model_prob']:.4f} | market_mid={row['market_mid']:.4f} | "
          f"edge={row['model_edge']:+.4f} | disagreement={row['disagreement']:.4f} | "
          f"composite={row['composite_score']:.3f} | pnl=${pnl:7.2f}")

print("\n" + "=" * 130)
print(f"Total PnL from NO-side negative-edge trades: ${total_loss:.2f}")
print(f"MAX_MODEL_MARKET_DISAGREEMENT threshold: {config.MAX_MODEL_MARKET_DISAGREEMENT}")
print(f"Should these have been filtered? Check how many exceed the threshold:")

exceeded = sum(1 for row in rows if abs(row['model_prob'] - row['market_mid']) > config.MAX_MODEL_MARKET_DISAGREEMENT)
print(f"  {exceeded}/{len(rows)} trades have disagreement > {config.MAX_MODEL_MARKET_DISAGREEMENT}")
