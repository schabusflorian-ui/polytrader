-- IC Computation Database Validation Script
-- Run this against production PostgreSQL to verify IC metrics are being stored

-- =================================================================
-- 1. Check if strategy_ic_metrics table exists
-- =================================================================
SELECT
    'Table Exists: ' || CASE
        WHEN EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'strategy_ic_metrics'
        ) THEN '✅ YES'
        ELSE '❌ NO'
    END as status;

-- =================================================================
-- 2. Verify schema has correct columns (not old bug names)
-- =================================================================
SELECT
    column_name,
    data_type,
    CASE
        WHEN column_name = 'ic_pvalue' THEN '✅ Correct (was p_value in bug)'
        WHEN column_name = 'num_signals' THEN '✅ Correct (was n_samples in bug)'
        WHEN column_name = 'analysis_timestamp' THEN '✅ Correct (was calculated_at in bug)'
        ELSE 'OK'
    END as validation
FROM information_schema.columns
WHERE table_name = 'strategy_ic_metrics'
  AND column_name IN ('ic_pvalue', 'num_signals', 'analysis_timestamp', 'p_value', 'n_samples', 'calculated_at')
ORDER BY column_name;

-- =================================================================
-- 3. Check if any IC metrics have been stored
-- =================================================================
SELECT
    COUNT(*) as total_ic_metrics,
    COUNT(DISTINCT strategy_name) as unique_strategies,
    MAX(analysis_timestamp) as most_recent_analysis,
    MIN(analysis_timestamp) as oldest_analysis
FROM strategy_ic_metrics;

-- =================================================================
-- 4. Show recent IC metrics (last 10)
-- =================================================================
SELECT
    strategy_name,
    ic,
    ic_pvalue,
    num_signals,
    status,
    analysis_timestamp,
    lookback_days,
    CASE
        WHEN is_significant THEN '✅ Significant'
        ELSE '⚠️ Not Significant'
    END as significance
FROM strategy_ic_metrics
ORDER BY analysis_timestamp DESC
LIMIT 10;

-- =================================================================
-- 5. Check for strategies with strong IC (predictive edge)
-- =================================================================
SELECT
    strategy_name,
    ic,
    ic_pvalue,
    num_signals,
    status
FROM strategy_ic_metrics
WHERE ic > 0.10 AND is_significant = true
ORDER BY ic DESC
LIMIT 5;

-- =================================================================
-- 6. Validate data quality (no NULL critical fields)
-- =================================================================
SELECT
    'Data Quality: ' || CASE
        WHEN COUNT(*) = 0 THEN '✅ All required fields populated'
        ELSE '❌ Found ' || COUNT(*) || ' rows with NULL critical fields'
    END as status
FROM strategy_ic_metrics
WHERE ic IS NULL
   OR ic_pvalue IS NULL
   OR num_signals IS NULL
   OR status IS NULL;

-- =================================================================
-- 7. Check outcome store has data for IC computation
-- =================================================================
SELECT
    COUNT(*) as total_outcomes,
    COUNT(DISTINCT strategy_name) as unique_strategies,
    COUNT(CASE WHEN signal_timestamp IS NOT NULL THEN 1 END) as outcomes_with_signals,
    MAX(exit_timestamp) as most_recent_outcome
FROM trade_outcomes;

-- =================================================================
-- 8. Strategies with sufficient data for IC (80+ outcomes)
-- =================================================================
SELECT
    strategy_name,
    COUNT(*) as outcome_count,
    COUNT(CASE WHEN signal_timestamp IS NOT NULL THEN 1 END) as with_signals,
    CASE
        WHEN COUNT(*) >= 80 THEN '✅ Ready for IC'
        ELSE '⚠️ Needs ' || (80 - COUNT(*)) || ' more outcomes'
    END as status
FROM trade_outcomes
WHERE exit_timestamp > NOW() - INTERVAL '90 days'
GROUP BY strategy_name
ORDER BY outcome_count DESC
LIMIT 10;
