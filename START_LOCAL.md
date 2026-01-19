# Starting Polytrader for Local Development

## Quick Start

### Option 1: Use the startup script (recommended)

```bash
./start_dev.sh
```

This will start both the backend and frontend servers.

### Option 2: Start servers manually

#### Terminal 1: Backend API

```bash
# Activate virtual environment (if you have one)
source .venv/bin/activate  # or: venv/bin/activate

# Start the API server
python -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Backend will be available at:
- **API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

#### Terminal 2: Frontend

```bash
cd frontend
npm install  # Only needed first time
npm run dev
```

Frontend will be available at:
- **Frontend**: http://localhost:5173 (or check terminal output for actual port)

## Access Points

Once both servers are running:

1. **Frontend Application**: http://localhost:5173
   - Main dashboard and all features
   - Account Management
   - Strategy State Management
   - Alerts
   - Performance Monitoring

2. **Backend API**: http://localhost:8000
   - REST API endpoints
   - API documentation at `/docs`
   - Health check at `/health`

3. **API Endpoints**:
   - `/api/accounts` - Account management
   - `/api/strategy-state` - Strategy state management
   - `/api/alerts` - Alert management
   - `/api/strategies` - Strategy information
   - `/api/data` - Data inspection
   - `/api/performance` - Performance metrics
   - `/api/testing` - Testing endpoints

## Troubleshooting

### Backend won't start

1. Check if port 8000 is already in use:
   ```bash
   lsof -ti:8000
   ```

2. Check database connection:
   - Ensure PostgreSQL is running
   - Check `.env` file for `DATABASE_URL`
   - Default: `postgresql://user:password@localhost:5432/polytrader`

3. Check Python dependencies:
   ```bash
   pip install -e .
   ```

### Frontend won't start

1. Install dependencies:
   ```bash
   cd frontend
   npm install
   ```

2. Check if port 5173 is in use:
   ```bash
   lsof -ti:5173
   ```

3. Check Node.js version (should be 16+):
   ```bash
   node --version
   ```

### Database connection errors

If you see database connection errors:

1. Make sure PostgreSQL is running
2. Create the database if it doesn't exist:
   ```bash
   createdb polytrader
   ```

3. Run migrations if needed (check `migrations/` directory)

## Stopping Servers

- If using the startup script: Press `Ctrl+C`
- If running manually: Press `Ctrl+C` in each terminal

## Next Steps

1. Open http://localhost:5173 in your browser
2. Navigate to different pages:
   - Dashboard - Overview of system
   - Accounts - Account management
   - Strategy State - Strategy state management
   - Alerts - System alerts
   - Strategies - Strategy validation
   - Data - Data inspection
   - Performance - Performance monitoring
   - Testing - Strategy testing
