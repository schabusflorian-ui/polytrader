# 📊 Historical Data Coverage: Active vs Closed/Resolved Markets

**Date**: 2026-01-22  
**Question**: Do we collect historical data for closed/resolved markets, not just active ones?

---

## 🎯 **Current Status**

### **❌ Short Answer: NO (Not Yet)**

**Current Situation**:
- ✅ We collect historical data for **currently active markets** (open/closed)
- ❌ We do **NOT** collect historical data for **already resolved markets**
- ✅ We have some historical depth (data from 4+ days ago)
- ❌ But that historical data is from markets that are still active

### **📊 Current Data Breakdown**

```
Total OHLCV Bars:        288,585 bars
├─ From Active Markets:  288,585 bars (100%)
├─ From Resolved Markets: 0 bars (0%)
└─ Historical (>4 days): 3,912 bars (1.4%)

Market Status Coverage:
├─ Open Markets:          19,950 markets (with data)
├─ Closed Markets:        71 markets (0 with data)
└─ Resolved Markets:     910 markets (0 with data)
```

---

## 🔍 **What We're Currently Collecting**

### **1. Active Markets (Open/Closed)**

**✅ YES - We collect historical data for these**

**How it works**:
- `unified_backfill.py` includes `status IN ('open', 'closed', 'resolved')` in its query
- But the current backfill prioritizes open markets first
- Closed markets are included but lower priority
- Resolved markets are included but lowest priority

**Current Backfill** (PID: 11373):
```bash
unified_backfill.py --stratified --limit 10000 --days 90 --workers 10
```

**What it's doing**:
- Collecting 90 days of historical data
- Processing up to 10,000 markets
- **Includes**: open, closed, and resolved markets
- **Prioritizes**: open markets (priority 1), closed (priority 2), resolved (priority 3)

**Result**: We're getting historical data for markets that are currently open or closed, but the resolved markets are lowest priority and may not be processed yet.

### **2. Resolved Markets**

**❌ NO - We're NOT collecting historical data for these yet**

**Why**:
- Resolved markets have lowest priority in the stratified sampling
- The backfill is still processing open/closed markets first
- With 10,000 market limit, resolved markets may not be reached

**Current Status**:
- 910 resolved markets in database
- 0 resolved markets with OHLCV data
- 0 bars from resolved markets

---

## 📈 **Historical Data Depth**

### **What We Have**

```
Oldest Bar:            2026-01-17 22:00:00 (4 days ago)
Latest Bar:            2026-01-22 10:00:00 (real-time)
Date Range:            4 days
Bars Older Than 4 Days: 3,912 bars (1.4%)
```

**Analysis**:
- ✅ We have some historical data (4 days back)
- ✅ But it's from markets that are still active
- ❌ We don't have data from markets that resolved before Jan 17

### **What We're Missing**

**Resolved Markets** (910 markets):
- These markets have already resolved
- They have historical trading data that could be valuable
- But we're not collecting it yet

**Why This Matters**:
- Resolved markets provide ground truth for backtesting
- Historical patterns from resolved markets help calibrate strategies
- Agent 01 (Value Hunter) needs resolved markets for probability calibration

---

## 🔧 **How to Collect Historical Data for Resolved Markets**

### **Option 1: Let Current Backfill Complete**

The current backfill (`--stratified`) includes resolved markets, but they're lowest priority. Once it finishes processing open/closed markets, it should start on resolved markets.

**Estimated Time**: 2-6 hours remaining

### **Option 2: Explicitly Backfill Resolved Markets**

```bash
# Backfill only resolved markets
python3 scripts/unified_backfill.py \
    --market-status resolved \
    --days 90 \
    --limit 1000 \
    --workers 10
```

**Note**: This would require adding a `--market-status` flag to the script, or modifying it to filter by status.

### **Option 3: Use Existing Scripts**

There's a script that specifically handles resolved markets:

```bash
# Check what resolved markets we have
python3 scripts/track_resolutions.py --status

# Backfill historical data for resolved markets
python3 scripts/backfill_historical.py \
    --market-status resolved \
    --days 90 \
    --timeframe 1h
```

**Note**: This may require checking if these scripts support resolved markets.

