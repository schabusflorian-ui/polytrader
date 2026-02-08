-- Migration: Add materialized views for dashboard performance
-- Date: 2026-02-08
-- Description: Creates materialized views for frequently accessed dashboard queries

-- ============================================================================
-- 1. MARKET METRICS SUMMARY
-- ============================================================================
-- Pre-aggregated market metrics for dashboard overview
-- Combines markets, outcomes, and latest metrics in single view

CREATE MATERIALIZED VIEW IF NOT EXISTS market_metrics_summary AS
SELECT
    m.id as market_id,
    m.slug,
    m.question as title,
    m.category,
    m.status,
    m.end_date,
    m.volume_24h,
    m.liquidity,
    m.created_at,
    COUNT(DISTINCT o.id) as outcome_count,
    jsonb_agg(
        jsonb_build_object(
            'outcome_id', o.id,
            'title', o.title,
            'price', o.price,
            'last_trade_price', o.last_trade_price,
            'volume', o.volume_24h,
            'liquidity', o.liquidity
        ) ORDER BY o.display_order
    ) as outcomes,
    -- Aggregate metrics
    SUM(o.volume_24h) as total_outcome_volume,
    MAX(o.updated_at) as last_outcome_update,
    -- Include market metadata
    m.metadata
FROM markets m
LEFT JOIN outcomes o ON m.id = o.market_id
WHERE m.status IN ('open', 'active')
  AND m.volume_24h > 0
GROUP BY m.id, m.slug, m.question, m.category, m.status, m.end_date,
         m.volume_24h, m.liquidity, m.created_at, m.metadata
ORDER BY m.volume_24h DESC NULLS LAST;

-- Index on materialized view for fast lookups
CREATE UNIQUE INDEX IF NOT EXISTS idx_market_metrics_summary_market_id
ON market_metrics_summary(market_id);

CREATE INDEX IF NOT EXISTS idx_market_metrics_summary_category
ON market_metrics_summary(category, volume_24h DESC);

CREATE INDEX IF NOT EXISTS idx_market_metrics_summary_status
ON market_metrics_summary(status, volume_24h DESC);

COMMENT ON MATERIALIZED VIEW market_metrics_summary IS
'Pre-aggregated market data with outcomes for dashboard. Refresh every 5-15 minutes.';

-- ============================================================================
-- 2. TOP LIQUIDITY MARKETS
-- ============================================================================
-- Top 100 markets by liquidity for quick dashboard display

CREATE MATERIALIZED VIEW IF NOT EXISTS top_liquidity_markets AS
SELECT
    m.id as market_id,
    m.slug,
    m.question as title,
    m.category,
    m.liquidity,
    m.volume_24h,
    m.end_date,
    m.status,
    COUNT(DISTINCT o.id) as outcome_count,
    AVG(o.price) as avg_outcome_price,
    MAX(o.updated_at) as last_update
FROM markets m
LEFT JOIN outcomes o ON m.id = o.market_id
WHERE m.status IN ('open', 'active')
  AND m.liquidity > 100  -- Only markets with meaningful liquidity
GROUP BY m.id, m.slug, m.question, m.category, m.liquidity,
         m.volume_24h, m.end_date, m.status
ORDER BY m.liquidity DESC
LIMIT 100;

-- Index for category filtering
CREATE INDEX IF NOT EXISTS idx_top_liquidity_markets_category
ON top_liquidity_markets(category);

COMMENT ON MATERIALIZED VIEW top_liquidity_markets IS
'Top 100 markets by liquidity. Refresh every 5-15 minutes.';

-- ============================================================================
-- 3. ACTIVE SIGNALS RECENT (Last 24 hours)
-- ============================================================================
-- Recent signals for dashboard signal feed

CREATE MATERIALIZED VIEW IF NOT EXISTS active_signals_recent AS
SELECT
    s.id as signal_id,
    s.market_id,
    s.outcome_id,
    s.strategy_name,
    s.direction,
    s.strength,
    s.confidence,
    s.timestamp as generated_at,
    s.metadata,
    -- Join market info
    m.question as market_title,
    m.category as market_category,
    m.status as market_status,
    -- Join outcome info
    o.title as outcome_title,
    o.price as outcome_price,
    -- Calculate age
    EXTRACT(EPOCH FROM (NOW() - s.timestamp)) / 60 as age_minutes
