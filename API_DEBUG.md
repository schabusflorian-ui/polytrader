# API Debugging Guide

If you're seeing "Internal Server Error", follow these steps:

## 1. Check Server Logs

The API now includes detailed error logging. Check the console output when you make a request. You should see:
- The error message
- The full traceback (in development mode)
- The endpoint that failed

## 2. Test Health Endpoint

First, test if the API is running:
```bash
curl http://localhost:8000/health
```

This should return:
```json
{"status": "healthy", "database": "connected"}
```

If database is "disconnected", check your `DATABASE_URL` in `.env` file.

## 3. Test Root Endpoint

```bash
curl http://localhost:8000/
```

Should return:
```json
{"message": "Polytrader API", "version": "0.1.0"}
```

## 4. Common Issues

### Database Connection Error
**Symptom**: Health endpoint shows `"database": "disconnected"`

**Solution**: 
1. Check `.env` file has correct `DATABASE_URL`
2. Ensure PostgreSQL is running
3. Verify database exists and migrations are applied

### Import Errors
**Symptom**: Server won't start at all

**Solution**:
```bash
pip install -e ".[dev]"
```

### Strategy Registry Empty
**Symptom**: `/api/strategies` returns empty list

**Solution**: This is expected if no strategies are registered. The registry starts empty.

### Type Conversion Errors
**Symptom**: Errors with Decimal or datetime fields

**Solution**: The API now handles these conversions automatically.

## 5. Enable Debug Mode

In development, the API returns full tracebacks in error responses. Make sure your `.env` has:
```
ENVIRONMENT=development
```

## 6. Check Specific Endpoints

Test each endpoint individually:

```bash
# Strategies
curl http://localhost:8000/api/strategies

# Markets
curl http://localhost:8000/api/data/markets?limit=10

# Performance
curl http://localhost:8000/api/performance/strategies

# Health
curl http://localhost:8000/api/performance/health
```

## 7. View Full Error Details

When an error occurs, the response will include:
- `detail`: Error message
- `type`: Exception type
- `traceback`: Full stack trace (in development mode)

Check the browser console or network tab to see the full error response.

## 8. Run API with Verbose Logging

Start the API with:
```bash
python -m polytrader.api.main
```

Or with uvicorn directly:
```bash
uvicorn polytrader.api.main:app --reload --log-level debug
```

This will show detailed request/response logging.
