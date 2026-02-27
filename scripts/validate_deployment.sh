#!/bin/bash
# Production Deployment Validation Script
# Commits: 129b74e (P0 fixes) + 962ccc3 (hotfix)

echo "================================"
echo "Production Deployment Validation"
echo "================================"
echo ""

# Check 1: Position.market_value AttributeError elimination
echo "✓ Check 1: Position.market_value AttributeError..."
POSITION_ERROR_COUNT=$(railway logs --filter "'PositionModel' object has no attribute 'market_value'" --since 5m 2>/dev/null | wc -l)
if [ "$POSITION_ERROR_COUNT" -eq 0 ]; then
    echo "  ✅ PASS: No Position.market_value errors (was blocking trades)"
else
    echo "  ❌ FAIL: Found $POSITION_ERROR_COUNT Position.market_value errors"
fi
echo ""

# Check 2: Market.current_price AttributeError elimination
echo "✓ Check 2: Market.current_price AttributeError..."
MARKET_ERROR_COUNT=$(railway logs --filter "'Market' object has no attribute 'current_price'" --since 5m 2>/dev/null | wc -l)
if [ "$MARKET_ERROR_COUNT" -eq 0 ]; then
    echo "  ✅ PASS: No Market.current_price errors (was blocking arbitrage)"
else
    echo "  ❌ FAIL: Found $MARKET_ERROR_COUNT Market.current_price errors"
fi
echo ""

# Check 3: Volatility price loading
echo "✓ Check 3: Volatility database query implementation..."
VOLATILITY_LOADED=$(railway logs --filter "volatility_prices_loaded" --since 5m 2>/dev/null | grep -c "price_count")
VOLATILITY_NOT_IMPL=$(railway logs --filter "volatility_database_query_not_implemented" --since 5m 2>/dev/null | wc -l)
if [ "$VOLATILITY_LOADED" -gt 0 ] && [ "$VOLATILITY_NOT_IMPL" -eq 0 ]; then
    echo "  ✅ PASS: Volatility loading from database (found $VOLATILITY_LOADED events)"
else
    echo "  ⚠️  WARNING: Volatility may still be using defaults"
    echo "     Loaded events: $VOLATILITY_LOADED, Not implemented warnings: $VOLATILITY_NOT_IMPL"
fi
echo ""

# Check 4: estimated_prob metadata
echo "✓ Check 4: estimated_prob metadata in signals..."
CONFIDENCE_WARNING=$(railway logs --filter "using_confidence_as_probability" --since 5m 2>/dev/null | wc -l)
if [ "$CONFIDENCE_WARNING" -eq 0 ]; then
    echo "  ✅ PASS: No confidence fallback warnings"
else
    echo "  ⚠️  WARNING: Found $CONFIDENCE_WARNING confidence fallback warnings"
fi
echo ""

# Check 5: Arbitrage trade attempts
echo "✓ Check 5: Arbitrage opportunity handling..."
ARB_SUCCESS=$(railway logs --filter "arbitrage_opportunity_handling" --since 5m 2>/dev/null | grep -v "failed" | wc -l)
ARB_FAILED=$(railway logs --filter "arbitrage_opportunity_handling_failed" --since 5m 2>/dev/null | wc -l)
echo "  Arbitrage attempts: $ARB_SUCCESS successful, $ARB_FAILED failed"
if [ "$ARB_SUCCESS" -gt 0 ]; then
    echo "  ✅ PASS: Arbitrage processing working"
elif [ "$ARB_FAILED" -gt 0 ]; then
    echo "  ⚠️  WARNING: All arbitrage attempts failing (check error messages)"
else
    echo "  ℹ️  INFO: No arbitrage opportunities in last 5 minutes"
fi
echo ""

# Check 6: Overall error rate
echo "✓ Check 6: Overall error rate..."
TOTAL_ERRORS=$(railway logs --filter "level=error" --since 5m 2>/dev/null | wc -l)
echo "  Total errors in last 5 minutes: $TOTAL_ERRORS"
if [ "$TOTAL_ERRORS" -lt 5 ]; then
    echo "  ✅ PASS: Low error rate"
elif [ "$TOTAL_ERRORS" -lt 20 ]; then
    echo "  ⚠️  WARNING: Moderate error rate"
else
    echo "  ❌ FAIL: High error rate ($TOTAL_ERRORS errors)"
fi
echo ""

# Summary
echo "================================"
echo "Validation Summary"
echo "================================"
echo ""
echo "Critical Fixes:"
echo "  - Position.market_value: $([ $POSITION_ERROR_COUNT -eq 0 ] && echo '✅ Fixed' || echo '❌ Still broken')"
echo "  - Market.current_price:  $([ $MARKET_ERROR_COUNT -eq 0 ] && echo '✅ Fixed' || echo '❌ Still broken')"
echo ""
echo "Enhancements:"
echo "  - Volatility DB query:   $([ $VOLATILITY_LOADED -gt 0 ] && echo '✅ Working' || echo '⚠️  Check logs')"
echo "  - estimated_prob:        $([ $CONFIDENCE_WARNING -eq 0 ] && echo '✅ Working' || echo '⚠️  Check logs')"
echo ""
echo "Next steps:"
echo "  1. Monitor for 24 hours for trade execution"
echo "  2. Check position sizing accuracy"
echo "  3. Verify volatility calculations using real data"
echo ""
