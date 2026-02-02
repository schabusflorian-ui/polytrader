#!/bin/bash
# Start script for data-collection service on Railway
# Runs migrations first, then starts data collection

set -e

echo "=== Starting Polytrader Data Collection ==="
echo "Timestamp: $(date)"
echo ""

# Run migrations first (idempotent)
echo "Running database migrations..."
python deployment/railway/run-migrations.py || {
    echo "Warning: Some migrations may have failed, but continuing..."
}
echo ""

# Start data collection
echo "Starting data collection..."
exec python scripts/core/start/start_unified_collection.py \
    --ohlcv-limit 200 \
    --orderbook-limit 100 \
    --ohlcv-interval 5 \
    --orderbook-interval 300
