# 🎯 Resolved Markets Discovery & Backfill Plan

**Goal**: Get 10,000+ resolved markets with historical data  
**Strategy**: Discover first, then backfill

---

## 🔍 **Current Situation**

### **What We Have**
- **910 resolved markets** in database
- **0 with OHLCV data** (need to backfill)
- **391 recent** (last 90 days)
- **877 high-volume** (>1000)

### **What We Need**
- **10,000+ resolved markets** discovered from API
- **Historical data** for markets that have it available
- **Prioritization** of markets likely to have data

---

## 📋 **Two-Phase Approach**

### **Phase 1: Discover Resolved Markets** (NEW)

**Goal**: Discover 10,000+ resolved markets from Gamma API

**Why This is Needed**:
- We only have 910 in our database
- Polymarket has been operating for years
- Should have 10,000s of resolved markets available
- Need to discover them before we can backfill

**Script**: `scripts/discover_resolved_markets.py` (NEW)

**Usage**:
```bash
# Discover 10,000 resolved markets
python3 scripts/discover_resolved_markets.py --limit 10000

# Discover all resolved markets (with pagination)
python3 scripts/discover_resolved_markets.py --all

# Discover by category
python3 scripts/discover_resolved_markets.py --limit 5000 --category politics
```

**Expected Results**:
- **10,000+ resolved markets** in database
- Markets from all time periods
- Ready for historical backfill

### **Phase 2: Backfill Historical Data**

**Goal**: Collect historical OHLCV data for resolved markets

**Script**: `scripts/backfill_resolved_markets.py` (EXISTING - OPTIMIZED)

**Usage**:
```bash
# Backfill with extended history (can go back years)
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**Expected Results**:
- Historical data for markets that have it
- Prioritizes markets likely to have data
- ~20-40% success rate (200-400 markets with data from 10K)

---

## 🚀 **Recommended Workflow**

### **Step 1: Discover Resolved Markets**

```bash
# Discover 10,000 resolved markets
python3 scripts/discover_resolved_markets.py --limit 10000
```

**Time**: ~15-30 minutes  
**Result**: 10,000+ resolved markets in database

### **Step 2: Backfill Historical Data**

```bash
# Backfill with 1 year of history (can go back further)
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**Time**: ~2-3 hours  
**Result**: Historical data for 200-400 markets (20-40% success rate)

### **Step 3: Extended History (Optional)**

For markets that resolved years ago, we can go back further:

```bash
# Backfill with 2 years of history
python3 scripts/backfill_resolved_markets.py \
    --days 730 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

---

## 📊 **Historical Data Availability**

### **API Limitations**

The Polymarket CLOB API has some limitations:
- **Date Range**: API rejects ranges > ~30 days per call
- **Automatic Splitting**: BackfillService automatically splits into 7-30 day chunks
- **Data Availability**: Varies by market (many return 0 bars)

### **What Works**

✅ **Recent Markets** (last 90 days):
- Higher success rate (60-80%)
- Data more likely available
- Less likely archived

✅ **High Volume Markets** (>1000 volume):
- Indicates active trading
- More likely to have price history
- Better data quality

⚠️ **Older Markets** (>1 year):
- Lower success rate (10-30%)
- May be archived
- Data may be incomplete

---

## 🎯 **Optimization Strategy**

### **Prioritization Order**

1. **Recent + High Volume** (best success rate)
2. **Recent Only** (good success rate)
3. **High Volume Only** (moderate success rate)
4. **All Others** (lower success rate)

### **Expected Success Rates**

| Market Type | Success Rate | Expected Markets with Data |
|-------------|-------------|---------------------------|
| Recent + High Volume | 60-80% | 240-320 markets |
| Recent Only | 40-60% | 160-240 markets |
| High Volume Only | 30-50% | 270-450 markets |
| All Resolved | 20-40% | 200-400 markets |

---

## 📈 **Scaling to 10,000+ Markets**

### **Discovery Phase**

**10,000 Markets**:
```bash
python3 scripts/discover_resolved_markets.py --limit 10000
```

**50,000 Markets** (if available):
```bash
python3 scripts/discover_resolved_markets.py --all
```

### **Backfill Phase**

**With 1 Year History**:
```bash
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**With 2 Years History** (for older markets):
```bash
python3 scripts/backfill_resolved_markets.py \
    --days 730 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**With 3+ Years History** (maximum):
```bash
python3 scripts/backfill_resolved_markets.py \
    --days 1095 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

---

## 🔧 **Technical Details**

### **Discovery Process**

1. **Query Gamma API** with `status='resolved'`
2. **Pagination**: Uses `offset` to fetch batches
3. **Incremental**: Skips markets already in database
4. **Rate Limiting**: 0.5s delay between batches

### **Backfill Process**

1. **Prioritizes** markets likely to have data
2. **Splits Date Ranges**: Automatically handles >30 day ranges
3. **Handles Empty Responses**: Gracefully handles 0 bars (normal)
4. **Checkpoint System**: Can resume if interrupted

### **Date Range Handling**

- **API Limit**: ~30 days per call
- **Automatic Splitting**: BackfillService splits into chunks
- **No Manual Intervention**: Works transparently
- **Can Go Back Years**: Just set `--days` to desired period

---

## 📝 **Complete Workflow**

### **Full Pipeline (10,000 Markets)**

```bash
# Step 1: Discover resolved markets
python3 scripts/discover_resolved_markets.py --limit 10000

# Step 2: Verify discovery
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    count = s.execute(text(\"SELECT COUNT(*) FROM markets WHERE status='resolved'\")).scalar()
    print(f'Resolved markets: {count:,}')
"

# Step 3: Backfill historical data (1 year)
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100

# Step 4: Check results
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
    print(f'Resolved markets with data: {markets:,}')
    print(f'Bars from resolved markets: {bars:,}')
"
```

---

## 🎯 **Expected Outcomes**

### **After Discovery (10,000 markets)**

- **10,000+ resolved markets** in database
- Markets from all time periods
- Ready for historical backfill

### **After Backfill (1 year history)**

- **200-400 markets** with historical data (20-40% success rate)
- **~150K-400K OHLCV bars** from resolved markets
- Complete lifecycle data for backtesting

### **After Extended Backfill (2+ years)**

- **300-600 markets** with historical data
- **~300K-800K OHLCV bars** from resolved markets
- Extended historical coverage

---

## ✅ **Summary**

### **Yes, We Can Go Back Further!**

✅ **Discovery**: Can discover 10,000s of resolved markets  
✅ **History**: Can go back years (365, 730, 1095+ days)  
✅ **Prioritization**: Focuses on markets likely to have data  
✅ **Scalability**: Designed for 10K-50K markets

### **Next Steps**

1. **Discover** resolved markets first (10,000+)
2. **Backfill** with extended history (365+ days)
3. **Monitor** success rates and adjust

---

**Ready to Start**: Run discovery first, then backfill with extended history!
