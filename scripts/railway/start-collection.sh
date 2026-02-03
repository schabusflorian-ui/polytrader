#!/bin/bash
# Start script for data-collection service on Railway
# Bootstraps database, then starts data collection with NO LIMITS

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

# Start data collection with NO LIMITS (--all flag)
# Collects for all active markets meeting minimum liquidity threshold
echo "Starting data collection (unlimited mode)..."
exec python scripts/core/start/start_unified_collection.py \
    --all \
    --min-liquidity 500 \
    --ohlcv-interval 5 \
    --orderbook-interval 300 \
    --discovery-interval 15
