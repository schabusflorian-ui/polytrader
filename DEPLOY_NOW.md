# 🚀 Deploy Polytrader Now

**Quick deployment guide for immediate use**

---

## ✅ Status Check

- ✅ Database: Connected
- ✅ Logs directory: Created
- ✅ Configuration: Loaded
- ⚠️ Account: Will initialize on startup
- ⚠️ API Keys: Not configured (paper mode will work)

---

## 🚀 **Deploy Command**

### **Simple Start (Recommended)**

```bash
cd /Users/florianschabus/polytrader
python3 scripts/run_trader.py
```

This will:
- Start the trading orchestrator
- Initialize all services
- Begin market discovery
- Start signal generation
- Enable risk monitoring

---

## 📊 **Monitor (Open New Terminal)**

### **Option 1: Watch Logs**
```bash
cd /Users/florianschabus/polytrader
tail -f logs/polytrader.log
```

### **Option 2: Real-time Dashboard**
```bash
cd /Users/florianschabus/polytrader
python3 scripts/monitor_paper_trading.py
```

### **Option 3: Filtered Monitoring**
```bash
# Watch for trades
tail -f logs/polytrader.log | grep "order_placed\|position_opened"

# Watch for errors
tail -f logs/polytrader.log | grep "ERROR\|CRITICAL"

# Watch risk controls
tail -f logs/polytrader.log | grep "risk_control"
```

---

## ✅ **What to Expect**

### **First 2 Minutes**
```
✅ System starting...
✅ Database connected
✅ Strategies registered (3-5 strategies)
✅ Risk monitoring started
✅ Account service initialized
✅ Market discovery scheduled (every 5 min)
✅ Signal generation scheduled (every 1 min)
```

### **First 5 Minutes**
```
✅ First market discovery runs
✅ Markets fetched from Polymarket
✅ Signals generated
✅ Account equity calculated
✅ Risk controls checked
```

### **First Trade (if conditions met)**
```
✅ Signal generated with positive edge
✅ Paper order created
✅ Position opened
✅ Risk controls attached (stop-loss + take-profit)
✅ Account balance updated
✅ Transaction recorded
```

---

## 🎯 **Key Log Messages to Watch For**

### **Successful Startup**
- `trading_orchestrator_started`
- `strategies_auto_registered`
- `risk_monitoring_service_started`
- `market_discovery_scheduled`
- `signal_generation_scheduled`

### **Normal Operation**
- `market_discovery_completed`
- `signals_generated`
- `account_equity_calculated`
- `risk_monitoring_check_completed`

### **Trade Execution**
- `paper_order_executed`
- `position_opened`
- `risk_control_created`
- `account_cash_updated`

### **Errors to Investigate**
- `ERROR` - Any error message
- `CRITICAL` - Critical system failure
- `connection_failed` - API or database connection issues
- `import_error` - Module loading problems

---

## 🛑 **Stop the System**

### **Graceful Stop**
Press `Ctrl+C` in the terminal where it's running

### **Force Stop**
```bash
pkill -f "run_trader.py"
```

### **Verify Stopped**
```bash
ps aux | grep polytrader
# Should show no results
```

---

## 📈 **After 1 Hour**

Check these metrics:

### **System Health**
```bash
# Check log size (should grow steadily)
ls -lh logs/polytrader.log

# Count log entries
wc -l logs/polytrader.log

# Check for errors
grep "ERROR" logs/polytrader.log | wc -l
# Should be 0 or very low
```

### **Activity Check**
```bash
# Market discoveries (should be ~12 in 1 hour at 5min intervals)
grep "market_discovery_completed" logs/polytrader.log | wc -l

# Signal generations (should be ~60 in 1 hour at 1min intervals)
grep "signals_generated" logs/polytrader.log | wc -l

# Risk checks (should be ~120 in 1 hour at 30s intervals)
grep "risk_monitoring_check_completed" logs/polytrader.log | wc -l
```

---

## 🔧 **Quick Fixes**

### **Issue: Port Already in Use**
```bash
# Find what's using the port
lsof -i :8000

# Kill it
kill -9 <PID>
```

### **Issue: Database Connection Failed**
```bash
# Check PostgreSQL
psql -U polytrader -d polytrader -c "SELECT 1"

# Restart if needed (macOS)
brew services restart postgresql
```

### **Issue: Module Not Found**
```bash
# Reinstall
cd /Users/florianschabus/polytrader
pip3 install -e .
```

---

## ✅ **Success Criteria (First Day)**

After 24 hours, you should have:

- [ ] System ran without crashing
- [ ] ~288 market discoveries (every 5 min)
- [ ] ~1,440 signal generations (every 1 min)
- [ ] ~2,880 risk monitoring checks (every 30 sec)
- [ ] < 10 error log entries
- [ ] Account balance tracked correctly
- [ ] Logs show consistent activity

---

## 🎯 **Your Deployment Command**

**Copy and paste this:**

```bash
cd /Users/florianschabus/polytrader && python3 scripts/run_trader.py
```

**In another terminal for monitoring:**

```bash
cd /Users/florianschabus/polytrader && tail -f logs/polytrader.log
```

---

## 📞 **If Something Goes Wrong**

1. **Check logs**: `tail -100 logs/polytrader.log`
2. **Check for errors**: `grep "ERROR" logs/polytrader.log`
3. **Stop system**: `Ctrl+C` or `pkill -f run_trader.py`
4. **Report issue**: Save the last 100 lines of logs

---

**Status**: 🟢 **READY TO DEPLOY**

**Command**: `python3 scripts/run_trader.py`

**Good luck! 🚀**
