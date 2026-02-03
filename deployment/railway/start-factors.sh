#!/bin/bash
set -e
echo "=== Starting Polytrader Factors Service ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting factors ==="
exec python scripts/core/start/start_factor_calculation_service.py
