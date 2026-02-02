# Railway Deployment Guide

This guide walks you through deploying Polytrader to Railway for 24/7 operation.

## Prerequisites

- GitHub account with this repo pushed
- Railway account (https://railway.app)
- Polymarket API credentials

## Quick Start (15 minutes)

### Step 1: Create Railway Project (DONE)

You've already connected your GitHub repo. 

### Step 2: Add PostgreSQL Database

1. In your Railway project, click **"+ New"**
2. Select **"Database"** → **"Add PostgreSQL"**
3. Wait for provisioning (~30 seconds)
4. Railway will auto-inject `DATABASE_URL`

### Step 3: Configure the First Service (API)

The first service (from your repo) will be the API:

1. Click on the service (named after your repo)
2. Go to **"Settings"** tab
3. Find **"Service Name"** and rename to: `api`
4. Find **"Start Command"** and set:
   ```
   python deployment/railway/run-migrations.py && uvicorn polytrader.api.main:app --host 0.0.0.0 --port $PORT --workers 1
   ```
5. Go to **"Variables"** tab, click **"+ Add Variable"**:
   - `PYTHONPATH` = `/app/src`
   - `PAPER_TRADING` = `true`
   - `ENABLE_LIVE_TRADING` = `false`
6. Click **"Add Reference"** → select PostgreSQL → select `DATABASE_URL`
7. Go to **"Settings"** → **"Networking"** → click **"Generate Domain"**

### Step 4: Create Trading Loop Service

1. Click **"+ New"** → **"GitHub Repo"** → Select same `polytrader` repo
2. Go to **"Settings"** → rename to: `trading-loop`
3. Set **"Start Command"**:
   ```
   bash scripts/railway/start-trading.sh
   ```
4. Go to **"Variables"** → **"Add Reference"** → select PostgreSQL `DATABASE_URL`
5. Add variables:
   - `PYTHONPATH` = `/app/src`
   - `PAPER_TRADING` = `true`
   - `ENABLE_LIVE_TRADING` = `false`
   - `POLYMARKET_API_KEY` = `your-api-key`
   - `POLYMARKET_API_SECRET` = `your-api-secret`
   - `POLYMARKET_API_PASSPHRASE` = `your-passphrase`
   - `POLYMARKET_FUNDER_ADDRESS` = `your-wallet-address`

### Step 5: Create Data Collection Service

1. Click **"+ New"** → **"GitHub Repo"** → Select same `polytrader` repo
2. Go to **"Settings"** → rename to: `data-collection`
3. Set **"Start Command"**:
   ```
   bash scripts/railway/start-collection.sh
   ```
4. Go to **"Variables"** → **"Add Reference"** → select PostgreSQL `DATABASE_URL`
5. Add variables:
   - `PYTHONPATH` = `/app/src`

### Step 6: Deploy

All services will auto-deploy when you push to GitHub. For initial deployment:

1. Go to each service
2. Click **"Deploy"** → **"Deploy Now"**
3. Watch the build logs for success

## Environment Variables Summary

| Variable | API | Trading | Collection | Value |
|----------|-----|---------|------------|-------|
| PYTHONPATH | Yes | Yes | Yes | `/app/src` |
| DATABASE_URL | Ref | Ref | Ref | Reference to PostgreSQL |
| PAPER_TRADING | Yes | Yes | No | `true` |
| ENABLE_LIVE_TRADING | Yes | Yes | No | `false` |
| POLYMARKET_API_KEY | No | Yes | No | Your key |
| POLYMARKET_API_SECRET | No | Yes | No | Your secret |
| POLYMARKET_API_PASSPHRASE | No | Yes | No | Your passphrase |
| POLYMARKET_FUNDER_ADDRESS | No | Yes | No | Your wallet |

## Architecture

```
Railway Project
├── api (Web Service)
│   ├── Exposed at: https://your-app.railway.app
│   ├── Health check: /health/
│   └── Metrics: /api/metrics
│
├── trading-loop (Worker)
│   ├── Runs: Signal generation, trade execution
│   └── Logs: Visible in Railway dashboard
│
├── data-collection (Worker)
│   ├── Runs: OHLCV, orderbook, market discovery
│   └── Logs: Visible in Railway dashboard
│
└── PostgreSQL (Database)
    └── Connection: Auto-injected DATABASE_URL
```

## Common Operations

### View Logs

1. Click on any service
2. Go to "Deployments" tab
3. Click on active deployment
4. View real-time logs

Or use CLI:
```bash
npm install -g @railway/cli
railway login
railway logs -s api
```

### Restart a Service

1. Click on the service
2. Go to "Deployments" tab
3. Click "..." menu → "Restart"

Or CLI:
```bash
railway service restart -s trading-loop
```

### Connect to Database

```bash
# Via Railway CLI
railway connect postgres

# Or get connection string from Variables tab
psql $DATABASE_URL
```

### Update Code

Just push to GitHub:
```bash
git add .
git commit -m "Update strategy thresholds"
git push origin main
```

Railway auto-deploys in ~2-3 minutes.

### Stop All Services

1. Click on each service
2. Settings → "Remove Service"

Or pause project:
1. Project Settings → "Pause Project"

## Monitoring

### Health Check

API service exposes:
- `GET /health/` - Overall health
- `GET /health/ready` - Readiness check
- `GET /health/live` - Liveness check

### Logs

All services log to stdout. View in Railway dashboard or CLI.

### Alerts (Optional)

Set up Railway webhooks to notify you:
1. Project Settings → Integrations
2. Add Slack or Discord webhook
3. Configure deployment notifications

## Cost Management

### Current Pricing (as of 2024)

- **Execution**: $0.000231 / GB-RAM / minute
- **PostgreSQL**: Starting at $5/month
- **Estimated Total**: ~$20-25/month for 3 services

### Reduce Costs

1. **Reduce memory**: Each service uses ~512MB by default
2. **Pause when not trading**: Use Railway CLI to stop/start
3. **Consolidate services**: Run trading + collection in one process (not recommended)

## Troubleshooting

### Service won't start

1. Check build logs for errors
2. Verify environment variables are set
3. Check start command is correct

### Database connection errors

1. Verify `DATABASE_URL` is referenced correctly
2. Check PostgreSQL service is running
3. Try connecting via CLI to verify

### Trading loop not generating signals

1. Check data-collection service is running
2. Verify OHLCV data in database
3. Check trading-loop logs for errors

### High costs

1. Check for runaway processes
2. Reduce memory allocation
3. Consider VPS alternative for long-term

## Migration from Local

1. Export local database:
   ```bash
   pg_dump -Fc polytrader > backup.dump
   ```

2. Import to Railway:
   ```bash
   railway connect postgres
   pg_restore -d railway backup.dump
   ```

## Security Notes

- Never commit `.env` files to GitHub
- Use Railway's secret management for sensitive values
- Enable 2FA on your Railway account
- Restrict GitHub repo access

## Support

- Railway Docs: https://docs.railway.app
- Railway Discord: https://discord.gg/railway
- Polytrader Issues: Check logs first, then GitHub issues
