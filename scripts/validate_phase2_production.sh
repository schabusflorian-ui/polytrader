#!/bin/bash
# Phase 2 Production Validation Script
# Checks Railway logs for batch canonicalization health

set -e

echo "🔍 Phase 2 Production Validation"
echo "=================================="
echo ""

# Check if railway CLI is installed
if ! command -v railway &> /dev/null; then
    echo "❌ Railway CLI not found. Install with: npm install -g @railway/cli"
    exit 1
fi

echo "✅ Railway CLI installed"
echo ""

# Check 1: Recent batch upserts
echo "📊 Check 1: Batch Upsert Events (last hour)"
echo "-------------------------------------------"
BATCH_COUNT=$(railway logs --since 1h 2>/dev/null | grep -c "batch_upsert_complete" || echo "0")
echo "Batch upserts found: $BATCH_COUNT"

if [ "$BATCH_COUNT" -gt 0 ]; then
    echo "✅ Batch processing is active"
    echo ""
    echo "Recent batch sizes:"
    railway logs --since 1h 2>/dev/null | grep "batch_upsert_complete" | tail -5 | jq -r '.markets_upserted' 2>/dev/null || echo "(jq not installed, skipping JSON parsing)"
else
    echo "⚠️  No batch upserts in last hour (may be normal if no new markets)"
fi
echo ""

# Check 2: Batch failures
echo "🚨 Check 2: Batch Failures (last hour)"
echo "--------------------------------------"
FAIL_COUNT=$(railway logs --since 1h 2>/dev/null | grep -c "batch_upsert_failed" || echo "0")
echo "Batch failures: $FAIL_COUNT"

if [ "$FAIL_COUNT" -eq 0 ]; then
    echo "✅ No batch failures detected"
else
    echo "⚠️  Batch failures found - checking details..."
    railway logs --since 1h 2>/dev/null | grep "batch_upsert_failed" | tail -3
fi
echo ""

# Check 3: Discovery cycle completion
echo "🔄 Check 3: Discovery Cycles (last hour)"
echo "----------------------------------------"
DISCOVERY_COUNT=$(railway logs --since 1h 2>/dev/null | grep -c "market_discovery_completed" || echo "0")
echo "Discovery cycles completed: $DISCOVERY_COUNT"

if [ "$DISCOVERY_COUNT" -gt 0 ]; then
    echo "✅ Discovery is running"
    echo ""
    echo "Recent cycle stats:"
    railway logs --since 1h 2>/dev/null | grep "market_discovery_completed" | tail -3 | jq -r '{synced: .synced_count, skipped: .skipped_count}' 2>/dev/null || echo "(jq not installed, skipping JSON parsing)"
else
    echo "⚠️  No completed discovery cycles in last hour"
fi
echo ""

# Check 4: ERROR logs
echo "❌ Check 4: ERROR Logs (last hour)"
echo "----------------------------------"
ERROR_COUNT=$(railway logs --since 1h 2>/dev/null | grep -c '"level":"error"' || echo "0")
echo "ERROR logs found: $ERROR_COUNT"

if [ "$ERROR_COUNT" -lt 50 ]; then
    echo "✅ ERROR count acceptable (Kelly fix reduced false errors)"
else
    echo "⚠️  High ERROR count - investigating..."
    echo "Recent errors:"
    railway logs --since 1h 2>/dev/null | grep '"level":"error"' | tail -5 | jq -r '.event' 2>/dev/null || echo "(jq not installed, skipping JSON parsing)"
fi
echo ""

# Check 5: Connection pool health
echo "🔌 Check 5: Connection Pool Health (last hour)"
echo "----------------------------------------------"
CONN_ERRORS=$(railway logs --since 1h 2>/dev/null | grep -c "Connection reset" || echo "0")
echo "Connection reset errors: $CONN_ERRORS"

if [ "$CONN_ERRORS" -eq 0 ]; then
    echo "✅ No connection pool exhaustion"
else
    echo "❌ Connection pool issues detected - Phase 2 may not be fully effective"
fi
echo ""

# Summary
echo "📋 Validation Summary"
echo "====================="
echo ""

SCORE=0
MAX_SCORE=5

[ "$BATCH_COUNT" -gt 0 ] && SCORE=$((SCORE + 1))
[ "$FAIL_COUNT" -eq 0 ] && SCORE=$((SCORE + 1))
[ "$DISCOVERY_COUNT" -gt 0 ] && SCORE=$((SCORE + 1))
[ "$ERROR_COUNT" -lt 50 ] && SCORE=$((SCORE + 1))
[ "$CONN_ERRORS" -eq 0 ] && SCORE=$((SCORE + 1))

echo "Health Score: $SCORE/$MAX_SCORE"
echo ""

if [ "$SCORE" -eq 5 ]; then
    echo "✅ Phase 2 is working correctly in production!"
    echo "   Continue monitoring for 24-48 hours."
elif [ "$SCORE" -ge 3 ]; then
    echo "⚠️  Phase 2 is mostly working, but monitor closely."
    echo "   Review warnings above and check logs for details."
else
    echo "❌ Phase 2 may have issues. Review logs and consider rollback."
    echo "   Run: railway logs --follow | grep batch_upsert_failed"
fi
echo ""

echo "📖 For detailed monitoring, see:"
echo "   docs/deployment/PHASE2_PRODUCTION_MONITORING.md"
echo ""

echo "🔗 Quick commands:"
echo "   railway logs --follow                              # Live logs"
echo "   railway logs | grep batch_upsert_complete         # Batch events"
echo "   railway logs | grep canonicalize_batch_complete   # Canonicalization"
echo ""