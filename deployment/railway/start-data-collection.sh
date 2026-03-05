#!/bin/bash
set -e  # Exit on any error

echo "========================================"
echo "POLYTRADER DATA COLLECTION STARTUP"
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

# Step 3: Start data collection with tiered orderbook collection
echo "Step 3/3: Starting data collection..."
echo "Configuration:"
echo "  - Min liquidity: 500"
echo "  - OHLCV limit: 500 markets"
echo "  - OHLCV interval: 5 minutes"
echo "  - Discovery interval: 15 minutes"
echo "  - Tiered orderbook collection enabled"
echo "    - Tier 1: 200 markets @ 5 min"
echo "    - Tier 2: 300 markets @ 15 min"
echo "    - Tier 3: Enabled @ 10 min"
echo "  - REST OHLCV polling: ENABLED"
echo "    - Limit: 5000 TMA/whale markets"
echo "    - Interval: 30 minutes"
echo "    - Rate: 5 req/s, fidelity: 5-min bars, 24h lookback"
echo "========================================"
exec python scripts/core/start/start_unified_collection.py \
    --min-liquidity 500 \
    --ohlcv-limit 500 \
    --ohlcv-interval 5 \
    --discovery-interval 15 \
    --orderbook-tiered \
    --orderbook-tier1-limit 200 \
    --orderbook-tier1-interval 300 \
    --orderbook-tier2-limit 300 \
    --orderbook-tier2-interval 900 \
    --orderbook-tier3-enabled \
    --orderbook-tier3-interval 600 \
    --rest-ohlcv-limit 5000 \
    --rest-ohlcv-interval 30 \
    --rest-ohlcv-rate 5.0
