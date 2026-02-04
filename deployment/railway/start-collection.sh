#!/bin/bash
set -e
echo "=== Starting Polytrader Data Collection ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting collection with market discovery ==="
# Cap OHLCV and orderbook to avoid CLOB rate limit and WebSocket overload (~31k outcomes otherwise).
# Do not use --all here; it forces limit=0. See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md
exec python scripts/core/start/start_unified_collection.py --min-liquidity 500 --ohlcv-limit 500 --orderbook-limit 500 --ohlcv-interval 5 --orderbook-interval 300 --discovery-interval 15
