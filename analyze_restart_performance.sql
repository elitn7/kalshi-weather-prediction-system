-- Analysis: Performance PRE and POST restart
-- Shows metrics separately for each configuration period

WITH restart_periods AS (
  SELECT
    ROW_NUMBER() OVER (ORDER BY id) as period_num,
    id as restart_id,
    ts as restart_ts,
    min_trade_price_cents,
    min_model_edge_daily,
    max_model_market_disagreement,
    min_ensemble_agree
  FROM restart_markers
  ORDER BY ts
),
periods_with_bounds AS (
  SELECT
    rp.period_num,
    rp.restart_id,
    rp.restart_ts,
    rp.min_trade_price_cents,
    rp.min_model_edge_daily,
    rp.max_model_market_disagreement,
    rp.min_ensemble_agree,
    COALESCE(LAG(rp.restart_ts) OVER (ORDER BY rp.ts), '2000-01-01') as period_start,
    rp.restart_ts as period_end
  FROM restart_periods rp
),
unique_trades AS (
  SELECT
    pwb.period_num,
    pwb.restart_id,
    pwb.restart_ts,
    pwb.min_trade_price_cents,
    pwb.min_model_edge_daily,
    pwb.max_model_market_disagreement,
    d.side,
    ABS(d.model_prob - d.market_mid) as disagreement,
    s.pnl_cents,
    CASE WHEN s.pnl_cents > 0 THEN 1 ELSE 0 END as win,
    ROW_NUMBER() OVER (PARTITION BY d.ticker, d.side, d.price_cents, d.contracts ORDER BY d.ts) as dup_num
  FROM periods_with_bounds pwb
  JOIN trade_decisions d ON d.ts > pwb.period_start AND d.ts <= pwb.period_end AND d.action != 'skip'
  LEFT JOIN settlements s ON d.ticker = s.ticker AND d.side = s.side AND d.price_cents = s.entry_price AND d.contracts = s.contracts
  WHERE s.pnl_cents IS NOT NULL
),
unique_only AS (
  SELECT * FROM unique_trades WHERE dup_num = 1
),
summary_by_period AS (
  SELECT
    CASE WHEN period_num = 0 THEN 'PRE_RESTART' ELSE 'PERIOD_' || period_num END as period,
    restart_ts,
    min_trade_price_cents,
    min_model_edge_daily,
    max_model_market_disagreement,
    side,
    COUNT(*) as trades,
    ROUND(SUM(win) * 100.0 / COUNT(*), 1) as win_rate_pct,
    SUM(pnl_cents) as total_pnl_cents,
    ROUND(SUM(pnl_cents) * 1.0 / COUNT(*), 0) as avg_pnl_cents,
    ROUND(AVG(disagreement), 4) as avg_disagreement
  FROM unique_only
  GROUP BY period_num, side
  ORDER BY period_num, side
)
SELECT * FROM summary_by_period;
