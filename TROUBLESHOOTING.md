# Troubleshooting Guide

## Frontend Shows "Internal Server Error"

### Problem
The frontend loads but shows "Internal Server Error" when trying to fetch data.

### Solution
This usually means the **backend API server is not running**. The frontend makes API calls to `http://localhost:8000`, but if the backend isn't running, you'll get this error.

**To fix:**

1. **Start the backend server** in a separate terminal:
   ```bash
   cd /Users/florianschabus/polytrader
   python -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
   ```

2. **Verify backend is running**:
   - Check http://localhost:8000/health
   - Should return: `{"status":"healthy","database":"connected"}`

3. **Check backend logs** for any errors during startup

### Common Backend Startup Issues

#### Database Connection Error
If you see database connection errors:

1. Make sure PostgreSQL is running:
   ```bash
   # macOS
   brew services list | grep postgresql
   
   # Or check if it's running
   pg_isready
   ```

2. Check your database URL in `.env` or environment:
   ```bash
   # Default: postgresql://user:password@localhost:5432/polytrader
   ```

3. Create the database if it doesn't exist:
   ```bash
   createdb polytrader
   ```

#### Missing Dependencies
If you see import errors:

```bash
# Install dependencies
pip install -e .

# Or if using a virtual environment
source .venv/bin/activate
pip install -e .
```

#### Port Already in Use
If port 8000 is already in use:

```bash
# Find what's using the port
lsof -ti:8000

# Kill the process
kill -9 $(lsof -ti:8000)

# Or use a different port
python -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8001 --reload
```

Then update `frontend/vite.config.ts` to proxy to port 8001.

## Frontend Won't Load (Blank Page)

### Check Browser Console
Open browser DevTools (F12) and check:
- Console tab for JavaScript errors
- Network tab for failed requests

### Common Issues

1. **Module not found errors**: Run `npm install` in the frontend directory
2. **CORS errors**: Backend CORS is configured, but check if backend is running
3. **Proxy errors**: Check that `vite.config.ts` has correct proxy settings

## Both Servers Running But Still Errors

### Check API Endpoints Directly

Test the backend directly:
```bash
# Health check
curl http://localhost:8000/health

# List strategies
curl http://localhost:8000/api/strategies

# List accounts
curl http://localhost:8000/api/accounts
```

If these fail, check backend logs for specific errors.

### Check Frontend Network Requests

1. Open browser DevTools (F12)
2. Go to Network tab
3. Refresh the page
4. Look for failed requests (red status codes)
5. Click on failed requests to see error details

## Quick Diagnostic Commands

```bash
# Check if backend is running
lsof -ti:8000 && echo "Backend running" || echo "Backend NOT running"

# Check if frontend is running
lsof -ti:3000 && echo "Frontend running" || echo "Frontend NOT running"

# Test backend health
curl http://localhost:8000/health

# Test backend root
curl http://localhost:8000/

# Check backend logs (if running in foreground)
# Look for error messages in the terminal where you started the backend
```

## Still Having Issues?

1. Check backend terminal for error messages
2. Check browser console (F12) for frontend errors
3. Verify both servers are running on correct ports:
   - Backend: http://localhost:8000
   - Frontend: http://localhost:3000
4. Check database connection and ensure database exists
5. Verify all dependencies are installed
