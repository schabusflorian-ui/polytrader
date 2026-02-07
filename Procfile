# Procfile for Railway Deployment
# Each line defines a process type that can be run as a separate service
#
# To use: In Railway dashboard, create a service for each process type
# and set the start command to the corresponding line below.
#
# CORE SERVICES (Required for trading):
# =====================================

# API Server - Web service with health checks (exposed to internet)
# Runs bootstrap + migrations on startup, then serves API
api: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1

# Trading Loop - Background worker for signal generation and trade execution
# Includes: IC computation, outcome tracking, resolution monitoring, risk monitoring,
#           tail position monitoring, recalibration, autonomous system phase 1
trading: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python -m polytrader.orchestration.trading_loop

# Data Collection - Background worker for OHLCV, orderbook, and market discovery
# Using smart tiered orderbook collection for better coverage with same API call volume.
# See docs/PHASE2_ORDERBOOK_COLLECTION_OPTIMIZATION.md for details.
collection: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python scripts/core/start/start_unified_collection.py --min-liquidity 500 --ohlcv-limit 500 --ohlcv-interval 5 --discovery-interval 15 --orderbook-tiered --orderbook-tier1-limit 200 --orderbook-tier1-interval 300 --orderbook-tier2-limit 300 --orderbook-tier2-interval 900 --orderbook-tier3-enabled --orderbook-tier3-interval 600

# ANALYTICS SERVICES (Recommended for full functionality):
# ========================================================

# Factor Calculation Service - Computes trading factors on tiered schedule
# Tier 1: Top 100 markets every 15 minutes
# Tier 2: All liquid markets every 60 minutes
factors: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python scripts/core/start/start_factor_calculation_service.py

# Intelligence Service - Market quality analysis, opportunity detection, anomaly detection
intelligence: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python scripts/core/start/start_intelligence_service.py

# Whale Tracking Service - Whale positions, flow metrics, trader performance
# Whale positions: every 6 hours, Flow metrics: every 5 minutes
whales: python deployment/railway/bootstrap-database.py && python deployment/railway/run-migrations.py && python scripts/core/start/start_whale_tracking.py --whale-interval 21600 --flow-interval 300

# FRONTEND (Separate Node.js service):
# ====================================
# Deploy as separate Railway service with Root Directory = "frontend"
# Uses frontend/nixpacks.toml for Node.js build
