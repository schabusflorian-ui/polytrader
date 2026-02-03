# Procfile for Railway Deployment
# Each line defines a process type that can be run as a separate service
#
# To use: In Railway dashboard, create a service for each process type
# and set the start command to the corresponding line below.

# API Server - Web service with health checks (exposed to internet)
# This runs database bootstrap on startup and serves the API
api: python deployment/railway/bootstrap-database.py && uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1

# Trading Loop - Background worker for signal generation and trade execution
trading: python deployment/railway/bootstrap-database.py && python -m polytrader.orchestration.trading_loop

# Data Collection - Background worker for OHLCV, orderbook, and market discovery
collection: python deployment/railway/bootstrap-database.py && python scripts/core/start/start_unified_collection.py --ohlcv-limit 200 --orderbook-limit 100 --ohlcv-interval 5 --orderbook-interval 300

# Frontend - React dashboard (needs separate service with Node.js)
# Build: cd frontend && npm install && npm run build
# Serve: npx serve -s frontend/dist -l $PORT
