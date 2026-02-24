#!/bin/bash
# Check Redis status across all Railway services
# This checks deployment logs for cache initialization messages

echo "=========================================="
echo "Checking Redis Status Across All Services"
echo "=========================================="
echo ""

services=(
    "api"
    "paper-trading"
    "factor-calculation"
    "data-collection"
    "orderbook-collection"
    "insider-detection"
    "polytrader-intelligence"
    "polytrader-whales"
    "whale-monitoring"
)

for service in "${services[@]}"; do
    echo "Service: $service"
    echo "---"

    # Check recent deployment logs for cache initialization
    # This searches the actual Railway deployment logs
    result=$(railway logs --service "$service" --tail 200 2>/dev/null | \
        grep -E "(redis_cache_initialized|in_memory_cache_initialized)" | \
        head -1)

    if echo "$result" | grep -q "redis_cache_initialized"; then
        echo "✅ Redis is working"
        echo "$result"
    elif echo "$result" | grep -q "in_memory_cache_initialized"; then
        echo "❌ Using in-memory cache (Redis not connected)"
        echo "$result"
    else
        echo "⚠️  No cache initialization logs found"
    fi

    echo ""
done

echo "=========================================="
echo "Summary"
echo "=========================================="
echo ""
echo "If you see 'redis_cache_initialized' → Redis is working ✅"
echo "If you see 'in_memory_cache_initialized' → Need to troubleshoot ❌"
echo ""
echo "To check a specific service in detail:"
echo "  railway logs --service <service-name> | grep redis"
