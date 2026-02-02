#!/bin/bash
# Start script for trading-loop service on Railway
# Bootstraps database, then starts the trading loop

set -e

echo "=== Starting Polytrader Trading Loop ==="
echo "Timestamp: $(date)"
echo ""

# Bootstrap database (idempotent)
echo "Bootstrapping database..."
python deployment/railway/bootstrap-database.py || {
    echo "Warning: Bootstrap may have had issues, but continuing..."
}
echo ""

# Start the trading loop
echo "Starting trading loop..."
exec python -m polytrader.orchestration.trading_loop
