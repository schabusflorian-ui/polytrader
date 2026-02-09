#!/bin/bash
# Verification script for market discovery fix

echo "=========================================="
echo "Market Discovery Verification"
echo "=========================================="
echo ""

echo "1. Checking for recent market discovery completion..."
railway logs -s data-collection 2>/dev/null | grep -E "discovery_step_3_complete|paginated_query_complete|market_discovery_complete" | tail -5

echo ""
echo "2. Checking for timeout errors..."
railway logs -s data-collection 2>/dev/null | grep "market_discovery_timeout" | tail -3

echo ""
echo "3. Checking health status..."
railway logs -s data-collection 2>/dev/null | grep "Health:" | tail -3

echo ""
echo "4. Checking database for fresh markets..."
echo "Run this query in Railway dashboard:"
echo "SELECT COUNT(*), MAX(updated_at) as latest FROM markets WHERE status = 'open';"

echo ""
echo "=========================================="
echo "Expected Results:"
echo "- discovery_step_3_complete should appear (no timeout)"
echo "- paginated_query_complete with batch count"
echo "- market_discovery(N) where N > 0"
echo "- Latest market update < 30 minutes ago"
echo "=========================================="
