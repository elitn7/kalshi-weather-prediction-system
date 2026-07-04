import sqlite3
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Check the actual trades placed (action != 'skip') on June 10
query = """
SELECT
    DATE(td.ts) as date,
    td.ticker,
    td.action,
    td.model_edge,
    td.market_mid,
    td.model_prob,
    s.pnl_cents,
    td.skip_reason
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE DATE(td.ts) = '2026-06-10'
  AND td.action != 'skip'
ORDER BY td.ts
"""

rows = conn.execute(query).fetchall()
print("ACTUAL TRADES PLACED ON 2026-06-10 (action != 'skip')")
print("=" * 120)
for row in rows:
    pnl = row['pnl_cents']/100 if row['pnl_cents'] else 0
    print(f"  {row['ticker']:25s} | action={row['action']:8s} | edge={row['model_edge']:+.4f} | market={row['market_mid']:.4f} | model_p={row['model_prob']:.4f} | pnl=${pnl:.2f}")

# Now check what was SKIPPED on June 10 with negative edges
query2 = """
SELECT
    DATE(td.ts) as date,
    COUNT(*) as count,
    COUNT(CASE WHEN td.model_edge < 0 THEN 1 END) as negative_edge_skips
FROM trade_decisions td
WHERE DATE(td.ts) = '2026-06-10'
  AND td.action = 'skip'
GROUP BY DATE(td.ts)
"""

rows2 = conn.execute(query2).fetchall()
print("\n" + "=" * 120)
print("SKIPPED DECISIONS ON 2026-06-10")
for row in rows2:
    print(f"  Total skips: {row['count']}, with negative edge: {row['negative_edge_skips']}")
