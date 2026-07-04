import sqlite3
from datetime import datetime, timedelta
import config

conn = sqlite3.connect(config.DB_PATH)
conn.row_factory = sqlite3.Row

# Get trades from last 3 days
three_days_ago = (datetime.now() - timedelta(days=3)).date()
query = """
SELECT
    DATE(td.ts) as trade_date,
    COUNT(*) as num_trades,
    SUM(CASE WHEN s.pnl_cents > 0 THEN 1 ELSE 0 END) as winners,
    COUNT(*) - SUM(CASE WHEN s.pnl_cents IS NULL THEN 1 ELSE 0 END) as settled,
    SUM(s.pnl_cents) as total_pnl_cents,
    AVG(td.model_edge) as avg_edge,
    AVG(td.ensemble_agree) as avg_ensemble_agree,
    AVG(td.composite_score) as avg_composite
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND DATE(td.ts) >= ?
GROUP BY DATE(td.ts)
ORDER BY DATE(td.ts) DESC
"""

rows = conn.execute(query, (three_days_ago,)).fetchall()
print("=" * 120)
print("LAST 3 DAYS PERFORMANCE")
print("=" * 120)
for row in rows:
    date = row['trade_date']
    num = row['num_trades']
    winners = row['winners'] or 0
    settled = row['settled'] or 0
    pnl = (row['total_pnl_cents'] or 0) / 100
    edge = row['avg_edge'] or 0
    ensemble = row['avg_ensemble_agree'] or 0
    composite = row['avg_composite'] or 0

    wr = winners / settled * 100 if settled > 0 else 0

    print(f"{date} | {num:2d} trades | {settled:2d} settled | {winners:2d} wins ({wr:5.1f}%) | ${pnl:7.2f} | edge={edge:+.4f} ensemble={ensemble:.1%} comp={composite:.3f}")

# Also get detailed breakdown for most recent day
print("\n" + "=" * 120)
print("DETAILED BREAKDOWN - MOST RECENT DAY")
print("=" * 120)

latest_query = """
SELECT
    td.ticker,
    td.side,
    td.model_edge,
    td.ensemble_agree,
    td.composite_score,
    td.market_mid,
    s.pnl_cents,
    DATE(td.ts) as trade_date
FROM trade_decisions td
LEFT JOIN settlements s ON td.ticker = s.ticker
WHERE td.action != 'skip'
  AND DATE(td.ts) = (SELECT MAX(DATE(ts)) FROM trade_decisions WHERE action != 'skip')
ORDER BY td.ts DESC
"""

rows = conn.execute(latest_query).fetchall()
if rows:
    print(f"\nTotal {len(rows)} trades on {rows[0]['trade_date']}")
    winners = sum(1 for r in rows if r['pnl_cents'] and r['pnl_cents'] > 0)
    losers = sum(1 for r in rows if r['pnl_cents'] and r['pnl_cents'] < 0)
    pending = sum(1 for r in rows if not r['pnl_cents'])
    total_pnl = sum(r['pnl_cents'] or 0 for r in rows) / 100

    print(f"  {winners} winners, {losers} losers, {pending} pending = ${total_pnl:.2f} total")

    # Show worst losers
    losers_list = [r for r in rows if r['pnl_cents'] and r['pnl_cents'] < 0]
    if losers_list:
        print(f"\nWorst losses:")
        for r in sorted(losers_list, key=lambda x: x['pnl_cents'])[:5]:
            print(f"  {r['ticker']:25s} {r['side'].upper():3s} | edge={r['model_edge']:+.4f} | ensemble={r['ensemble_agree']:.1%} | ${r['pnl_cents']/100:.2f}")
