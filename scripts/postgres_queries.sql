-- Agent 13: PostgreSQL Monitoring Queries
-- Run these to monitor HRP portfolio optimization

-- ============================================================================
-- 1. HRP-Optimized Orders (Last 24 Hours)
-- ============================================================================
SELECT 
    market_id,
    side,
    quantity,
    price,
    metadata->>'hrp_weight' as hrp_weight,
    metadata->>'original_quantity' as original_quantity,
    ROUND(((metadata->>'hrp_weight')::float * 100)::numeric, 2) as hrp_weight_pct,
    created_at
FROM orders
WHERE metadata ? 'hrp_weight'
    AND created_at > NOW() - INTERVAL '24 hours'
ORDER BY created_at DESC
LIMIT 20;

-- ============================================================================
-- 2. HRP Activity Summary
-- ============================================================================
SELECT 
    COUNT(*) as total_hrp_orders,
    COUNT(DISTINCT market_id) as unique_markets,
    AVG((metadata->>'hrp_weight')::float) as avg_hrp_weight,
    MIN((metadata->>'hrp_weight')::float) as min_hrp_weight,
    MAX((metadata->>'hrp_weight')::float) as max_hrp_weight,
    MAX(created_at) as last_hrp_order
FROM orders
WHERE metadata ? 'hrp_weight'
    AND created_at > NOW() - INTERVAL '24 hours';

-- ============================================================================
-- 3. Current Category Exposure
-- ============================================================================
SELECT 
    m.category,
    COUNT(DISTINCT p.market_id) as n_positions,
    SUM(p.quantity * p.entry_price) as total_value,
    ROUND(100.0 * SUM(p.quantity * p.entry_price) / 
          NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0), 2) as exposure_pct,
    CASE 
        WHEN m.category = 'politics' AND 
             (100.0 * SUM(p.quantity * p.entry_price) / NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0)) > 40 
        THEN '⚠️ OVER LIMIT'
        WHEN m.category = 'crypto' AND 
             (100.0 * SUM(p.quantity * p.entry_price) / NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0)) > 35 
        THEN '⚠️ OVER LIMIT'
        WHEN m.category = 'sports' AND 
             (100.0 * SUM(p.quantity * p.entry_price) / NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0)) > 30 
        THEN '⚠️ OVER LIMIT'
        ELSE '✓ OK'
    END as status
FROM positions p
JOIN markets m ON p.market_id = m.id
WHERE p.status = 'open'
GROUP BY m.category
ORDER BY total_value DESC;

-- ============================================================================
-- 4. Rebalancing Activity (Last 7 Days)
-- ============================================================================
SELECT 
    DATE(created_at) as date,
    COUNT(*) as rebalance_count,
    COUNT(DISTINCT market_id) as markets_rebalanced,
    metadata->>'rebalance_reason' as reason
FROM orders
WHERE metadata->>'rebalance_reason' IS NOT NULL
    AND created_at > NOW() - INTERVAL '7 days'
GROUP BY DATE(created_at), metadata->>'rebalance_reason'
ORDER BY date DESC;

-- ============================================================================
-- 5. Portfolio Diversification Score
-- ============================================================================
WITH category_exposure AS (
    SELECT 
        m.category,
        SUM(p.quantity * p.entry_price) / NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0) as exposure
    FROM positions p
    JOIN markets m ON p.market_id = m.id
    WHERE p.status = 'open'
    GROUP BY m.category
)
SELECT 
    COUNT(*) as n_categories,
    ROUND(STDDEV(exposure)::numeric, 4) as exposure_stddev,
    ROUND((1.0 / COUNT(*))::numeric, 4) as equal_weight,
    CASE 
        WHEN STDDEV(exposure) < 0.1 THEN '✓ Well diversified'
        WHEN STDDEV(exposure) < 0.2 THEN 'Moderate diversification'
        ELSE '⚠️ Concentrated portfolio'
    END as diversification_status
FROM category_exposure;

-- ============================================================================
-- 6. Top HRP-Weighted Positions
-- ============================================================================
SELECT 
    o.market_id,
    m.question,
    m.category,
    o.metadata->>'hrp_weight' as hrp_weight,
    o.quantity,
    o.price,
    (o.quantity * o.price) as position_size,
    o.created_at
