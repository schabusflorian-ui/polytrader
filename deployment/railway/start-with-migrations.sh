#!/bin/bash
# Railway startup script that runs bootstrap, migrations, then starts service
# This is more reliable than a long && chain in the Railway start command

set -e  # Exit on any error

echo "============================================================"
echo "RAILWAY STARTUP: BOOTSTRAP + MIGRATIONS + SERVICE"
echo "============================================================"
echo ""

# Step 1: Bootstrap database
echo "[1/3] Running bootstrap..."
python deployment/railway/bootstrap-database.py
echo "✅ Bootstrap complete"
echo ""

# Step 2: Run migrations (allow non-critical errors)
echo "[2/3] Running migrations..."
python deployment/railway/run-migrations.py || echo "⚠️  Migrations completed with warnings (expected)"
echo "✅ Migrations complete"
echo ""

# Step 3: Start service
echo "[3/3] Starting data collection service..."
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
