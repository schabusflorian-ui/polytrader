# Railway Deployment Scripts

Scripts for deploying and verifying Polytrader on Railway.

## Overview

Polytrader can be deployed to Railway with the following services:

### Core Services (Required)

| Service | Procfile Entry | Description | Root Directory |
|---------|----------------|-------------|----------------|
| API | `api` | FastAPI backend with health checks | `/` (root) |
| Trading Loop | `trading` | Signal generation, execution, risk management | `/` (root) |
| Data Collection | `collection` | OHLCV, orderbook, market discovery | `/` (root) |
| Frontend | (separate service) | React dashboard | `/frontend` |
| PostgreSQL | (addon) | Database | N/A |

### Analytics Services (Recommended)

| Service | Procfile Entry | Description | Update Frequency |
|---------|----------------|-------------|------------------|
| Factor Calculation | `factors` | Trading factors (flow, whale, momentum) | Tier1: 15min, Tier2: 60min |
| Intelligence | `intelligence` | Market quality, opportunities, anomalies | Continuous |
| Whale Tracking | `whales` | Whale positions, flow metrics | Positions: 6h, Flow: 5min |

### What's Embedded in Trading Loop

These components run automatically inside the `trading` service:

- IC Computation (Information Coefficient analysis)
- Outcome Tracking (for edge estimation)
- Resolution Monitoring (market resolutions)
- Tail Position Monitoring (Taleb-style exits)
- Recalibration Orchestrator (Bill Benter concept)
- Autonomous System Phase 1 (live monitoring, ranking)
- Market Context Service (unified factors + metrics)
- Risk Monitoring (position risk checks)

## Quick Start

### 1. Deploy Backend Services

The backend services (API, Trading Loop, Data Collection) all use the root `Dockerfile`.

In Railway:
1. Create new project from GitHub repo
2. Railway auto-detects the Dockerfile
3. Set environment variables (see below)
4. Deploy

### 2. Deploy Frontend

The frontend requires a **separate service** with its own configuration.

In Railway:
1. Add new service to the project
2. Connect to the same GitHub repo
3. Set **Root Directory** to `frontend`
4. Railway will use `frontend/nixpacks.toml` for Node.js build
5. Set frontend environment variables (see below)

### 3. Add PostgreSQL

1. In Railway project, click "New"
2. Select "Database" → "PostgreSQL"
3. Railway automatically sets `DATABASE_URL` for other services

## Environment Variables

### Backend Services (API, Trading Loop, Data Collection)

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | Auto-set from PostgreSQL addon |
| `PAPER_TRADING` | Recommended | Set to `true` for paper trading |
| `ENABLE_LIVE_TRADING` | Recommended | Set to `false` for paper trading |
| `PYTHONPATH` | Yes | Set to `/app/src` |
| `LOG_LEVEL` | No | `INFO` or `DEBUG` |
| `REDIS_URL` | No | Only needed for multi-replica HA |

### Frontend Service

| Variable | Required | Description |
|----------|----------|-------------|
| `VITE_API_URL` | Yes | Backend API URL (e.g., `https://api-service.railway.app/api`) |
| `VITE_WS_URL` | No | WebSocket URL (auto-derived from API URL if not set) |

**Important**: Frontend environment variables are embedded at build time. After changing them, you must **redeploy** the frontend service.

## Verification Scripts

### Verify Deployment

Checks that all Railway services are running correctly:

```bash
# Verify API is healthy
python scripts/railway/verify_deployment.py \
    --api-url https://your-api.railway.app

# Verify API and frontend
python scripts/railway/verify_deployment.py \
    --api-url https://your-api.railway.app \
    --frontend-url https://your-frontend.railway.app
```

### Verify Migrations

Checks that database migrations have been applied:

```bash
# Using DATABASE_URL from Railway
DATABASE_URL="postgres://..." python scripts/railway/verify_migrations.py
```

## Troubleshooting

### Frontend shows "online" but is inaccessible

1. Ensure **Root Directory** is set to `frontend` in Railway
2. Check that `VITE_API_URL` is set correctly
3. Verify the frontend build succeeded (check deploy logs)
4. Railway may take a minute to provision the domain

### API returns 502/503 errors

1. Check API logs in Railway dashboard
2. Verify `DATABASE_URL` is set (should be auto-set by PostgreSQL addon)
3. Ensure `PYTHONPATH=/app/src` is set
4. Run migration verification script

### WebSocket connection fails

1. Ensure `VITE_WS_URL` uses `wss://` protocol (not `ws://`)
2. Railway supports WebSocket connections natively
3. Check that the API service is running

### Paper trading not working

1. Verify `PAPER_TRADING=true` is set
2. Verify `ENABLE_LIVE_TRADING=false` is set
3. Check API logs for "using_paper_trading" message

### Database connection errors

1. Ensure PostgreSQL addon is provisioned
2. Check `DATABASE_URL` is set in the service
3. Run migration scripts: `python deployment/railway/run-migrations.py`

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                         RAILWAY                               │
│                                                               │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────────────┐ │
│  │  Frontend   │   │     API     │   │    Trading Loop     │ │
│  │  (Node.js)  │──▶│  (FastAPI)  │◀──│    (Python)         │ │
│  │             │   │             │   │                     │ │
│  └─────────────┘   └──────┬──────┘   └──────────┬──────────┘ │
│                           │                      │            │
│                           │                      │            │
│                    ┌──────▼──────────────────────▼─────┐      │
│                    │          PostgreSQL               │      │
│                    │         (Railway Addon)           │      │
│                    └───────────────────────────────────┘      │
│                                                               │
└──────────────────────────────────────────────────────────────┘
```

## Service-Specific Notes

### API Service

- Uses `Procfile` entry: `api: uvicorn polytrader.api.app:app --host 0.0.0.0 --port $PORT`
- Exposes `/health`, `/health/live`, `/health/ready` endpoints
- Railway automatically assigns `$PORT`

### Trading Loop

- Uses `Procfile` entry: `trading: python -m polytrader.orchestration.trading_loop`
- Runs in paper trading mode by default
- Falls back to single-instance mode when Redis is not configured

### Data Collection

- Uses `Procfile` entry: `data-collection: python scripts/collect_trades_continuous.py`
- Collects market data continuously
- Should run as a single instance

### Frontend

- Built with Vite + React
- Served by `npx serve -s dist`
- Static assets, no server-side rendering
