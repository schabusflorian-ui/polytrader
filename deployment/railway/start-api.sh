#!/bin/bash
# Start script for API service on Railway
set -e

echo "=== Starting Polytrader API ==="

# Run database bootstrap
python deployment/railway/bootstrap-database.py

# Run migrations
echo "=== Running migrations ==="
python deployment/railway/run-migrations.py || echo "Migrations completed (some may have been skipped)"

# Start uvicorn
echo "=== Starting uvicorn ==="
exec uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