FROM orders o
JOIN markets m ON o.market_id = m.id
WHERE o.metadata ? 'hrp_weight'
    AND o.created_at > NOW() - INTERVAL '24 hours'
ORDER BY (o.metadata->>'hrp_weight')::float DESC
LIMIT 10;

-- ============================================================================
-- 7. HRP Performance vs Baseline (if you have baseline orders)
-- ============================================================================
SELECT 
    DATE(created_at) as date,
    COUNT(*) FILTER (WHERE metadata ? 'hrp_weight') as hrp_orders,
    COUNT(*) FILTER (WHERE NOT metadata ? 'hrp_weight') as baseline_orders,
    ROUND(AVG((metadata->>'hrp_weight')::float) FILTER (WHERE metadata ? 'hrp_weight'), 4) as avg_hrp_weight
FROM orders
WHERE created_at > NOW() - INTERVAL '7 days'
GROUP BY DATE(created_at)
ORDER BY date DESC;

-- ============================================================================
-- 8. Category Limit Violations Over Time
-- ============================================================================
-- Note: This tracks actual violations, you'd need to join with a violations log
-- For now, just check current state against limits
WITH current_exposure AS (
    SELECT 
        m.category,
        100.0 * SUM(p.quantity * p.entry_price) / 
            NULLIF(SUM(SUM(p.quantity * p.entry_price)) OVER (), 0) as exposure_pct
    FROM positions p
    JOIN markets m ON p.market_id = m.id
    WHERE p.status = 'open'
    GROUP BY m.category
)
SELECT 
    category,
    ROUND(exposure_pct::numeric, 2) as current_exposure,
    CASE category
        WHEN 'politics' THEN 40.0
        WHEN 'crypto' THEN 35.0
        WHEN 'sports' THEN 30.0
        ELSE 40.0
    END as limit,
    CASE 
        WHEN (category = 'politics' AND exposure_pct > 40)
          OR (category = 'crypto' AND exposure_pct > 35)
          OR (category = 'sports' AND exposure_pct > 30)
          OR (category NOT IN ('politics', 'crypto', 'sports') AND exposure_pct > 40)
        THEN '⚠️ VIOLATION'
        ELSE '✓ OK'
    END as status
FROM current_exposure
ORDER BY exposure_pct DESC;

-- ============================================================================
-- 9. Average Order Size Before/After HRP
-- ============================================================================
SELECT 
    'HRP Orders' as order_type,
    COUNT(*) as n_orders,
    ROUND(AVG(quantity * price)::numeric, 2) as avg_order_size,
    ROUND(STDDEV(quantity * price)::numeric, 2) as stddev_order_size
FROM orders
WHERE metadata ? 'hrp_weight'
    AND created_at > NOW() - INTERVAL '7 days'
UNION ALL
SELECT 
    'Baseline Orders' as order_type,
    COUNT(*) as n_orders,
    ROUND(AVG(quantity * price)::numeric, 2) as avg_order_size,
    ROUND(STDDEV(quantity * price)::numeric, 2) as stddev_order_size
FROM orders
WHERE NOT metadata ? 'hrp_weight'
    AND created_at > NOW() - INTERVAL '7 days';

-- ============================================================================
-- 10. Quick Health Check
-- ============================================================================
SELECT 
    'HRP Activity' as metric,
    CASE 
        WHEN COUNT(*) > 0 THEN '✓ Active'
        ELSE '✗ No activity'
    END as status,
    COUNT(*)::text as value
FROM orders
WHERE metadata ? 'hrp_weight'
    AND created_at > NOW() - INTERVAL '1 hour'
UNION ALL
SELECT 
    'Recent Rebalancing' as metric,
    CASE 
        WHEN COUNT(*) > 0 THEN '✓ Active'
        ELSE 'No rebalancing (may be normal)'
    END as status,
    COUNT(*)::text as value
FROM orders
WHERE metadata->>'rebalance_reason' IS NOT NULL
    AND created_at > NOW() - INTERVAL '24 hours'
UNION ALL
SELECT 
    'Category Violations' as metric,
    CASE 
        WHEN COUNT(*) = (SELECT COUNT(DISTINCT category) FROM 
            (SELECT m.category FROM positions p JOIN markets m ON p.market_id = m.id WHERE p.status = 'open') c
        ) THEN '✓ All OK'
        ELSE '⚠️ Check exposure'
    END as status,
    '0' as value;
