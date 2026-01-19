# Starting the Polytrader API

## Quick Start

### Option 1: Using the start script
```bash
./start_api.sh
```

### Option 2: Using Python directly
```bash
python -m polytrader.api.main
```

### Option 3: Using uvicorn directly
```bash
uvicorn polytrader.api.main:app --reload --host 127.0.0.1 --port 8000
```

## Verify API is Running

1. **Health check:**
   ```bash
   curl http://localhost:8000/health
   ```

2. **API docs:**
   Open http://localhost:8000/docs in your browser

3. **Root endpoint:**
   ```bash
   curl http://localhost:8000/
   ```

## Troubleshooting

### "Module not found" errors
Install dependencies:
```bash
pip install -e ".[dev]"
```

### "Database connection" errors
1. Check your `.env` file has `DATABASE_URL` set
2. Ensure PostgreSQL is running
3. Verify database exists

### Port already in use
Change the port in `.env`:
```
API_PORT=8001
```

Or use a different port with uvicorn:
```bash
uvicorn polytrader.api.main:app --port 8001
```

## API Endpoints

- `/` - Root endpoint
- `/health` - Health check
- `/docs` - Interactive API documentation
- `/api/strategies` - Strategy management
- `/api/data` - Data inspection
- `/api/performance` - Performance monitoring
- `/api/testing` - Strategy testing
- `/api/notifications` - Notifications (stub)
- `/api/alerts` - Alerts (stub)
