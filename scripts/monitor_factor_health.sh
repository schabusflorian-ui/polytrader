#!/bin/bash
# Factor Analysis Health Check Script
# Monitors data freshness, calculation success, and service health

set -e

echo "========================================================================"
echo "  Factor Analysis Health Check"
echo "  $(date)"
echo "========================================================================"
echo ""

# Check if FactorCalculationService is running
echo "1. Service Status"
echo "------------------------------------------------------------------------"
if pgrep -f "factor_calculation_service" > /dev/null; then
    echo "✅ FactorCalculationService: RUNNING"
    ps aux | grep factor_calculation_service | grep -v grep | awk '{print "   PID: " $2 ", CPU: " $3 "%, MEM: " $4 "%"}'
else
    echo "❌ FactorCalculationService: NOT RUNNING"
    echo "   Start with: python scripts/start_factor_calculation_service.py"
fi
echo ""

# Check if whale tracking is running
if pgrep -f "start_whale_tracking" > /dev/null; then
    echo "✅ WhaleTrackingService: RUNNING"
    ps aux | grep start_whale_tracking | grep -v grep | awk '{print "   PID: " $2 ", CPU: " $3 "%, MEM: " $4 "%"}'
else
    echo "⚠️  WhaleTrackingService: NOT RUNNING"
    echo "   Start with: python scripts/start_whale_tracking.py"
fi
echo ""

# Check factor data freshness
echo "2. Data Freshness"
echo "------------------------------------------------------------------------"
psql -d polytrader -c "
SELECT 
    COUNT(*) as total_factors,
    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '1 hour') as fresh_1h,
    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '4 hours') as fresh_4h,
    COUNT(*) FILTER (WHERE smart_money_factor IS NOT NULL) as has_whale_data,
    COUNT(*) FILTER (WHERE momentum_factor IS NOT NULL) as has_momentum,
    ROUND(AVG(composite_score), 2) as avg_composite_score
FROM market_factor_scores;
" -t
echo ""

# Check whale data availability
echo "3. Whale Data Availability"
echo "------------------------------------------------------------------------"
psql -d polytrader -c "
SELECT 
    (SELECT COUNT(*) FROM trader_profiles) as trader_profiles,
    (SELECT COUNT(*) FROM trader_profiles WHERE api_last_updated > NOW() - INTERVAL '24 hours') as profiles_fresh_24h,
    (SELECT COUNT(*) FROM trader_market_activity) as trader_market_activity,
    (SELECT COUNT(*) FROM market_flow_metrics WHERE timestamp > NOW() - INTERVAL '1 hour') as flow_metrics_1h,
    (SELECT COUNT(*) FROM market_success_metrics) as success_metrics;
" -t
echo ""

# Check factor calculation success rate
echo "4. Factor Calculation Success Rate"
echo "------------------------------------------------------------------------"
psql -d polytrader -c "
WITH factor_stats AS (
    SELECT 
        COUNT(*) as total,
        COUNT(*) FILTER (WHERE liquidity_factor IS NOT NULL) as has_liquidity,
        COUNT(*) FILTER (WHERE momentum_factor IS NOT NULL) as has_momentum,
        COUNT(*) FILTER (WHERE smart_money_factor IS NOT NULL) as has_smart_money,
        COUNT(*) FILTER (WHERE whale_activity_factor IS NOT NULL) as has_whale,
        COUNT(*) FILTER (WHERE flow_imbalance_factor IS NOT NULL) as has_flow
    FROM market_factor_scores
    WHERE created_at > NOW() - INTERVAL '1 hour'
)
SELECT 
    total,
    ROUND(100.0 * has_liquidity / NULLIF(total, 0), 1) as liquidity_pct,
    ROUND(100.0 * has_momentum / NULLIF(total, 0), 1) as momentum_pct,
    ROUND(100.0 * has_smart_money / NULLIF(total, 0), 1) as smart_money_pct,
    ROUND(100.0 * has_whale / NULLIF(total, 0), 1) as whale_pct,
    ROUND(100.0 * has_flow / NULLIF(total, 0), 1) as flow_pct
FROM factor_stats;
" -t
echo ""

# Check category coverage
echo "5. Category Coverage"
echo "------------------------------------------------------------------------"
psql -d polytrader -c "
SELECT 
    m.category,
    COUNT(DISTINCT mfs.market_id) as markets_with_factors,
    ROUND(AVG(mfs.composite_score), 2) as avg_composite,
    COUNT(*) FILTER (WHERE mfs.smart_money_factor IS NOT NULL) as with_whale_data
FROM market_factor_scores mfs
JOIN markets m ON mfs.market_id = m.id
WHERE mfs.created_at > NOW() - INTERVAL '4 hours'
  AND m.category IS NOT NULL
GROUP BY m.category
ORDER BY markets_with_factors DESC
LIMIT 10;
" -t
echo ""

# Check for stale data (alert if data older than 6 hours)
echo "6. Staleness Alerts"
echo "------------------------------------------------------------------------"

OLDEST_FACTOR=$(psql -d polytrader -t -c "SELECT EXTRACT(EPOCH FROM (NOW() - MAX(created_at)))/3600 FROM market_factor_scores;" | tr -d ' ')
if (( $(echo "$OLDEST_FACTOR > 6" | bc -l) )); then
    echo "⚠️  ALERT: Factor data is ${OLDEST_FACTOR}h old (threshold: 6h)"
else
    echo "✅ Factor data freshness: OK (${OLDEST_FACTOR}h old)"
fi

OLDEST_WHALE=$(psql -d polytrader -t -c "SELECT EXTRACT(EPOCH FROM (NOW() - MAX(api_last_updated)))/3600 FROM trader_profiles;" | tr -d ' ')
if [ ! -z "$OLDEST_WHALE" ]; then
    if (( $(echo "$OLDEST_WHALE > 12" | bc -l) )); then
        echo "⚠️  ALERT: Trader profile data is ${OLDEST_WHALE}h old (threshold: 12h)"
    else
        echo "✅ Trader profile freshness: OK (${OLDEST_WHALE}h old)"
    fi
else
    echo "⚠️  WARNING: No trader profile data available"
fi

echo ""
echo "========================================================================"
echo "  Health Check Complete"
echo "========================================================================"
