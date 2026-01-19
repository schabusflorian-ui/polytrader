# Quick Start Guide

## Start Backend Server

**Important**: Use `python3` (not `python`)

```bash
cd /Users/florianschabus/polytrader
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
```

You should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete.
```

## Start Frontend Server

In a **separate terminal**:

```bash
cd /Users/florianschabus/polytrader/frontend
npm run dev
```

You should see:
```
  VITE v5.x.x  ready in xxx ms

  ➜  Local:   http://localhost:3000/
```

## Access the Application

- **Frontend**: http://localhost:3000
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/docs

## Common Issues

### Backend won't start

1. **Use `python3` not `python`**:
   ```bash
   python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
   ```

2. **Check for import errors**:
   ```bash
   python3 -c "from polytrader.api.main import app; print('OK')"
   ```

3. **Install dependencies**:
   ```bash
   pip3 install -e .
   # or if using virtual environment
   source .venv/bin/activate
   pip install -e .
   ```

4. **Database connection**:
   - Make sure PostgreSQL is running
   - Check `.env` file for `DATABASE_URL`
   - Default: `postgresql://user:password@localhost:5432/polytrader`

### Port 8000 already in use

```bash
# Find and kill the process
lsof -ti:8000 | xargs kill -9

# Or use a different port
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8001 --reload
```

Then update `frontend/vite.config.ts` proxy target to `http://localhost:8001`

### Frontend shows "Internal Server Error"

This means the backend isn't running. Start it using the command above.

## Using the Startup Scripts

```bash
# Start backend only
./start_api.sh

# Start both (if you have the script)
./start_dev.sh
```

Note: Make sure scripts are executable:
```bash
chmod +x start_api.sh start_dev.sh
```
