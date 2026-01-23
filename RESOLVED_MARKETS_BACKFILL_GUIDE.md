# 📊 Resolved Markets Backfill Guide

**Script**: `scripts/backfill_resolved_markets.py`  
**Purpose**: Dedicated historical data collection for resolved markets  
**Scale**: Designed for 10,000 - 50,000+ markets

---

## 🎯 **Quick Start**

### **Intermediate Goal: 10,000 Markets**

```bash
# Backfill 10,000 resolved markets (90 days history)
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**Expected Time**: ~8-12 hours  
**Expected Results**: ~500K-1M OHLCV bars

### **Long-Term Goal: 50,000 Markets**

```bash
# Option 1: Single run (will take 2-3 days)
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --limit 50000 \
    --workers 20 \
    --batch-size 1000

# Option 2: Run in batches (recommended)
# Batch 1: Markets 0-10,000
python3 scripts/backfill_resolved_markets.py --days 90 --limit 10000 --workers 10

# Batch 2: Markets 10,000-20,000 (after batch 1 completes)
python3 scripts/backfill_resolved_markets.py --days 90 --limit 20000 --workers 10

# Continue in batches of 10K...
```

**Expected Time**: 2-3 days (single run) or 1-2 days (batched)  
**Expected Results**: ~2.5M-5M OHLCV bars

---

## 📋 **Usage Examples**

### **Basic Usage**

```bash
# Backfill all resolved markets (90 days)
python3 scripts/backfill_resolved_markets.py --days 90

# Backfill with custom parameters
python3 scripts/backfill_resolved_markets.py \
    --days 180 \
    --limit 5000 \
    --workers 15 \
    --batch-size 200
```

### **Incremental Mode** (Skip markets with existing data)

```bash
# Only process markets without OHLCV data
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --incremental
```

**Use Case**: Re-run after initial backfill to catch any missed markets or new resolved markets.

### **Resume from Checkpoint**

```bash
# Resume from last checkpoint (auto-detected)
python3 scripts/backfill_resolved_markets.py --days 90

# Resume from specific checkpoint file
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --resume-from logs/resolved_backfill_checkpoint.json
```

**Use Case**: If backfill is interrupted, resume from where it left off.

### **Fresh Start** (Ignore checkpoint)

```bash
# Start fresh, ignore existing checkpoint
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --no-checkpoint
```

---

## ⚙️ **Configuration Options**

### **Time Range**

```bash
--days 90          # Collect 90 days of history (default)
--days 180        # Collect 6 months of history
--days 365        # Collect 1 year of history
```

**Recommendation**: Start with 90 days. Can expand later if needed.

### **Scale Control**

```bash
--limit 10000     # Process up to 10,000 markets
--limit 50000     # Process up to 50,000 markets
--limit 100000    # Process all resolved markets (no limit)
```

**Recommendation**: 
- **Intermediate**: `--limit 10000`
- **Long-term**: `--limit 50000` (or run in batches)

### **Performance Tuning**

```bash
--workers 10      # 10 parallel workers (default)
--workers 20      # 20 parallel workers (faster, more API load)
--workers 5       # 5 parallel workers (slower, less API load)

--batch-size 100  # Process 100 markets per batch (default)
--batch-size 1000 # Process 1000 markets per batch (faster, less frequent checkpoints)
```

**Recommendation**:
- **10K markets**: `--workers 10 --batch-size 100`
- **50K markets**: `--workers 20 --batch-size 1000`

### **Rate Limiting**

```bash
--rate-limit-delay 0.5  # 0.5 seconds between API calls (default)
--rate-limit-delay 1.0  # 1 second (slower, safer for API)
--rate-limit-delay 0.3  # 0.3 seconds (faster, may hit rate limits)
```

**Recommendation**: Keep default (0.5s) unless you hit rate limits.

---

## 📊 **Monitoring Progress**

### **Check Current Status**

```bash
# View checkpoint file
cat logs/resolved_backfill_checkpoint.json