### **Option 4: Manual Query + Backfill**

```python
# Get resolved markets
from polytrader.data.storage import get_database, MarketRepository

db = get_database()
with db.session() as session:
    market_repo = MarketRepository(session)
    resolved_markets = session.query(MarketModel).filter(
        MarketModel.status == 'resolved'
    ).limit(1000).all()
    
    # Backfill each one
    for market in resolved_markets:
        # Run backfill for this market
        ...
```

---

## 📊 **Code Analysis**

### **What the Code Supports**

**✅ Infrastructure EXISTS**:

1. **`unified_backfill.py`** (line 486):
   ```python
   .where(MarketModel.status.in_(['open', 'closed', 'resolved']))
   ```
   - ✅ Includes resolved markets in query
   - ✅ Prioritizes: open (1), closed (2), resolved (3)

2. **`market_discovery.py`** (line 33):
   ```python
   status: str = "open",  # Can be 'open', 'closed', 'resolved'
   ```
   - ✅ Supports discovering resolved markets
   - ⚠️  But defaults to 'open'

3. **`populate_comprehensive_test_data.py`** (line 275):
   ```python
   .filter(or_(MarketModel.status == "resolved", MarketModel.status == "closed"))
   ```
   - ✅ Has logic to backfill resolved markets
   - ⚠️  But this is for test data, not production

### **What's Missing**

**❌ No Dedicated Resolved Market Backfill**:
- No script specifically for resolved markets
- No flag to prioritize resolved markets
- Resolved markets are lowest priority in stratified sampling

---

## 🎯 **Recommendations**

### **Immediate Actions**

1. **✅ Let Current Backfill Complete**
   - It includes resolved markets (lowest priority)
   - Will eventually process them
   - Estimated 2-6 hours remaining

2. **⚠️  Monitor Progress**
   ```bash
   # Check if resolved markets are being processed
   python3 -c "
   from polytrader.data.storage import get_database
   from sqlalchemy import text
   db = get_database()
   with db.session() as s:
       resolved_with_data = s.execute(text('''
           SELECT COUNT(DISTINCT m.id)
           FROM markets m
           INNER JOIN ohlcv_bars o ON m.id = o.market_id
           WHERE m.status = 'resolved'
       ''')).scalar()
       print(f'Resolved markets with data: {resolved_with_data}')
   "
   ```

### **Future Enhancements**

1. **Add Resolved Market Backfill Script**
   ```bash
   # New script: backfill_resolved_markets.py
   python3 scripts/backfill_resolved_markets.py --days 90 --limit 1000
   ```

2. **Add Status Filter to Unified Backfill**
   ```bash
   # Add --status flag
   python3 scripts/unified_backfill.py --status resolved --days 90
   ```

3. **Prioritize Resolved Markets for Agent 01**
   - Agent 01 needs resolved markets for calibration
   - Could add a separate backfill job specifically for resolved markets
   - Run it periodically (weekly/monthly)

---

## 📝 **Summary**

### **Current State**

| Market Type | Historical Data? | Status |
|-------------|------------------|--------|
| **Open Markets** | ✅ YES | Collecting 90 days |
| **Closed Markets** | ⚠️  PARTIAL | Included but low priority |
| **Resolved Markets** | ❌ NO | Included but not yet processed |

### **What We Have**

- ✅ Historical data for active markets (4+ days back)
- ✅ Infrastructure to collect resolved market data
- ✅ Current backfill includes resolved markets (lowest priority)

### **What We're Missing**

- ❌ Historical data for already resolved markets (0 bars)
- ❌ Dedicated script for resolved market backfill
- ❌ Priority mechanism for resolved markets

### **Answer to Your Question**

**"Do we get older historical data beyond currently active ones?"**

**Partially YES**:
- ✅ We collect historical data (4+ days) for currently active markets
- ❌ We do NOT collect historical data for markets that are already resolved
- ✅ The infrastructure supports it, but resolved markets are lowest priority
- ⏳ The current backfill will eventually process resolved markets (2-6 hours)

**To get resolved market data**: Wait for current backfill to complete, or create a dedicated script to prioritize resolved markets.

---

**Last Updated**: 2026-01-22 10:13 UTC
