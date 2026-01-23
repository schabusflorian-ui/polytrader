# 🔍 Discovery for Older Markets - >10,000 Target

**Date**: 2026-01-22 20:59 UTC  
**Status**: ✅ **RUNNING**

---

## 🎯 **Goal**

Find older resolved markets to reach **>10,000 total resolved markets**.

### **Current Status**

```
Current Total:  6,057 markets
Target:         >10,000 markets
Need to Find:   ~3,943+ more markets
Date Range:     2020-11-05 to 2026-01-19
```

---

## 🚀 **Execution**

### **Command**

```bash
python3 scripts/discover_resolved_markets.py --all --batch-size 100
```

**Why `--all`**:
- Discovers ALL available resolved markets from API
- Uses pagination to go through all offsets
- Automatically skips markets that already exist
- Will find older markets at higher offsets

### **How It Works**

1. **Pagination**: Starts at offset 0, increments by batch_size
2. **API Query**: Fetches markets with `status='resolved'`
3. **Filtering**: Only processes markets that appear resolved (checks `resolvedBy`, `closed`, etc.)
4. **Deduplication**: Skips markets that already exist in database
5. **Continues**: Until no more markets found or API returns empty

---

## 📊 **Expected Results**

### **Markets to Find**

- **Current**: 6,057 markets
- **Target**: >10,000 markets
- **Additional Needed**: ~3,943+ markets

### **Where They Are**

- **Higher Offsets**: Older markets likely at higher API offsets
- **Different Time Periods**: Markets from 2020-2023 may be at different offsets
- **Various Categories**: Different categories may have different pagination

---

## ⏱️ **Timeline**

- **Started**: 20:59 UTC
- **Expected Duration**: ~30-60 minutes (depends on API response)
- **Completion**: When all available markets discovered or API exhausted

---

## 📈 **Monitoring**

### **Check Process**

```bash
ps aux | grep discover_resolved_markets | grep -v grep
```

### **Check Progress**

```bash
# View logs
tail -f logs/discovery_all_markets.log

# Check count
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    count = s.execute(text(\"SELECT COUNT(*) FROM markets WHERE status='resolved'\")).scalar()
    print(f'Resolved markets: {count:,}')
    print(f'Progress to 10K: {count/10000*100:.1f}%')
"
```

### **Check Recent Activity**

```bash
python3 -c "
from polytrader.data.storage import get_database
from sqlalchemy import text
db = get_database()
with db.session() as s:
    recent = s.execute(text('''
        SELECT COUNT(*)
        FROM markets
        WHERE status = 'resolved'
        AND updated_at >= NOW() - INTERVAL '10 minutes'
    ''')).scalar()
    print(f'Recently added (10 min): {recent:,}')
"
```

---

## ✅ **What to Expect**

### **Success Indicators**

- ✅ Process running (check with `ps aux`)
- ✅ Database count increasing
- ✅ Log file growing with activity
- ✅ "synced" messages showing new markets

### **Completion**

- **Reaches 10,000+**: Success! Target achieved
- **API Exhausted**: No more markets available (may be less than 10K total)
- **Process Stops**: After 3 consecutive empty batches

---

## 🎯 **Summary**

### **Status**

- ✅ **Discovery Running**: Finding all available resolved markets
- ✅ **Target**: >10,000 total resolved markets
- ✅ **Method**: Using `--all` flag to discover everything available

### **Expected Outcome**

- **Best Case**: Find 10,000+ markets (target achieved)
- **Realistic**: Find all available markets (may be 8K-12K depending on API)
- **Result**: Maximum coverage of resolved markets for historical analysis

---

**Status**: ✅ **RUNNING**  
**Target**: **>10,000 resolved markets**  
**Method**: **Discover all available markets via pagination**
