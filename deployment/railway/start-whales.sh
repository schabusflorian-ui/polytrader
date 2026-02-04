#!/bin/bash
set -e
echo "=== Starting Polytrader Whales Service ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting whale tracking ==="
# Whale interval: 900s (15 min) for fresh signals, flow interval: 300s (5 min)
exec python scripts/core/start/start_whale_tracking.py --whale-interval 900 --flow-interval 300
