#!/bin/bash
set -e
echo "=== Starting Polytrader Intelligence Service ==="
python deployment/railway/bootstrap-database.py
echo "=== Starting intelligence ==="
exec python scripts/core/start/start_intelligence_service.py
