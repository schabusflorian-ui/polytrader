# How to Start the Backend Server

## Step 1: Install Dependencies

First, make sure the package is installed:

```bash
cd /Users/florianschabus/polytrader

# Option 1: Install in development mode (recommended)
pip3 install -e .

# Option 2: If you have a virtual environment
source .venv/bin/activate  # or: source venv/bin/activate
pip install -e .
```

## Step 2: Start the Server

**Important**: Use `python3` (not `python`)

```bash
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
```

## Step 3: Verify It's Running

Open in browser or use curl:
- http://localhost:8000/health
- http://localhost:8000/docs

You should see JSON responses.

## If You Get Errors

### "No module named 'polytrader'"
**Solution**: Run `pip3 install -e .` first (see Step 1)

### "No module named 'uvicorn'"
**Solution**: Install uvicorn:
```bash
pip3 install uvicorn[standard]
```

### Database connection errors
**Solution**: 
1. Make sure PostgreSQL is running
2. Check your database URL
3. Create the database if needed: `createdb polytrader`

### Port 8000 already in use
**Solution**: 
```bash
# Kill the process using port 8000
lsof -ti:8000 | xargs kill -9

# Or use a different port
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8001 --reload
```

## Quick Test

After starting, test with:
```bash
curl http://localhost:8000/health
```

Should return: `{"status":"healthy","database":"connected"}`
