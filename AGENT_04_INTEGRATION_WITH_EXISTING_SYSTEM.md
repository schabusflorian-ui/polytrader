# Agent 04 Integration with Existing Whale Tracking System

**Date:** January 20, 2026  
**Discovery:** Existing whale tracking infrastructure found!

---

## 🎯 Key Finding

**You already have a comprehensive whale tracking and leaderboard system!**

The scripts I built for Agent 04 are complementary, but we should **integrate with existing infrastructure** rather than duplicate functionality.

---

## 🏗️ Existing Infrastructure

### Core Whale Tracking Components

1. **Curated Whale Manager** (`src/polytrader/analytics/factors/curated_whales.py`)
   - Maintains list of known whale addresses
   - Currently has 1 known whale (Theo/GCR): `0x56687bf447db6ffa42ffe2204a05edaa20f55839`
   - Can add more via `add_discovered_whale(address, name, source)`

2. **Performance Ranker** (`src/polytrader/analytics/factors/performance_ranker.py`)
   - Ranks traders across 6 dimensions
   - Generates daily leaderboards
   - Calculates composite scores

3. **Existing Collection Scripts:**
   - `collect_whale_data.py` - Collects whale profiles from Polymarket API ✅
   - `discover_whales_auto.py` - Discovers whales from orderbook + trades ✅
   - `manage_leaderboards.py` - Updates and queries leaderboards ✅
   - `validate_and_collect_whales.py` - System validation ✅

---

## 🔄 Integration Strategy

### What to Keep from New Pipeline

✅ **KEEP (No Overlap):**
- `init_trader_tables.py` - Creates new tables for Agent 04
- `calculate_flow_metrics.py` - Flow analysis (unique functionality)
- `populate_agent04_factors.py` - Factor generation (unique)
- `start_whale_tracking.py` - Continuous service wrapper

❌ **REPLACE (Use Existing):**
- ~~`collect_whale_positions.py`~~ → Use `collect_whale_data.py`
- ~~`calculate_trader_performance.py`~~ → Use `manage_leaderboards.py` OR keep for simpler interface

---

## 📋 Updated Quick Start

### Step 1: Initialize Agent 04 Tables

```bash
# Create the new tables for Agent 04
python3 scripts/init_trader_tables.py
```

### Step 2: Add Whale Addresses

**Option A: Manually add to curated_whales.py**
```python
# Edit: src/polytrader/analytics/factors/curated_whales.py

KNOWN_WHALES = {
    "0x56687bf447db6ffa42ffe2204a05edaa20f55839": WhaleInfo(
        address="0x56687bf447db6ffa42ffe2204a05edaa20f55839",
        name="Theo (GCR)",
        source="Twitter/Social Media",
        # ... existing entry
    ),
    
    # ADD YOUR WHALES HERE:
    "0xYOUR_WHALE_ADDRESS_HERE": WhaleInfo(
        address="0xYOUR_WHALE_ADDRESS_HERE",
        name="Whale Name",
        source="Where you found them",
        notable_bets=["Notable trades"],
        estimated_volume=100000,
    ),
}
```

**Option B: Use whale discovery script**
```bash
# Automatically discover whales from orderbook and trades
python3 scripts/discover_whales_auto.py
```

### Step 3: Collect Whale Data (Use Existing Script!)

```bash
# This is BETTER than my new collect_whale_positions.py
# because it already integrates with curated_whales.py
python3 scripts/collect_whale_data.py
```

**What it does:**
- Fetches positions for all whales in `curated_whales.py`
- Calculates win rates, P&L, volume
- Classifies by tier (whale, profitable, active)
- Stores in `trader_profiles` table
- Updates performance metrics

### Step 4: Calculate Flow Metrics (New Script - No Overlap)

```bash
# This is unique to Agent 04 pipeline
python3 scripts/calculate_flow_metrics.py --lookback 24
```

### Step 5: Generate Agent 04 Factors (New Script)

```bash
# Generate factor scores from collected data
python3 scripts/populate_agent04_factors.py
```

### Step 6: Start Continuous Collection

**Option A: Use my new wrapper script**
```bash
# Edit start_whale_tracking.py to use existing collection scripts
python3 scripts/start_whale_tracking.py
```

**Option B: Run existing scripts on schedule (cron)**
```bash
# Add to crontab:
0 */6 * * * cd /path/to/polytrader && python3 scripts/collect_whale_data.py
*/5 * * * * cd /path/to/polytrader && python3 scripts/calculate_flow_metrics.py
0 0 * * * cd /path/to/polytrader && python3 scripts/manage_leaderboards.py
```

---

## 🔧 Updated start_whale_tracking.py

Let me update the continuous service to use existing scripts:

