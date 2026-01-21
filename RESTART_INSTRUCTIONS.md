# 🚀 RESTART INSTRUCTIONS - UNIFIED SIGNALS ENABLED

**Status**: Configuration updated ✅  
**Action Required**: Restart trading loop to activate

---

## Quick Start (Pick One)

### Option 1: If Running in Terminal

```bash
# Stop current process
pkill -f trading_loop

# Start with new config
cd /Users/florianschabus/polytrader
python3 src/polytrader/orchestration/trading_loop.py &

# Or use the main entry point
python3 -m polytrader.orchestration.trading_loop &
```

### Option 2: If Using systemd

```bash
systemctl restart polytrader-trading-loop
systemctl status polytrader-trading-loop
```

### Option 3: If Using Docker

```bash
docker-compose restart trading-loop
docker-compose logs -f trading-loop
```

---

## ✅ Verify It's Working (Run After Restart)

### Step 1: Check Logs for Startup Message

```bash
tail -f logs/polytrader.log | grep "unified_signals_enabled"

# Expected output:
# unified_signals_enabled min_sources=2 staleness_threshold_seconds=300
```

### Step 2: Wait 2-5 Minutes, Then Check Database

```bash
psql -d polytrader -c "SELECT COUNT(*) FROM unified_signals;"

# Should show > 0 if signals are being generated
```

### Step 3: Watch Real-Time Signal Generation

```bash
tail -f logs/polytrader.log | grep "unified_signal_generated"

# Expected output every few seconds/minutes:
# unified_signal_generated market_id=... quality=high latency_ms=250
```

---

## 📊 Quick Health Check (5 minutes)

```bash
# Run this after 5 minutes of operation
cd /Users/florianschabus/polytrader

echo "=== UNIFIED SIGNALS HEALTH CHECK ==="
echo ""

echo "1. Configuration:"
python3 -c "import sys; sys.path.insert(0, 'src'); from polytrader.core.config import get_settings; s=get_settings(); print(f'  Enabled: {s.use_unified_signals}  Training Mode: {s.unified_signals_training_mode}')"

echo ""
echo "2. Signals Generated (last hour):"
psql -d polytrader -t -c "SELECT COUNT(*) || ' signals' FROM unified_signals WHERE created_at > NOW() - INTERVAL '1 hour';"

echo ""
echo "3. Signal Quality Distribution:"
psql -d polytrader -c "SELECT signal_quality, COUNT(*) FROM unified_signals WHERE created_at > NOW() - INTERVAL '1 hour' GROUP BY signal_quality;"

echo ""
echo "4. Recent Signals:"
psql -d polytrader -c "SELECT signal_id, direction, ROUND(strength::numeric, 2), ROUND(confidence::numeric, 2), signal_quality, TO_CHAR(created_at, 'HH24:MI:SS') as time FROM unified_signals ORDER BY created_at DESC LIMIT 5;"

echo ""
echo "=== END HEALTH CHECK ==="
```

---

## 🎯 What to Look For

### ✅ Good Signs (Everything Working)

1. **Logs show**:
   - `unified_signals_enabled` on startup
   - `unified_signal_generated` regularly (every few minutes)
   - `latency_ms` < 750ms

2. **Database shows**:
   - `unified_signals` table populating
   - Mix of quality levels (high, medium, low)
   - Signals for multiple markets

3. **No errors about**:
   - Event loop
   - Database connections
   - Missing modules

### ⚠️ Warning Signs (Check These)

1. **Logs show**:
   - `unified_signal_generation_failed`
   - `RuntimeError` about event loop
   - Latency > 1000ms consistently

2. **Database shows**:
   - No new signals after 10 minutes
   - All signals are 'low' quality
   - Very few signals (<5 per hour)

3. **System issues**:
   - Trading loop keeps crashing
   - CPU usage very high (>80%)
   - Memory growing rapidly

---

## 🚨 If Something Goes Wrong

### Quick Disable

```bash
# Edit config back to False
cd /Users/florianschabus/polytrader
sed -i '' 's/default=True,  # ENABLED:/default=False,  # DISABLED:/' src/polytrader/core/config.py

# Restart
systemctl restart polytrader-trading-loop
```

### Or Use Backup Command

```bash
export USE_UNIFIED_SIGNALS=false
systemctl restart polytrader-trading-loop
```

---

## 📞 Support Commands

### Is Trading Loop Running?

```bash
ps aux | grep trading_loop
# Or
systemctl status polytrader-trading-loop
```

### Check Last 50 Log Lines

```bash
tail -50 logs/polytrader.log
```

### Check for Errors

```bash
tail -100 logs/polytrader.log | grep -i error
```

### Database Connection OK?

```bash
psql -d polytrader -c "SELECT NOW();"
```

---

**Next**: Restart the trading loop and monitor for 10 minutes! 🚀