FROM unified_signals s
JOIN markets m ON s.market_id = m.id
JOIN outcomes o ON s.outcome_id = o.id
WHERE s.timestamp >= NOW() - INTERVAL '24 hours'
  AND m.status IN ('open', 'active')
  AND s.confidence >= 0.3  -- Minimum confidence threshold
ORDER BY s.timestamp DESC;

-- Indexes for filtering
CREATE INDEX IF NOT EXISTS idx_active_signals_recent_strategy
ON active_signals_recent(strategy_name, generated_at DESC);

CREATE INDEX IF NOT EXISTS idx_active_signals_recent_market
ON active_signals_recent(market_id, generated_at DESC);

CREATE INDEX IF NOT EXISTS idx_active_signals_recent_confidence
ON active_signals_recent(confidence DESC, generated_at DESC);

COMMENT ON MATERIALIZED VIEW active_signals_recent IS
'Recent signals (24h) with market context. Refresh every 5 minutes.';

-- ============================================================================
-- 4. TRADER LEADERBOARD
-- ============================================================================
-- Pre-computed trader rankings with performance metrics

CREATE MATERIALIZED VIEW IF NOT EXISTS trader_leaderboard AS
SELECT
    t.trader_address,
    t.total_volume,
    t.total_positions,
    t.win_rate,
    t.avg_position_size,
    t.last_trade_at,
    t.created_at as first_seen_at,
    -- Compute composite score
    COALESCE(tcs.composite_score, 0) as composite_score,
    COALESCE(tcs.sharpe_ratio, 0) as sharpe_ratio,
    COALESCE(tcs.profit_factor, 0) as profit_factor,
    COALESCE(tcs.whale_score, 0) as whale_score,
    COALESCE(tcs.consistency_score, 0) as consistency_score,
    -- ROI metrics
    CASE
        WHEN t.total_volume > 0 THEN
            (SELECT COALESCE(SUM(br.profit), 0) / NULLIF(t.total_volume, 0) * 100
             FROM bet_results br
             WHERE br.trader_address = t.trader_address)
        ELSE 0
    END as roi_pct,
    -- Activity metrics
    (SELECT COUNT(*) FROM bet_results br
     WHERE br.trader_address = t.trader_address
       AND br.resolution_timestamp >= NOW() - INTERVAL '30 days') as trades_30d,
    -- Rank
    ROW_NUMBER() OVER (ORDER BY COALESCE(tcs.composite_score, 0) DESC) as rank
FROM trader_profiles t
LEFT JOIN trader_composite_scores tcs ON t.trader_address = tcs.trader_address
WHERE t.total_volume > 1000  -- Minimum volume threshold
  AND t.total_positions >= 5  -- Minimum activity threshold
  AND t.last_trade_at >= NOW() - INTERVAL '90 days'  -- Active in last 90 days
ORDER BY COALESCE(tcs.composite_score, 0) DESC
LIMIT 500;  -- Top 500 traders

-- Index for fast lookups
CREATE UNIQUE INDEX IF NOT EXISTS idx_trader_leaderboard_address
ON trader_leaderboard(trader_address);

CREATE INDEX IF NOT EXISTS idx_trader_leaderboard_rank
ON trader_leaderboard(rank);

CREATE INDEX IF NOT EXISTS idx_trader_leaderboard_score
ON trader_leaderboard(composite_score DESC);

COMMENT ON MATERIALIZED VIEW trader_leaderboard IS
'Top 500 traders by composite score. Refresh every 1-4 hours.';

-- ============================================================================
-- 5. PORTFOLIO PERFORMANCE SUMMARY
-- ============================================================================
-- Aggregated portfolio performance metrics

CREATE MATERIALIZED VIEW IF NOT EXISTS portfolio_performance_summary AS
SELECT
    'overall' as portfolio_segment,
    COUNT(DISTINCT p.id) as total_positions,
    COUNT(DISTINCT p.market_id) as unique_markets,
    SUM(CASE WHEN p.quantity > 0 THEN p.quantity * COALESCE(o.price, p.avg_entry_price) ELSE 0 END) as total_exposure_usd,
    SUM(p.realized_pnl) as total_realized_pnl,
    SUM(p.unrealized_pnl) as total_unrealized_pnl,
    SUM(p.realized_pnl + p.unrealized_pnl) as total_pnl,
    AVG(CASE WHEN p.quantity != 0 THEN p.unrealized_pnl / NULLIF(p.cost_basis, 0) * 100 ELSE NULL END) as avg_position_return_pct,
    COUNT(CASE WHEN p.realized_pnl > 0 THEN 1 END)::FLOAT /
        NULLIF(COUNT(CASE WHEN p.realized_pnl != 0 THEN 1 END), 0) * 100 as win_rate_pct,
    NOW() as last_updated
