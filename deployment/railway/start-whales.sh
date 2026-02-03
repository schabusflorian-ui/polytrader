#!/bin/bash
set -e
echo "=== Starting Polytrader Whales Service ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting whale tracking ==="
exec python scripts/core/start/start_whale_tracking.py --whale-interval 21600 --flow-interval 300