# Check how many resolved markets we have
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    total = s.execute(text(\"SELECT COUNT(*) FROM markets WHERE status='resolved'\")).scalar()
    with_data = s.execute(text('''
        SELECT COUNT(DISTINCT m.id)
        FROM markets m
        INNER JOIN ohlcv_bars o ON m.id = o.market_id
        WHERE m.status = 'resolved'
    ''')).scalar()
    print(f'Total resolved: {total:,}')
    print(f'With OHLCV data: {with_data:,}')
    print(f'Remaining: {total - with_data:,}')
"
```

### **Watch Logs**

```bash
# Follow backfill progress
tail -f logs/polytrader.log | grep "resolved_backfill\|batch_completed"

# Or watch for errors
tail -f logs/polytrader.log | grep "ERROR\|backfill_failed"
```

### **Check Database Progress**

```bash
# Count bars from resolved markets
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    bars = s.execute(text('''
        SELECT COUNT(*)
        FROM ohlcv_bars o
        WHERE EXISTS (
            SELECT 1 FROM markets m
            WHERE m.id = o.market_id
            AND m.status = 'resolved'
        )
    ''')).scalar()
    print(f'OHLCV bars from resolved markets: {bars:,}')
"
```

---

## 🎯 **Recommended Workflow**

### **Phase 1: Intermediate Goal (10,000 markets)**

```bash
# Step 1: Initial backfill
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100

# Step 2: Verify results
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    markets = s.execute(text('''
        SELECT COUNT(DISTINCT m.id)
        FROM markets m
        INNER JOIN ohlcv_bars o ON m.id = o.market_id
        WHERE m.status = 'resolved'
    ''')).scalar()
    bars = s.execute(text('''
        SELECT COUNT(*)
        FROM ohlcv_bars o
        WHERE EXISTS (
            SELECT 1 FROM markets m
            WHERE m.id = o.market_id AND m.status = 'resolved'
        )
    ''')).scalar()
    print(f'Markets with data: {markets:,}')
    print(f'Total bars: {bars:,}')
"

# Step 3: Incremental update (catch any missed)
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --limit 10000 \
    --incremental
```

**Expected Results**:
- ~10,000 resolved markets with OHLCV data
- ~500K-1M OHLCV bars
- ~8-12 hours runtime

### **Phase 2: Long-Term Goal (50,000 markets)**

**Option A: Single Run** (2-3 days)

```bash
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --limit 50000 \
    --workers 20 \
    --batch-size 1000
```

**Option B: Batched Approach** (Recommended - 1-2 days total)

```bash
# Run in 5 batches of 10K each
for batch in 1 2 3 4 5; do
    echo "Starting batch $batch..."
    python3 scripts/backfill_resolved_markets.py \
        --days 90 \
        --limit $((batch * 10000)) \
        --workers 10 \
        --batch-size 100
    
    # Wait between batches (optional)
    sleep 60
done
```

**Expected Results**:
- ~50,000 resolved markets with OHLCV data
- ~2.5M-5M OHLCV bars
- ~2-3 days runtime (single) or ~1-2 days (batched)

---

## 🔧 **Troubleshooting**

### **Rate Limit Errors**

**Symptoms**: API errors, 429 status codes

**Solution**:
```bash
# Increase delay between calls
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --rate-limit-delay 1.0 \
    --workers 5  # Reduce workers too
```

### **Out of Memory**

**Symptoms**: Process killed, memory errors

**Solution**:
```bash
# Reduce batch size and workers
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --batch-size 50 \
    --workers 5
```

### **Interrupted Backfill**

**Symptoms**: Process stopped, need to resume

**Solution**:
```bash
# Resume from checkpoint (automatic)
python3 scripts/backfill_resolved_markets.py --days 90

# Or specify checkpoint file
python3 scripts/backfill_resolved_markets.py \
    --days 90 \
    --resume-from logs/resolved_backfill_checkpoint.json
```

### **No Data Returned**

**Symptoms**: 0 bars backfilled for many markets

**Explanation**: This is normal! Many resolved markets may not have historical data available from the API (data may be archived or unavailable).

**Solution**: This is expected behavior. The script will continue processing other markets.

---

## 📈 **Performance Benchmarks**

### **10,000 Markets**

| Configuration | Time | Bars | Rate |
|---------------|------|------|------|
| 10 workers, 100 batch | ~10 hours | ~800K bars | ~1,000 markets/hour |
| 20 workers, 1000 batch | ~6 hours | ~800K bars | ~1,600 markets/hour |

### **50,000 Markets**

| Configuration | Time | Bars | Rate |
|---------------|------|------|------|
| 10 workers, 100 batch | ~50 hours | ~4M bars | ~1,000 markets/hour |
| 20 workers, 1000 batch | ~30 hours | ~4M bars | ~1,600 markets/hour |

**Note**: Actual performance depends on:
- API response times
- Network latency
- Market data availability
- Database write performance

---

## 🎯 **Success Criteria**

### **Intermediate Goal (10,000 markets)**

✅ **Success**:
- 10,000+ resolved markets with OHLCV data
- 500K+ OHLCV bars collected
- <5% failure rate
- Checkpoint saved for resume capability

### **Long-Term Goal (50,000 markets)**

✅ **Success**:
- 50,000+ resolved markets with OHLCV data
- 2.5M+ OHLCV bars collected
- <5% failure rate
- All batches completed successfully

---

## 📝 **Checkpoint File**

**Location**: `logs/resolved_backfill_checkpoint.json`

**Contents**:
```json
{
  "processed_market_ids": ["market_1", "market_2", ...],
  "stats": {
    "markets_total": 10000,
    "markets_processed": 5000,
    "markets_successful": 4950,
    "markets_failed": 50,
    "bars_backfilled": 400000,
    ...
  },
  "timestamp": "2026-01-22T10:00:00"
}
```

**Use Cases**:
- Resume interrupted backfills
- Track progress
- Debug issues
- Estimate completion time

---

## 🚀 **Next Steps After Backfill**

1. **Verify Data Quality**
   ```bash
   python3 scripts/validate_backtest_data.py
   ```

2. **Update Agent Readiness**
   - Agent 01 (Value Hunter) will have resolved markets for calibration
   - Backtesting will have ground truth data

3. **Run Analysis**
   ```bash
   # Analyze resolved market patterns
   python3 scripts/analyze_resolved_markets.py
   ```

---

**Last Updated**: 2026-01-22  
**Script Version**: 1.0
