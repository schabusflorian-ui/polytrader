#!/bin/bash
# Check Expert Metrics Status
# 
# Quick dashboard to see if expert metrics are being collected and calculated
#
# Usage: ./scripts/check_expert_metrics.sh

export DATABASE_URL="postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader"

echo "═══════════════════════════════════════════════════════════════════════════════"
echo "                     EXPERT METRICS STATUS DASHBOARD"
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""

echo "📊 1. MARKET METRICS (Automatic Calculation)"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    timeframe,
    COUNT(*) as total_metrics,
    COUNT(DISTINCT market_id) as unique_markets,
    MAX(created_at) as latest_calculation,
    AVG(kelly_fraction) as avg_kelly,
    AVG(sharpe_ratio) as avg_sharpe
FROM market_metrics
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY timeframe
ORDER BY timeframe;
" 2>/dev/null || echo "❌ market_metrics table not populated yet"

echo ""
echo "💰 2. CLV TRACKING (Ed Thorp - Closing Line Value)"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    COALESCE(strategy_name, 'ALL') as strategy,
    COUNT(*) as total_bets,
    ROUND(AVG(clv)::numeric, 4) as avg_clv,
    ROUND((AVG(CASE WHEN positive_clv THEN 1.0 ELSE 0.0 END) * 100)::numeric, 1) as pct_positive_clv,
    CASE 
        WHEN COUNT(*) >= 1000 AND AVG(clv) > 0 AND AVG(CASE WHEN positive_clv THEN 1.0 ELSE 0.0 END) > 0.55
        THEN '✅ PROVEN EDGE'
        WHEN COUNT(*) < 100 THEN '⏳ NEED MORE DATA'
        ELSE '❌ NO EDGE'
    END as thorp_verdict
FROM bet_clv_tracking
WHERE timestamp > NOW() - INTERVAL '30 days'
GROUP BY ROLLUP(strategy_name)
ORDER BY COUNT(*) DESC NULLS LAST;
" 2>/dev/null || echo "No CLV data yet (will populate when markets close)"

echo ""
echo "🎯 3. PERFORMANCE TRACKING (Professional Gamblers)"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT * FROM performance_by_strategy
ORDER BY roi_pct DESC;
" 2>/dev/null || echo "No performance data yet (will populate when markets resolve)"

echo ""
echo "📈 4. STRATEGY CALIBRATION (Jim Simons)"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    strategy_name,
    ROUND(brier_score::numeric, 4) as brier,
    ROUND(expected_calibration_error::numeric, 4) as ece,
    n_predictions,
    CASE WHEN simons_approved THEN '✅ APPROVED' ELSE '❌ REJECTED' END as simons_verdict,
    calculation_date::date as last_calc
FROM strategy_calibration
WHERE calculation_date > NOW() - INTERVAL '14 days'
ORDER BY brier_score ASC;
" 2>/dev/null || echo "No calibration data yet (need 100+ resolved predictions per strategy)"

echo ""
echo "🔗 5. PORTFOLIO CORRELATIONS"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    COUNT(*) as correlation_pairs,
    ROUND(AVG(ABS(correlation))::numeric, 3) as avg_abs_corr,
    MAX(calculation_timestamp) as last_updated
FROM portfolio_correlations
WHERE calculation_timestamp > NOW() - INTERVAL '24 hours';
" 2>/dev/null || echo "No correlation data yet (will calculate hourly when positions exist)"

echo ""
echo "📊 6. ACTIVE POSITIONS"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    COUNT(*) as n_positions,
    ROUND(SUM(position_size)::numeric, 2) as total_exposure,
    ROUND(AVG(position_size)::numeric, 2) as avg_position_size,
    COUNT(DISTINCT strategy_name) as n_strategies
FROM active_positions;
" 2>/dev/null || echo "No active positions yet"

echo ""
echo "🏆 7. PORTFOLIO RISK SUMMARY"
echo "─────────────────────────────────────────────────────────────────────────────"
psql $DATABASE_URL -c "
SELECT 
    n_positions,
    ROUND(total_exposure::numeric, 2) as total_exposure,
    ROUND(avg_correlation::numeric, 3) as avg_correlation,
    ROUND(effective_n_positions::numeric, 2) as effective_n_positions,
    concentration_violations,
    CASE 
        WHEN n_positions = 0 THEN 'NO POSITIONS'
        WHEN concentration_violations = 0 AND effective_n_positions > n_positions * 0.5 
        THEN '✅ HEALTHY'
        ELSE '⚠️  RISK WARNING'
    END as portfolio_health
FROM portfolio_risk_summary;
" 2>/dev/null || echo "No portfolio risk data yet"

echo ""
echo "═══════════════════════════════════════════════════════════════════════════════"
echo "                           QUICK HEALTH CHECK"
echo "═══════════════════════════════════════════════════════════════════════════════"
echo ""

# Check if any data exists
METRICS_COUNT=$(psql $DATABASE_URL -t -c "SELECT COUNT(*) FROM market_metrics WHERE created_at > NOW() - INTERVAL '1 hour';" 2>/dev/null | tr -d ' ')
OHLCV_COUNT=$(psql $DATABASE_URL -t -c "SELECT COUNT(*) FROM ohlcv_bars WHERE timestamp > NOW() - INTERVAL '1 hour';" 2>/dev/null | tr -d ' ')

if [ -n "$METRICS_COUNT" ] && [ "$METRICS_COUNT" -gt 0 ]; then
    echo "✅ Market metrics are being calculated ($METRICS_COUNT in last hour)"
else
    echo "⚠️  No recent market metrics (check if OHLCV bars are being created)"
fi

if [ -n "$OHLCV_COUNT" ] && [ "$OHLCV_COUNT" -gt 0 ]; then
    echo "✅ OHLCV bars are being created ($OHLCV_COUNT in last hour)"
else
    echo "⚠️  No recent OHLCV bars (check data collection)"
fi

echo ""
echo "📝 Next Steps:"
echo "  1. If no data: Check continuous data collection is running"
echo "  2. If data exists: Start placing test bets to populate CLV/performance"
echo "  3. Set up cron: 0 * * * * python3 scripts/update_expert_metrics.py --all"
echo ""
echo "═══════════════════════════════════════════════════════════════════════════════"
