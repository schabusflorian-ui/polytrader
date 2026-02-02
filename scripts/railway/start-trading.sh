#!/bin/bash
# Start script for trading-loop service on Railway
# Runs migrations first, then starts the trading loop

set -e

echo "=== Starting Polytrader Trading Loop ==="
echo "Timestamp: $(date)"
echo ""

# Run migrations first (idempotent)
echo "Running database migrations..."
python deployment/railway/run-migrations.py || {
    echo "Warning: Some migrations may have failed, but continuing..."
}
echo ""

# Start the trading loop
echo "Starting trading loop..."
exec python -m polytrader.orchestration.trading_loop
