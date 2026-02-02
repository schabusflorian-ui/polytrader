#!/bin/bash
# Start script for data-collection service on Railway
# Bootstraps database, then starts data collection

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

# Start data collection
echo "Starting data collection..."
exec python scripts/core/start/start_unified_collection.py \
    --ohlcv-limit 200 \
    --orderbook-limit 100 \
    --ohlcv-interval 5 \
    --orderbook-interval 300
