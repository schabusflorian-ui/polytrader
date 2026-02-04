# Polytrader Railway Deployment Guide

Complete step-by-step guide to deploy Polytrader on Railway.

## Quick Start (5 minutes)

### Step 1: Create Project in Railway Dashboard

1. Go to [railway.app/dashboard](https://railway.app/dashboard)
2. Click **"New Project"**
3. Select **"Deploy from GitHub repo"**
4. Connect your GitHub account and select `polytrader` repository
5. Railway will auto-detect the Dockerfile

### Step 2: Add PostgreSQL Database

1. In your project, click **"+ New"**
2. Select **"Database"** → **"Add PostgreSQL"**
3. Railway automatically sets `DATABASE_URL` for all services

### Step 3: Configure API Service

The first service Railway creates will be "polytrader". Rename and configure it:

1. Click on the service → **Settings** tab
2. **Service Name**: `polytrader-api`
3. **Start Command** (under Deploy section):
   ```
   python deployment/railway/bootstrap-database.py && uvicorn polytrader.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
   ```
4. Go to **Variables** tab and add:
   ```
   PYTHONPATH=/app/src
   PAPER_TRADING=true
   ENABLE_LIVE_TRADING=false
   LOG_LEVEL=INFO
   ```
5. Click **Deploy** (or it auto-deploys)

### Step 4: Create Trading Service

1. Click **"+ New"** → **"GitHub Repo"** → Select same repo
2. **Settings** tab:
   - **Service Name**: `polytrader-trading`
   - **Start Command**:
     ```
     python deployment/railway/bootstrap-database.py && python -m polytrader.orchestration.trading_loop
     ```
3. **Variables** tab - add same variables as API:
   ```
   PYTHONPATH=/app/src
   PAPER_TRADING=true
   ENABLE_LIVE_TRADING=false
   ```
4. **Variables** tab - Reference PostgreSQL:
   - Click **"Add Reference"** → Select PostgreSQL → `DATABASE_URL`

### Step 5: Create Collection Service

1. Click **"+ New"** → **"GitHub Repo"** → Select same repo
2. **Settings**:
   - **Service Name**: `polytrader-collection`
   - **Start Command**:
     ```
     python deployment/railway/bootstrap-database.py && python scripts/core/start/start_unified_collection.py --ohlcv-limit 200 --orderbook-limit 100 --ohlcv-interval 5 --orderbook-interval 300
     ```
3. **Variables** - same as above + DATABASE_URL reference

### Step 6: Generate Domain for API

1. Click on `polytrader-api` service
2. Go to **Settings** → **Networking**
3. Click **"Generate Domain"**
4. Note the URL (e.g., `polytrader-api-production.up.railway.app`)

---

## Deploy Frontend (Optional but Recommended)

### Step 7: Create Frontend Service

1. Click **"+ New"** → **"GitHub Repo"** → Select same repo
2. **Settings**:
   - **Service Name**: `polytrader-frontend`
   - **Root Directory**: `frontend`  ← IMPORTANT!
   - **Builder**: Nixpacks (auto-detected from `frontend/nixpacks.toml`)
3. **Variables**:
   ```
   VITE_API_URL=https://[your-api-domain].railway.app/api
   VITE_WS_URL=wss://[your-api-domain].railway.app/ws
   ```
4. **Settings** → **Networking** → **Generate Domain**

---

## Deploy Analytics Services (Optional)

### Step 8: Factor Calculation Service

1. Click **"+ New"** → **"GitHub Repo"**
2. **Service Name**: `polytrader-factors`
3. **Start Command**:
   ```
   python deployment/railway/bootstrap-database.py && python scripts/core/start/start_factor_calculation_service.py
   ```
4. Add same variables + DATABASE_URL reference

### Step 9: Intelligence Service

1. Click **"+ New"** → **"GitHub Repo"**
2. **Service Name**: `polytrader-intelligence`
3. **Start Command**:
   ```
   python deployment/railway/bootstrap-database.py && python scripts/core/start/start_intelligence_service.py
   ```
4. Add same variables + DATABASE_URL reference

### Step 10: Whale Tracking Service

1. Click **"+ New"** → **"GitHub Repo"**
2. **Service Name**: `polytrader-whales`
3. **Start Command**:
   ```
   python deployment/railway/bootstrap-database.py && python scripts/core/start/start_whale_tracking.py --whale-interval 21600 --flow-interval 300
   ```
4. Add same variables + DATABASE_URL reference

---

## Environment Variables Reference

### Required for All Backend Services

| Variable | Value | Description |
|----------|-------|-------------|
| `DATABASE_URL` | (reference PostgreSQL) | Auto-set via reference |
| `PYTHONPATH` | `/app/src` | Python import path |
| `PAPER_TRADING` | `true` | Enable paper trading |
| `ENABLE_LIVE_TRADING` | `false` | Disable live trading |

### Optional

| Variable | Value | Description |
|----------|-------|-------------|
| `LOG_LEVEL` | `INFO` | Logging level |
| `REDIS_URL` | (if using Redis) | For multi-replica HA |

### Frontend Only

| Variable | Value | Description |
|----------|-------|-------------|
| `VITE_API_URL` | `https://your-api.railway.app/api` | API endpoint |
| `VITE_WS_URL` | `wss://your-api.railway.app/ws` | WebSocket endpoint |

---

## Verify Deployment

### Check Service Health

1. API Health Check:
   ```
   curl https://your-api-domain.railway.app/health
   ```

2. Expected response:
   ```json
   {"status": "healthy", "database": {"status": "healthy"}}
   ```

### Check Logs

1. Click on any service
2. Go to **"Deployments"** tab
3. Click on latest deployment
4. View **"Build Logs"** and **"Deploy Logs"**

### Verify Paper Trading

Look for these log messages in the trading service:
```
"using_paper_trading", order_id=...
"paper_order_execution_completed"
```

---

## Deployment Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         RAILWAY PROJECT                          │
│                                                                  │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐   │
│  │  Frontend    │  │     API      │  │   PostgreSQL         │   │
│  │  (Node.js)   │──│  (FastAPI)   │──│   (addon)            │   │
│  └──────────────┘  └──────┬───────┘  └──────────────────────┘   │
│                           │                     ▲                │
│                           ▼                     │                │
│  ┌──────────────┐  ┌──────────────┐  ┌─────────┴────────────┐   │
│  │   Trading    │  │  Collection  │  │     Analytics        │   │
│  │   (Python)   │  │  (Python)    │  │  factors/intel/whale │   │
│  └──────────────┘  └──────────────┘  └──────────────────────┘   │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Troubleshooting

### "Module not found" errors

Ensure `PYTHONPATH=/app/src` is set in Variables.

### Database connection errors

1. Check PostgreSQL addon is running
2. Ensure `DATABASE_URL` is referenced (not hard-coded)
3. Check service has access to PostgreSQL

### Frontend shows 502 error

1. Verify API service is running
2. Check `VITE_API_URL` uses `https://` (not `http://`)
3. Redeploy frontend after changing variables

### Build fails

1. Check Build Logs for errors
2. Ensure Dockerfile is being used (not Nixpacks for backend)
3. For frontend, ensure Root Directory is set to `frontend`

---

## Cost Optimization

Railway charges by usage. To minimize costs:

1. **Minimum services**: Start with just `api`, `trading`, `collection`
2. **Disable unused services**: Click service → Settings → Delete
3. **Use free tier**: Railway offers $5/month free credits
4. **Sleep services**: Stop services when not needed

---

## Next Steps After Deployment

1. **Verify health**: `curl https://your-api.railway.app/health`
2. **Check paper trading**: Look for paper trading logs
3. **Access frontend**: Open your frontend URL
4. **Monitor**: Use Railway dashboard for logs and metrics