FROM positions p
LEFT JOIN outcomes o ON p.outcome_id = o.id
WHERE p.quantity != 0 OR p.realized_pnl != 0

UNION ALL

-- By category breakdown
SELECT
    m.category as portfolio_segment,
    COUNT(DISTINCT p.id) as total_positions,
    COUNT(DISTINCT p.market_id) as unique_markets,
    SUM(CASE WHEN p.quantity > 0 THEN p.quantity * COALESCE(o.price, p.avg_entry_price) ELSE 0 END) as total_exposure_usd,
    SUM(p.realized_pnl) as total_realized_pnl,
    SUM(p.unrealized_pnl) as total_unrealized_pnl,
    SUM(p.realized_pnl + p.unrealized_pnl) as total_pnl,
    AVG(CASE WHEN p.quantity != 0 THEN p.unrealized_pnl / NULLIF(p.cost_basis, 0) * 100 ELSE NULL END) as avg_position_return_pct,
    COUNT(CASE WHEN p.realized_pnl > 0 THEN 1 END)::FLOAT /
        NULLIF(COUNT(CASE WHEN p.realized_pnl != 0 THEN 1 END), 0) * 100 as win_rate_pct,
    NOW() as last_updated
FROM positions p
LEFT JOIN outcomes o ON p.outcome_id = o.id
LEFT JOIN markets m ON p.market_id = m.id
WHERE (p.quantity != 0 OR p.realized_pnl != 0)
  AND m.category IS NOT NULL
GROUP BY m.category;

-- Index for filtering by segment
CREATE INDEX IF NOT EXISTS idx_portfolio_performance_segment
ON portfolio_performance_summary(portfolio_segment);

COMMENT ON MATERIALIZED VIEW portfolio_performance_summary IS
'Portfolio performance metrics aggregated overall and by category. Refresh every 15 minutes.';

-- ============================================================================
-- REFRESH POLICIES (to be set up in application code)
-- ============================================================================

-- Recommended refresh schedules:
-- - market_metrics_summary: Every 5-15 minutes (high frequency dashboard)
-- - top_liquidity_markets: Every 5-15 minutes (changes slowly)
-- - active_signals_recent: Every 5 minutes (near real-time signal feed)
-- - trader_leaderboard: Every 1-4 hours (changes slowly)
-- - portfolio_performance_summary: Every 15 minutes (moderate frequency)

-- Example refresh commands (to be scheduled):
-- REFRESH MATERIALIZED VIEW CONCURRENTLY market_metrics_summary;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY top_liquidity_markets;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY active_signals_recent;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY trader_leaderboard;
-- REFRESH MATERIALIZED VIEW CONCURRENTLY portfolio_performance_summary;

-- Note: CONCURRENTLY requires UNIQUE index on the view

-- ============================================================================
-- INITIAL REFRESH
-- ============================================================================

-- Perform initial refresh of all materialized views
REFRESH MATERIALIZED VIEW market_metrics_summary;
REFRESH MATERIALIZED VIEW top_liquidity_markets;
REFRESH MATERIALIZED VIEW active_signals_recent;
REFRESH MATERIALIZED VIEW trader_leaderboard;
REFRESH MATERIALIZED VIEW portfolio_performance_summary;

-- Analyze views for query optimization
ANALYZE market_metrics_summary;
ANALYZE top_liquidity_markets;
ANALYZE active_signals_recent;
ANALYZE trader_leaderboard;
ANALYZE portfolio_performance_summary;

-- ============================================================================
-- MONITORING QUERIES
-- ============================================================================

-- Check materialized view sizes and freshness:
-- SELECT
--     schemaname,
--     matviewname,
--     pg_size_pretty(pg_total_relation_size(schemaname||'.'||matviewname)) as size,
--     last_refresh
-- FROM pg_matviews
-- WHERE schemaname = 'public'
-- ORDER BY pg_total_relation_size(schemaname||'.'||matviewname) DESC;
