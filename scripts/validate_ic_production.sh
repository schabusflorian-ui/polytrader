#!/bin/bash
# Quick validation script for IC computation in production
# Run this after deployment completes

echo "==================================================================="
echo "IC COMPUTATION PRODUCTION VALIDATION"
echo "==================================================================="
echo ""

echo "📋 Checking deployment status..."
COMMIT=$(git rev-parse HEAD | cut -c1-7)
echo "Latest commit: $COMMIT"
echo ""

echo "==================================================================="
echo "RAILWAY LOG CHECKS (Last 1000 lines)"
echo "==================================================================="
echo ""

# Check if Railway CLI is installed
if ! command -v railway &> /dev/null; then
    echo "⚠️  Railway CLI not installed"
    echo "Install: npm i -g @railway/cli"
    echo "Then run: railway login"
    exit 1
fi

echo "✅ Checking IC service initialization..."
railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "ic_computation_service_initialized" | tail -3
echo ""

echo "✅ Checking for critical errors..."
ERRORS=$(railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "\[CRITICAL\].*ic" | wc -l)
if [ "$ERRORS" -eq 0 ]; then
    echo "✅ No critical IC errors found"
else
    echo "❌ Found $ERRORS critical errors:"
    railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "\[CRITICAL\].*ic" | tail -5
fi
echo ""

echo "✅ Checking IC computation runs..."
railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "ic_computation_started\|ic_computation_completed" | tail -5
echo ""

echo "✅ Checking signal cache activity..."
CACHE_HITS=$(railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "signal_cache_hit" | wc -l)
CACHE_MISSES=$(railway logs -s trading-loop --tail 1000 2>/dev/null | grep -i "signal_cache_miss" | wc -l)
echo "Cache hits: $CACHE_HITS"
echo "Cache misses: $CACHE_MISSES"
if [ "$CACHE_HITS" -gt 0 ]; then
    echo "✅ Signal caching is ACTIVE!"
else
    echo "⚠️  No cache hits yet (IC may not have run)"
fi
echo ""

echo "==================================================================="
echo "NEXT STEPS"
echo "==================================================================="
echo ""
echo "1. If IC service initialized: ✅ Wait 24h for auto-run OR trigger manually"
echo "2. If critical errors: ❌ Share full traceback for debugging"
echo "3. If no cache activity: ⏳ Normal if IC hasn't run yet"
echo ""
echo "Manual trigger command:"
echo "  railway shell -s trading-loop"
echo "  python scripts/trigger_ic_computation.py"
echo ""
