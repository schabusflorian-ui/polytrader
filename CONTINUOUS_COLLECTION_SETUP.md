# Polytrader Continuous Data Collection - Cron Setup Guide

## Quick Setup

To enable continuous data collection every 5 minutes:

```bash
# Open crontab editor
crontab -e

# Add this line (copy/paste):
*/5 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# Save and exit (press Esc, then :wq in vim)
```

## What It Does

- Runs every 5 minutes
- Collects 10,000 recent trades
- Builds 5-minute OHLCV bars
- Syncs new markets/outcomes automatically
- Logs to timestamped files
- Auto-cleans old logs (7 day retention)

## Verify It's Running

```bash
# Check cron jobs
crontab -l

# Watch logs
tail -f /Users/florianschabus/polytrader/logs/trades_collection_*.log

# Check database growth
psql postgresql://polytrader:password@localhost:5432/polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"
```

## Manual Run (Test Before Cron)

```bash
# Test the script manually first
/Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# Check output
ls -lh /Users/florianschabus/polytrader/logs/
```

## Alternative: Run Every 10 Minutes (Less Frequent)

```bash
# Edit crontab
crontab -e

# Add this instead:
*/10 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh
```

## Alternative: Run Hourly (Minimal Load)

```bash
# Edit crontab
crontab -e

# Add this instead:
0 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh
```

## Disable Continuous Collection

```bash
# Open crontab
crontab -e

# Comment out or delete the line:
# */5 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# Or remove all jobs:
crontab -r
```

## Monitoring

### Check Collection Status

```bash
# View recent logs
ls -lht /Users/florianschabus/polytrader/logs/ | head -10

# Check last collection
tail -50 /Users/florianschabus/polytrader/logs/trades_collection_*.log | grep -E "COMPLETE|bars|markets"

# Database growth
psql postgresql://polytrader:password@localhost:5432/polytrader -c "SELECT * FROM data_freshness;"
```

### Expected Results

**After each run (every 5 minutes)**:
- ~10,000 trades processed
- ~50-100 new OHLCV bars
- ~1-2 minutes processing time
- Database grows by ~100 KB

**After 1 hour (12 runs)**:
- ~120,000 trades total
- ~600-1200 new bars
- Continuous historical data building

**After 1 day (288 runs)**:
- ~2.8 million trades
- ~14,000+ new bars
- Comprehensive market coverage

## Troubleshooting

### Collection Not Running

```bash
# Check if cron is running
ps aux | grep cron

# Check cron logs (macOS)
log show --predicate 'process == "cron"' --last 1h

# Test script manually
/Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh
```

### Permission Issues

```bash
# Make script executable
chmod +x /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# Check Python path
which python3

# Check PYTHONPATH
echo $PYTHONPATH
```

### Database Connection Issues

```bash
# Test database connection
psql postgresql://polytrader:password@localhost:5432/polytrader -c "SELECT 1;"

# Check PostgreSQL status
pg_isready -h localhost -p 5432
```

## Advanced Configuration

### Adjust Collection Size

Edit `/Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh`:

```bash
# Collect more trades (longer history per run)
python3 scripts/collect_trades_to_db.py --trades 50000 --interval 5m

# Or fewer trades (faster runs)
python3 scripts/collect_trades_to_db.py --trades 5000 --interval 5m
```

### Different Intervals

```bash
# 1-minute bars
python3 scripts/collect_trades_to_db.py --trades 10000 --interval 1m

# 15-minute bars
python3 scripts/collect_trades_to_db.py --trades 10000 --interval 15m
```

## Recommended Setup for Production

```bash
# 1. Test manual run first
/Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# 2. Verify it works
ls logs/
tail logs/trades_collection_*.log

# 3. Add to crontab (every 5 minutes)
crontab -e
# Add: */5 * * * * /Users/florianschabus/polytrader/scripts/collect_trades_continuous.sh

# 4. Monitor first few runs
tail -f logs/trades_collection_*.log

# 5. Check database growth after 30 minutes
psql postgresql://polytrader:password@localhost:5432/polytrader -c "SELECT COUNT(*) FROM ohlcv_bars;"
```

## Integration with Monitoring

Add to your monitoring dashboard:

```sql
-- Data collection health check
SELECT 
    'Continuous Collection' as metric,
    CASE 
        WHEN EXTRACT(EPOCH FROM (NOW() - MAX(timestamp)))/60 < 10 THEN 'HEALTHY'
        WHEN EXTRACT(EPOCH FROM (NOW() - MAX(timestamp)))/60 < 30 THEN 'WARNING'
        ELSE 'CRITICAL'
    END as status,
    EXTRACT(EPOCH FROM (NOW() - MAX(timestamp)))/60 as minutes_since_last_bar
FROM ohlcv_bars;
```

Alert if:
- No new bars in 10+ minutes (collection might be failing)
- No new bars in 30+ minutes (collection definitely failing)

---

**Status**: Ready to deploy  
**Recommended**: Every 5 minutes  
**Expected Data Growth**: ~300 KB/hour, ~7 MB/day
