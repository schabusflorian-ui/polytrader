#!/bin/bash
# Start script for data-collection service on Railway
# Capped to 500 markets to avoid CLOB rate limit and WebSocket overload.
# See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md

set -e

echo "=== Starting Polytrader Data Collection ==="
echo "Timestamp: $(date)"
echo ""

# Bootstrap database (idempotent)
echo "Bootstrapping database..."
python deployment/railway/bootstrap-database.py || {
    echo "Warning: Bootstrap may have had issues, but continuing..."
}
echo ""

# Start data collection with caps (500 OHLCV, 500 orderbook)
echo "Starting data collection (ohlcv_limit=500, orderbook_limit=500)..."
exec python scripts/core/start/start_unified_collection.py \
    --min-liquidity 500 \
    --ohlcv-limit 500 \
    --orderbook-limit 500 \
    --ohlcv-interval 5 \
    --orderbook-interval 300 \
    --discovery-interval 15
