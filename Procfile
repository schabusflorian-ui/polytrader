# Procfile for Railway Deployment
# Each line defines a process type that can be run as a separate service
#
# To use: In Railway dashboard, create a service for each process type
# and set the start command to the corresponding line below.

# API Server - Web service with health checks (exposed to internet)
# This runs migrations on startup and serves the API
api: python deployment/railway/run-migrations.py && uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1

# Trading Loop - Background worker for signal generation and trade execution
# Uses startup script that runs migrations first
trading: bash scripts/railway/start-trading.sh

# Data Collection - Background worker for OHLCV, orderbook, and market discovery
# Uses startup script that runs migrations first  
collection: bash scripts/railway/start-collection.sh
