#!/bin/bash
set -e
echo "=== Starting Polytrader Trading Loop ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting trading loop ==="
exec python -m polytrader.orchestration.trading_loop
