-- Does model_edge actually predict realized profitability?
-- Run this after collecting 50+ trades under the frozen strategy.
--
-- The hypothesis: higher model_edge should correlate with better realized EV
-- If not, the edge signal itself is broken and needs investigation.

WITH unique_trades AS (
  SELECT
    d.ticker,
    d.side,
    d.variable,
    d.price_cents,
    d.contracts,
    d.model_prob,
    d.market_mid,
    ABS(d.model_edge) as abs_edge,
    ABS(d.model_prob - d.market_mid) as disagreement,
    d.strategy_version,
    s.pnl_cents,
    CASE WHEN s.pnl_cents > 0 THEN 1 ELSE 0 END as win,
    ROW_NUMBER() OVER (PARTITION BY d.ticker, d.side, d.price_cents, d.contracts ORDER BY d.ts) as dup_num
  FROM trade_decisions d
  LEFT JOIN settlements s
    ON d.ticker = s.ticker
    AND d.side = s.side
    AND d.price_cents = s.entry_price
    AND d.contracts = s.contracts
  WHERE d.action != 'skip' AND s.pnl_cents IS NOT NULL AND d.strategy_version = 'v2026-06-15-frozen'
),
unique_only AS (
  SELECT * FROM unique_trades WHERE dup_num = 1
),
edge_buckets AS (
  SELECT
    CASE
      WHEN abs_edge < 0.05 THEN '0-5%'
      WHEN abs_edge < 0.10 THEN '5-10%'
      WHEN abs_edge < 0.15 THEN '10-15%'
      WHEN abs_edge < 0.20 THEN '15-20%'
      WHEN abs_edge < 0.25 THEN '20-25%'
      WHEN abs_edge < 0.30 THEN '25-30%'
      ELSE '30%+'
    END as edge_bucket,
    side,
    COUNT(*) as trades,
    ROUND(SUM(win) * 100.0 / COUNT(*), 1) as win_rate_pct,
    ROUND(SUM(pnl_cents) * 1.0 / COUNT(*), 0) as avg_pnl_cents,
    SUM(pnl_cents) as total_pnl_cents,
    ROUND(AVG(disagreement), 4) as avg_disagreement,
    ROUND(AVG(abs_edge), 4) as avg_edge
  FROM unique_only
  GROUP BY edge_bucket, side
)
SELECT * FROM edge_buckets
ORDER BY
  side,
  CASE edge_bucket
    WHEN '0-5%' THEN 1
    WHEN '5-10%' THEN 2
    WHEN '10-15%' THEN 3
    WHEN '15-20%' THEN 4
    WHEN '20-25%' THEN 5
    WHEN '25-30%' THEN 6
    ELSE 7
  END;
