#!/bin/bash
set -e  # Exit on any error

echo "========================================"
echo "POLYTRADER TRADING LOOP STARTUP"
echo "========================================"
echo "Time: $(date -u +"%Y-%m-%d %H:%M:%S UTC")"
echo ""

# Step 1: Bootstrap
echo "Step 1/3: Running bootstrap..."
python deployment/railway/bootstrap-database.py
if [ $? -ne 0 ]; then
    echo "ERROR: Bootstrap failed"
    exit 1
fi
echo "✓ Bootstrap completed successfully"
echo ""

# Step 2: Migrations
echo "Step 2/3: Running migrations..."
python deployment/railway/run-migrations.py
if [ $? -ne 0 ]; then
    echo "ERROR: Migrations failed"
    exit 1
fi
echo "✓ Migrations completed successfully"
echo ""

# Step 3: Start trading loop
echo "Step 3/3: Starting trading loop..."
echo "========================================"
exec python -m polytrader.orchestration.trading_loop