```python
def collect_whale_positions(self):
    """Collect whale positions using EXISTING infrastructure."""
    try:
        logger.info("Starting whale position collection...")
        
        # USE EXISTING SCRIPT (better integration!)
        import subprocess
        result = subprocess.run(
            ["python3", "scripts/collect_whale_data.py"],
            capture_output=True,
            text=True
        )
        
        if result.returncode == 0:
            self.stats["whale_collections"] += 1
            logger.info("Whale collection complete")
        else:
            logger.error(f"Whale collection failed: {result.stderr}")
            self.stats["errors"] += 1
            
    except Exception as e:
        self.stats["errors"] += 1
        logger.error(f"Whale collection failed: {e}", exc_info=True)
```

---

## 📊 Complete Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│               Whale Address Management                       │
│  curated_whales.py (EXISTING) - Source of Truth             │
│  - KNOWN_WHALES: Manually curated                           │
│  - HIGH_PERFORMERS: API discovered                          │
│  - discover_whales_auto.py: Auto discovery                  │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  Data Collection                             │
│  collect_whale_data.py (EXISTING) - Better Integration      │
│  - Fetches from curated_whales.py                           │
│  - Uses DataClient.get_user_positions()                     │
│  - Stores in trader_profiles table                          │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  Performance Ranking                         │
│  performance_ranker.py (EXISTING) OR                        │
│  calculate_trader_performance.py (NEW - simpler)            │
│  - Daily performance snapshots                              │
│  - Multi-dimensional rankings                               │
│  - Composite scores                                         │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  Flow Analysis (NEW)                         │
│  calculate_flow_metrics.py                                  │
│  - 5-minute order flow                                      │
│  - Whale vs retail separation                               │
│  - Orderbook microstructure                                 │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  Factor Generation (NEW)                     │
│  populate_agent04_factors.py                                │
│  - smart_money_factor                                       │
│  - whale_activity_factor                                    │
│  - flow_imbalance_factor                                    │
│  - quality_factor                                           │
└─────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                  Agent 04 Strategies                         │
│  All 4 substrategies access factors and whale data          │
└─────────────────────────────────────────────────────────────┘
```

---

## 🎯 Action Items

### 1. Update Whale List (Priority: HIGH)
```python
# Edit: src/polytrader/analytics/factors/curated_whales.py
# Add 10-20 known whale addresses
```

**How to find whales:**
- Twitter: @Polymarket posts about large bets
- Reddit: r/Polymarket discussions
- News: "Trader bets $X on Y" articles
- Discord: Polymarket community channels
- On-chain: Large USDC transfers to Polymarket

### 2. Run Initial Collection
```bash
# Collect data for all curated whales
python3 scripts/collect_whale_data.py

# Or auto-discover from orderbook
python3 scripts/discover_whales_auto.py
```

### 3. Calculate Flow Metrics
```bash
# Backfill last 7 days
python3 scripts/calculate_flow_metrics.py --lookback 168
```

### 4. Generate Factors
```bash
python3 scripts/populate_agent04_factors.py
```

### 5. Test Agent 04
```bash
python3 scripts/test_agent04_with_real_data.py
```

---

## 💡 Key Insights

### What Works Well:
1. ✅ **Existing whale infrastructure is mature** - Use it!
2. ✅ **New flow metrics and factors are unique** - Keep them!
3. ✅ **Database schema is compatible** - Both systems work together

### Integration Points:
- **Whale addresses:** Use `curated_whales.py` as source of truth
- **Collection:** Use existing `collect_whale_data.py`
- **Performance:** Either system works (existing is more comprehensive)
- **Flow metrics:** New - no overlap
- **Factors:** New - no overlap

### What to Do:
1. Add whales to `curated_whales.py` (manually or via discovery)
2. Use existing `collect_whale_data.py` for whale profiling
3. Use new `calculate_flow_metrics.py` for order flow
4. Use new `populate_agent04_factors.py` for factor generation
5. Optionally use new `start_whale_tracking.py` as continuous wrapper

---

## 📝 Summary

**The good news:** You already have most of the whale tracking infrastructure!

**What I added:**
- Flow metrics calculator (unique to Agent 04)
- Factor score generator (unique to Agent 04)
- Simplified wrapper scripts (optional)
- Additional database tables for snapshots

**Best approach:**
1. **Use existing whale tracking** (`collect_whale_data.py`, `curated_whales.py`)
2. **Use new flow analysis** (`calculate_flow_metrics.py`)
3. **Use new factor generation** (`populate_agent04_factors.py`)
4. **Expand whale list** in `curated_whales.py` (10-20 addresses minimum)

**Status:** ✅ Integration path clear, ready to collect data once whales are added!

---

*See existing scripts for reference implementations*
