#!/bin/bash
set -e
echo "=== Starting Polytrader Data Collection ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting collection ==="
exec python scripts/core/start/start_unified_collection.py --ohlcv-limit 200 --orderbook-limit 100 --ohlcv-interval 5 --orderbook-interval 300
