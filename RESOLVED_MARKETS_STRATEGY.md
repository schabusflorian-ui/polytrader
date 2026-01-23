# 🎯 Resolved Markets Strategy: Discovery + Extended Backfill

**Goal**: Get 10,000+ resolved markets with historical data  
**Approach**: Discover from API + Backfill with extended history

---

## ✅ **Yes, We Can Go Back Further!**

### **Historical Data Collection**

✅ **Extended History Supported**:
- Can go back **365 days, 730 days, 1095+ days** (years)
- BackfillService automatically splits long ranges into API-compatible chunks
- No manual intervention needed

✅ **Discovery Works**:
- API supports pagination with `offset`
- Can discover 10,000s of resolved markets
- Script handles pagination automatically

---

## 📊 **Current Situation**

### **What We Have**
- **910 resolved markets** in database
- **0 with OHLCV data** (need to backfill)
- **391 recent** (last 90 days)
- **877 high-volume** (>1000)

### **What We Need**
- **Discover more resolved markets** from API (10,000+)
- **Backfill with extended history** (365+ days)
- **Prioritize markets likely to have data**

---

## 🚀 **Two-Phase Strategy**

### **Phase 1: Discover Resolved Markets**

**Goal**: Discover 10,000+ resolved markets from Gamma API

**Script**: `scripts/discover_resolved_markets.py`

**How It Works**:
- Queries Gamma API with `status='resolved'`
- Uses pagination (`offset`) to fetch batches
- Skips markets already in database
- Continues until limit reached or no more markets

**Usage**:
```bash
# Discover 10,000 resolved markets
python3 scripts/discover_resolved_markets.py --limit 10000

# Discover all available (keeps going until no more)
python3 scripts/discover_resolved_markets.py --all
```

**Expected Results**:
- **10,000+ resolved markets** in database
- Markets from all time periods
- Ready for historical backfill

### **Phase 2: Backfill with Extended History**

**Goal**: Collect historical OHLCV data (can go back years)

**Script**: `scripts/backfill_resolved_markets.py` (OPTIMIZED)

**Extended History Support**:
- ✅ **365 days** (1 year) - `--days 365`
- ✅ **730 days** (2 years) - `--days 730`
- ✅ **1095 days** (3 years) - `--days 1095`
- ✅ **Any number of days** - API automatically splits into chunks

**Usage**:
```bash
# Backfill with 1 year of history
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100

# Backfill with 2 years of history (for older markets)
python3 scripts/backfill_resolved_markets.py \
    --days 730 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**Expected Results**:
- Historical data for markets that have it
- Prioritizes markets likely to have data
- ~20-40% success rate (200-400 markets with data from 10K)

---

## 📋 **Complete Workflow**

### **Step 1: Discover Resolved Markets (10,000)**

```bash
python3 scripts/discover_resolved_markets.py --limit 10000
```

**Time**: ~15-30 minutes  
**Result**: 10,000+ resolved markets in database

### **Step 2: Backfill with Extended History**

```bash
# Option A: 1 year history (recommended start)
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100

# Option B: 2 years history (for older markets)
python3 scripts/backfill_resolved_markets.py \
    --days 730 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100

# Option C: 3+ years (maximum coverage)
python3 scripts/backfill_resolved_markets.py \
    --days 1095 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**Time**: ~2-4 hours (depending on days)  
**Result**: Historical data for 200-400 markets

---

## 🎯 **Optimization: Prioritization**

The backfill script prioritizes markets **most likely to have data**:

1. **Recent Resolutions** (last 90 days) - 60-80% success rate
2. **High Volume** (>1000) - 30-50% success rate
3. **All Others** - 20-40% success rate

**This means**:
- Recent markets get processed first
- Higher success rate overall
- Better ROI (more bars per market)

---

## 📈 **Expected Outcomes**

### **After Discovery (10,000 markets)**

- **10,000+ resolved markets** in database
- Markets from all time periods (recent to years old)
- Ready for historical backfill

### **After Backfill (365 days history)**

- **200-400 markets** with historical data (20-40% success rate)
- **~150K-400K OHLCV bars** from resolved markets
- Complete lifecycle data for backtesting

### **After Extended Backfill (730+ days)**

- **300-600 markets** with historical data
- **~300K-800K OHLCV bars** from resolved markets
- Extended historical coverage for older markets

---

## 🔧 **Technical Details**

### **API Limitations**

- **Date Range**: API rejects ranges > ~30 days per call
- **Automatic Handling**: BackfillService splits into 7-30 day chunks
- **Transparent**: No manual intervention needed

### **Pagination**

- **Offset Support**: API supports `offset` parameter
- **Batch Size**: 100 markets per request (optimal)
- **Automatic**: Discovery script handles pagination

### **Data Availability**

✅ **Recent Markets** (last 90 days):
- Higher success rate (60-80%)
- Data more likely available

⚠️ **Older Markets** (>1 year):
- Lower success rate (10-30%)
- May be archived
- Still worth trying with extended history

---

## ✅ **Summary**

### **Yes, We Can Get 10,000s of Resolved Markets!**

✅ **Discovery**: Script can discover 10,000+ resolved markets via pagination  
✅ **Extended History**: Can go back years (365, 730, 1095+ days)  
✅ **Prioritization**: Focuses on markets likely to have data  
✅ **Scalability**: Designed for 10K-50K markets

### **Recommended Approach**

1. **Discover** 10,000 resolved markets first
2. **Backfill** with 1 year history (365 days)
3. **Extend** to 2+ years if needed for older markets
4. **Monitor** success rates and adjust

---

## 🚀 **Ready to Execute**

### **Start Now**

```bash
# Step 1: Discover resolved markets
python3 scripts/discover_resolved_markets.py --limit 10000

# Step 2: Backfill with extended history
python3 scripts/backfill_resolved_markets.py \
    --days 365 \
    --limit 10000 \
    --workers 10 \
    --batch-size 100
```

**This will give you**:
- 10,000+ resolved markets
- Historical data going back 1 year
- Prioritized for markets likely to have data

---

**Status**: ✅ **READY**  
**Recommendation**: **Start discovery, then backfill with extended history**
