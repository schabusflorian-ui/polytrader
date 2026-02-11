#!/bin/bash
# Start script for Paper Trading service on Railway
set -e

echo "=== Starting Polytrader Paper Trading ==="
echo "Environment: ${ENVIRONMENT:-production}"
echo "Paper Trading: ${PAPER_TRADING:-false}"

# Verify paper trading mode
if [ "${PAPER_TRADING}" != "true" ]; then
    echo "ERROR: PAPER_TRADING must be 'true'"
    exit 1
fi

# Run database bootstrap
python deployment/railway/bootstrap-database.py

# Start paper trading with monitoring
echo "=== Starting Paper Trading Loop ==="
exec python scripts/start_paper_trading_with_monitoring.py
