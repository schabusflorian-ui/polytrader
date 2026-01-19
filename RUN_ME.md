# 🚀 Quick Start - Run These Commands

I can't install packages due to sandbox restrictions, but here's exactly what to run:

## Step 1: Install Dependencies (One Time)

Open a terminal and run:

```bash
cd /Users/florianschabus/polytrader
pip3 install -e .
```

This installs all required packages. If you get permission errors, you might need:
```bash
pip3 install --user -e .
```

## Step 2: Start Backend Server

**Option A: Use the script (easiest)**
```bash
cd /Users/florianschabus/polytrader
./start_backend.sh
```

**Option B: Manual start**
```bash
cd /Users/florianschabus/polytrader
python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload
```

You should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete.
```

## Step 3: Verify Backend is Running

Open in browser:
- http://localhost:8000/health
- http://localhost:8000/docs

Or test with curl:
```bash
curl http://localhost:8000/health
```

## Step 4: Frontend Should Now Work

Once backend is running, refresh your frontend at:
- http://localhost:3000

The "Internal Server Error" should be gone!

---

## If You Get Errors

### "No module named 'fastapi'"
**Fix**: Run `pip3 install -e .` (Step 1)

### "No module named 'uvicorn'"
**Fix**: Run `pip3 install uvicorn[standard]`

### "Port 8000 already in use"
**Fix**: 
```bash
lsof -ti:8000 | xargs kill -9
```

### Database connection errors
- Make sure PostgreSQL is running
- Check your `.env` file for database URL

---

## Summary

1. **Install**: `pip3 install -e .`
2. **Start backend**: `./start_backend.sh` or `python3 -m uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 --reload`
3. **Verify**: http://localhost:8000/health
4. **Use frontend**: http://localhost:3000

That's it! 🎉
