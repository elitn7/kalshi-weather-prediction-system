-- Track cumulative performance of v2026-06-15-frozen
-- Run this periodically to monitor, DON'T make changes based on it until 50+ trades

WITH unique_trades AS (
  SELECT
    d.ticker,
    d.side,
    ABS(d.model_prob - d.market_mid) as disagreement,
    s.pnl_cents,
    CASE WHEN s.pnl_cents > 0 THEN 1 ELSE 0 END as win,
    s.ts,
    ROW_NUMBER() OVER (PARTITION BY d.ticker, d.side, d.price_cents, d.contracts ORDER BY d.ts) as dup_num
  FROM trade_decisions d
  LEFT JOIN settlements s
    ON d.ticker = s.ticker
    AND d.side = s.side
    AND d.price_cents = s.entry_price
    AND d.contracts = s.contracts
  WHERE d.action != 'skip' AND s.pnl_cents IS NOT NULL AND s.ts >= '2026-06-16'
),
unique_only AS (
  SELECT * FROM unique_trades WHERE dup_num = 1
),
summary AS (
  SELECT
    COUNT(*) as total_trades,
    SUM(win) as total_wins,
    ROUND(SUM(win) * 100.0 / COUNT(*), 1) as overall_win_rate_pct,
    SUM(pnl_cents) as total_pnl_cents,
    ROUND(SUM(pnl_cents) / 100.0, 2) as total_pnl_dollars,
    ROUND(SUM(pnl_cents) * 1.0 / COUNT(*), 0) as avg_pnl_cents,
    SUM(CASE WHEN side = 'yes' THEN pnl_cents ELSE 0 END) as yes_pnl_cents,
    SUM(CASE WHEN side = 'no' THEN pnl_cents ELSE 0 END) as no_pnl_cents
  FROM unique_only
),
by_disagreement AS (
  SELECT
    CASE
      WHEN disagreement < 0.10 THEN '0.00-0.10'
      WHEN disagreement < 0.20 THEN '0.10-0.20'
      WHEN disagreement < 0.30 THEN '0.20-0.30'
      WHEN disagreement < 0.40 THEN '0.30-0.40'
      ELSE '0.40+'
    END as disagreement_bucket,
    COUNT(*) as bucket_trades,
    ROUND(SUM(win) * 100.0 / COUNT(*), 1) as bucket_win_rate,
    ROUND(SUM(pnl_cents) * 1.0 / COUNT(*), 0) as bucket_avg_pnl_cents,
    ROUND(SUM(pnl_cents) / 100.0, 2) as bucket_total_pnl_dollars
  FROM unique_only
  GROUP BY disagreement_bucket
)
SELECT '=== CUMULATIVE SUMMARY ===' as section
UNION ALL
SELECT 'Settled Trades: ' || total_trades FROM summary
UNION ALL
SELECT 'Win Rate: ' || overall_win_rate_pct || '%' FROM summary
UNION ALL
SELECT 'Total PnL: $' || total_pnl_dollars FROM summary
UNION ALL
SELECT 'Avg PnL/Trade: ' || avg_pnl_cents || '¢' FROM summary
UNION ALL
SELECT 'YES side PnL: $' || (yes_pnl_cents / 100.0) FROM summary
UNION ALL
SELECT 'NO side PnL: $' || (no_pnl_cents / 100.0) FROM summary
UNION ALL
SELECT ''
UNION ALL
SELECT '=== BY DISAGREEMENT BUCKET ===' as section
UNION ALL
SELECT 'Bucket | Trades | Win% | Avg PnL | Total PnL'
UNION ALL
SELECT disagreement_bucket || ' | ' || bucket_trades || ' | ' || bucket_win_rate || '% | ' || bucket_avg_pnl_cents || '¢ | $' || bucket_total_pnl_dollars
FROM by_disagreement
ORDER BY disagreement_bucket;
