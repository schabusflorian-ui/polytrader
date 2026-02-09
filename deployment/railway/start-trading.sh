#!/bin/bash
# Railway startup script for Trading Loop service
set -e  # Exit on any error

echo "============================================================"
echo "POLYTRADER TRADING LOOP STARTUP"
echo "============================================================"
echo "Time: $(date -u +"%Y-%m-%d %H:%M:%S UTC")"
echo ""

# Step 1: Bootstrap database
echo "[1/3] Running bootstrap..."
python deployment/railway/bootstrap-database.py
if [ $? -ne 0 ]; then
    echo "❌ Bootstrap failed"
    exit 1
fi
echo "✅ Bootstrap complete"
echo ""

# Step 2: Run migrations
echo "[2/3] Running migrations..."
python deployment/railway/run-migrations.py
if [ $? -ne 0 ]; then
    echo "❌ Migrations failed"
    exit 1
fi
echo "✅ Migrations complete"
echo ""

# Step 3: Start trading loop
echo "[3/3] Starting trading loop..."
echo "============================================================"
exec python -m polytrader.orchestration.trading_loop
