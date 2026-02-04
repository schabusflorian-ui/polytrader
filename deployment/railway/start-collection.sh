#!/bin/bash
set -e
echo "=== Starting Polytrader Data Collection ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting collection with market discovery ==="
exec python scripts/core/start/start_unified_collection.py --all --min-liquidity 500 --ohlcv-interval 5 --orderbook-interval 300 --discovery-interval 15
