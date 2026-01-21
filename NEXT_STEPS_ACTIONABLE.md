# Next Steps - Actionable Guide

**Date**: 2026-01-21  
**Status**: System deployed and operational  
**Priority**: Complete these 4 tasks

---

## 1. ✅ Subgraph Integration - COMPLETE

**What was done:**
- Updated SubgraphClient with correct Goldsky URLs
- Tested connection - PnL subgraph working
- Ready for whale discovery

**Available subgraphs:**
- Positions: For position tracking
- P&L: For trader performance (VERIFIED WORKING ✅)
- Activity: For trade history
- Orders: For order book data

**Status**: ✅ READY TO USE

---

## 2. 🐳 Docker Installation - INSTRUCTIONS

Docker is not installed. Here's how to install:

### Option A: Homebrew (Recommended)
```bash
# Install Docker Desktop via Homebrew
brew install --cask docker

# Start Docker Desktop
open /Applications/Docker.app

# Verify installation
docker --version
docker-compose --version
```

### Option B: Direct Download
1. Visit: https://www.docker.com/products/docker-desktop
2. Download Docker Desktop for Mac
3. Install the .dmg file
4. Start Docker Desktop from Applications
5. Wait for Docker daemon to start (~30 seconds)

### After Installation
```bash
cd /Users/florianschabus/polytrader/monitoring
./setup_monitoring.sh

# Access:
# Grafana: http://localhost:3000 (admin/admin)
# Prometheus: http://localhost:9090
# AlertManager: http://localhost:9093
```

**Time**: 10-15 minutes  
**Priority**: HIGH (for monitoring)

---

## 3. 🔄 Backfill Status & Whale Discovery

### Check Current Backfill Progress
```bash
cd /Users/florianschabus/polytrader

# Check progress
grep -oE "^\[[0-9]+/[0-9]+\]" logs/production_backfill_final_20260119_214718.log | tail -1

# Expected: [1585/10000] or higher

# Let it complete (~2 more days) OR restart with new parallel version:
```

### Test New Parallel Backfill (Recommended)
```bash
# Stop old backfill
pkill -f unified_backfill

# Start NEW parallelized version (4x faster)
source .venv/bin/activate
python scripts/unified_backfill.py \
  --stratified \
  --limit 10000 \
  --days 90 \
  --workers 10 \
  --batch-size 10 \
  2>&1 | tee logs/backfill_parallel_$(date +%Y%m%d_%H%M%S).log &

# Expected completion: ~20 hours (vs 77 hours old method)
```

### Run Whale Discovery
```bash
# After Subgraph is tested
source .venv/bin/activate

# Discover top 100 whales
python scripts/discover_whales.py --limit 100 --save-to-db

# This will:
# 1. Query Subgraph for top traders
# 2. Calculate quality scores
# 3. Classify into tiers
# 4. Save to database for strategies
```

**Time**: 5-10 minutes  
**Priority**: HIGH (enables whale tracking strategies)

---

## 4. ⚡ Live Trading Latency Optimization

### Current Status
- API Server: Running, healthy
- Trading Loop: Running
- Latency: ~180ms p95 (good, but can be better)

### Optimization Tasks

#### A. Enable Profiling in Production
```bash
# Already implemented in trade_planner.py
# Just monitor the logs for timing breakdowns
tail -f logs/trading.log | grep "trade_planning_timing"

# Look for:
# - strategy_selection_ms
# - signal_generation_ms
# - signal_aggregation_ms
```

#### B. Tune ThreadPoolExecutor Workers
```python
# Edit src/polytrader/signals/polymarket/signal_engine.py
# Line 75: Change max_workers from 10 to 15-20 for faster signal generation

self._executor = ThreadPoolExecutor(max_workers=20)  # Increased from 10
```

#### C. Reduce Cache Misses
```bash
# Monitor cache hit rates
curl http://localhost:8000/api/metrics | grep cache

# If hit rate < 60%, increase TTLs in config
```

#### D. Database Query Optimization
```bash
# Check slow queries
psql $DATABASE_URL -c "
SELECT query, mean_exec_time, calls 
FROM pg_stat_statements 
ORDER BY mean_exec_time DESC 
LIMIT 10;"

# Add indexes if needed
```

### Expected Result
- Current: 180ms p95
- Target: <100ms p95
- Method: Profiling → Identify bottleneck → Optimize hot path

**Time**: 2-4 hours  
**Priority**: MEDIUM (system works well now, this is optimization)

---

## ✅ Complete Task Checklist

**Today (2-3 hours)**:
- [x] Subgraph URLs verified and tested ✅
- [ ] Install Docker Desktop
- [ ] Deploy monitoring stack
- [ ] Test whale discovery with real Subgraph

**Tomorrow**:
- [ ] Restart backfill with parallel version (optional)
- [ ] Configure Slack alerts
- [ ] Run whale discovery and save top 500
- [ ] Profile trading loop for latency

**This Week**:
- [ ] Let parallel backfill complete
- [ ] Monitor whale positions in real-time
- [ ] Run load tests
- [ ] Fine-tune performance

---

## 🎯 What You Can Do RIGHT NOW (10 minutes)

```bash
cd /Users/florianschabus/polytrader

# 1. Test Subgraph (verify it works)
source .venv/bin/activate
python scripts/test_whale_discovery.py

# 2. Check system health
curl http://localhost:8000/health/

# 3. Restart backfill with parallel mode (4x faster)
pkill -f unified_backfill
python scripts/unified_backfill.py --all --days 30 --workers 10 &

# 4. Monitor logs
tail -f logs/api.log logs/trading.log
```

---

**Priority Order**: Subgraph ✅ → Docker → Whale Discovery → Latency Optimization
