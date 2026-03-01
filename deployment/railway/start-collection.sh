#!/bin/bash
# Railway startup script for Data Collection service
set -e  # Exit on any error

echo "============================================================"
echo "POLYTRADER DATA COLLECTION STARTUP"
echo "============================================================"
echo "Time: $(date -u +"%Y-%m-%d %H:%M:%S UTC")"
echo ""

# Step 1: Bootstrap database
echo "[1/3] Running bootstrap..."
python deployment/railway/bootstrap-database.py || echo "⚠️  Bootstrap completed with warnings"
echo "✅ Bootstrap complete"
echo ""

# Step 2: Run migrations (allow non-critical errors)
echo "[2/3] Running migrations..."
python deployment/railway/run-migrations.py || echo "⚠️  Migrations completed with warnings (expected)"
echo "✅ Migrations complete"
echo ""

# Step 3: Start data collection with tiered orderbook collection
echo "[3/3] Starting data collection..."
echo "Configuration:"
echo "  - Min liquidity: 500"
echo "  - OHLCV limit: 500 markets"
echo "  - OHLCV interval: 5 minutes"
echo "  - Discovery interval: 15 minutes"
echo "  - REST OHLCV polling: 5000 outcomes @ 30 min (5 req/s)"
echo "  - Tiered orderbook collection enabled"
echo "    - Tier 1: 200 markets @ 5 min"
echo "    - Tier 2: 300 markets @ 15 min"
echo "    - Tier 3: Enabled @ 10 min"
echo "============================================================"
# Cap OHLCV and orderbook to avoid CLOB rate limit and WebSocket overload (~31k outcomes otherwise).
# Do not use --all here; it forces limit=0. See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md
# Using tiered collection for better coverage (see docs/PHASE2_ORDERBOOK_COLLECTION_OPTIMIZATION.md)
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
