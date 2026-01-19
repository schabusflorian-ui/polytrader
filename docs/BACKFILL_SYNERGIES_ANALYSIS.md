# Backfill & Data Collection Synergies Analysis

## 🎯 Executive Summary

**Major Finding:** You have **3 separate data collection processes** that can be unified for massive efficiency gains:

1. **Historical OHLCV Backfill** (`scripts/backfill_historical.py`) - Fetches price history
2. **Live Data Collection** (`trades_collection`, `market_discovery`) - Real-time updates
3. **Factor Analysis Backfill** (Agent 14) - Calculates factors for all markets

**Problem:** These run independently, causing:
- ❌ Redundant API calls (same price data fetched multiple times)
- ❌ Wasted computation (recalculating factors unnecessarily)
- ❌ Storage inefficiency (duplicate data)
- ❌ Slow backtest/analysis startup

**Solution:** **Unified Batch Processing Pipeline** with intelligent caching

---

## 📊 Current System Architecture

### Process 1: Historical OHLCV Backfill
**File:** `scripts/backfill_historical.py`  
**Purpose:** Backfill OHLCV bars from CLOB API  
**Data Fetched:** Price history per outcome, per timeframe  
**Frequency:** Manual/one-time  
**Storage:** `ohlcv_bars` table

**Current Flow:**
```
User runs script
  ↓
For each market:
  ↓
  Fetch historical prices (API call)
  ↓
  Store in ohlcv_bars
```

### Process 2: Live Data Collection
**Files:** Trading orchestrator background tasks  
**Purpose:** Keep market data fresh  
**Data Fetched:** Markets, trades, orderbook snapshots  
**Frequency:** Continuous (every 5-30 minutes)  
**Storage:** `markets`, `trades`, `orderbook_snapshots`

**Current Flow:**
```
Trading loop runs
  ↓
Every 30 min: Discover markets
  ↓
Every 5 min: Collect trades
  ↓
Store in database
```

### Process 3: Factor Calculation
**File:** `src/polytrader/analytics/factors/factor_calculator.py`  
**Purpose:** Calculate market factors for portfolio analysis  
**Data Required:** Price history (from ohlcv_bars), market metadata  
**Frequency:** On-demand or scheduled  
**Storage:** `market_factor_scores` table

**Current Flow:**
```
FactorCalculator.calculate_all_factors()
  ↓
For each market:
  ↓
  Query price history (database query)
  ↓
  Calculate momentum, volatility, etc.
  ↓
  Store in market_factor_scores
```

---

## 🔍 Identified Synergies

### Synergy 1: **Shared Price History** ⭐⭐⭐ HIGH IMPACT

**Problem:**
- Historical backfill fetches price data from API
- Factor calculator queries same price data from database
- Live collection updates price data

**Opportunity:**
- **Factor calculation can piggyback on historical backfill**
- Run factor calculation IMMEDIATELY after backfilling each market
- Eliminates need for separate factor backfill pass

**Impact:**
- ⚡ 50% reduction in total processing time
- 💾 No redundant database queries
- 🔄 Factors always stay in sync with price data

**Implementation:**
```python
# In backfill_market() after storing bars:

def backfill_market_with_factors(market_id, timeframe, start_date, end_date):
    # 1. Backfill OHLCV (existing logic)
    ohlcv_results = backfill_market(market_id, timeframe, start_date, end_date)
    
    # 2. IMMEDIATELY calculate factors using fresh data
    if sum(ohlcv_results.values()) > 0:  # Only if we got data
        factor_calculator = FactorCalculator(session)
        factors = await factor_calculator.calculate_factors(
            market, 
            outcome_id, 
            reference_date=end_date
        )
        await factor_calculator.store_factors({market_id: factors}, end_date)
    
    return ohlcv_results
```

---

### Synergy 2: **Batch Processing Efficiency** ⭐⭐⭐ HIGH IMPACT

**Problem:**
- `backfill_all_markets()` processes markets one-by-one
- `FactorCalculator.calculate_all_factors()` also processes one-by-one
- Each has its own session management and rate limiting

**Opportunity:**
- **Single unified batch process**
- Process all markets in one pass: Backfill → Calculate Factors → Store
- Share database session and API rate limiter

**Impact:**
- ⚡ 30-40% reduction in wall-clock time
- 💰 Fewer database connections
- 🔧 Simpler orchestration

**Implementation:**
```python
async def unified_backfill_and_analysis(
    start_date: datetime,
    end_date: datetime,
    market_ids: Optional[List[str]] = None,
):
    """
    Unified pipeline: Backfill → Factor Calculation → Storage
    """
    backfill_service = BackfillService()
    
    # Get markets to process
    if market_ids is None:
        with database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=10000)
    
    total_bars = 0
    total_factors = 0
    
    for i, market in enumerate(markets):
        print(f"[{i+1}/{len(markets)}] Processing {market.id}...")
        
        # Step 1: Backfill OHLCV
        ohlcv_results = backfill_service.backfill_market_all_outcomes(
            market.id, Timeframe.HOUR_1, start_date, end_date
        )
        total_bars += sum(ohlcv_results.values())
        
        # Step 2: Calculate factors (if we got data)
        if sum(ohlcv_results.values()) > 0:
            async with database.session() as session:
                factor_calc = FactorCalculator(session)
                factors = await factor_calc.calculate_factors(
                    market, 
                    market.outcomes[0].id,
                    reference_date=end_date
                )
                await factor_calc.store_factors(
                    {market.id: factors},
                    end_date
                )
                total_factors += 1
        
        # Rate limiting
        await asyncio.sleep(0.5)
    
    return {
        "bars_backfilled": total_bars,
        "factors_calculated": total_factors
    }
```

---

### Synergy 3: **Incremental Updates** ⭐⭐ MEDIUM IMPACT

**Problem:**
- Historical backfill is all-or-nothing
- Factor calculation recalculates from scratch
- No intelligence about what's already been processed

**Opportunity:**
- **Incremental/delta updates**
- Only backfill NEW data since last run
- Only recalculate factors for markets with new data

**Impact:**
- ⚡ 90% reduction in repeated backfills
- 💾 Less storage churn
- 🔄 Faster daily updates

**Implementation:**
```python
def incremental_backfill_and_factors(lookback_days: int = 7):
    """
    Only backfill/calculate for:
    1. New markets (not in database)
    2. Markets with stale data (> lookback_days old)
    3. Markets with recent trading activity
    """
    with database.session() as session:
        # Find markets needing updates
        stale_markets = session.execute(text("""
            SELECT m.id, m.question, 
                   MAX(o.timestamp) as last_bar_time
            FROM markets m
            LEFT JOIN ohlcv_bars o ON m.id = o.market_id
            WHERE m.status = 'open'
              AND (o.timestamp IS NULL 
                   OR o.timestamp < NOW() - INTERVAL :days DAY)
            GROUP BY m.id
        """), {"days": lookback_days}).fetchall()
        
        print(f"Found {len(stale_markets)} markets needing updates")
        
        # Process only stale markets
        for market_id, question, last_bar_time in stale_markets:
            start_date = last_bar_time or (datetime.utcnow() - timedelta(days=30))
            end_date = datetime.utcnow()
            
            # Backfill + Calculate factors
            unified_process_market(market_id, start_date, end_date)
```

---

### Synergy 4: **Live Collection Integration** ⭐ LOW-MEDIUM IMPACT

**Problem:**
- Live collection runs independently
- Doesn't trigger factor recalculation
- Factors become stale between manual runs

**Opportunity:**
- **Trigger factor updates on live data collection**
- When new OHLCV bars collected → auto-recalculate factors
- Keep factors always fresh

**Impact:**
- 🔄 Real-time factor updates
- 📊 Better signal quality
- 🎯 No manual intervention needed

**Implementation:**
```python
# In trading orchestrator's data collection task:

async def _collect_ohlcv_task(self):
    """Collect OHLCV and update factors."""
    # Existing OHLCV collection
    new_bars = await self.ohlcv_collector.collect_all()
    
    # NEW: Trigger factor updates for markets with new data
    if new_bars:
        markets_updated = set(bar.market_id for bar in new_bars)
        
        async with self.database.session() as session:
            factor_calc = FactorCalculator(session)
            for market_id in markets_updated:
                market = await market_repo.get(market_id)
                factors = await factor_calc.calculate_factors(
                    market,
                    market.outcomes[0].id,
                    reference_date=datetime.utcnow()
                )
                await factor_calc.store_factors(
                    {market_id: factors},
                    datetime.utcnow()
                )
```

---

## 🚀 Recommended Implementation Plan

### Phase 1: Quick Win - Unified Backfill Script (2-3 hours)

**Goal:** Single command to backfill OHLCV + Calculate Factors

**Deliverable:**
```bash
python scripts/unified_backfill.py --days 30 --all
```

**What it does:**
1. Backfills historical OHLCV for all markets
2. Immediately calculates factors for each market
3. Stores both in single transaction
4. Shows progress: "Market 50/459: 1,234 bars backfilled, 12 factors calculated"

**Code Location:** Create `scripts/unified_backfill.py`

---

### Phase 2: Incremental Updates (3-4 hours)

**Goal:** Smart delta updates instead of full reprocessing

**Deliverable:**
```bash
python scripts/unified_backfill.py --incremental --days 7
```

**What it does:**
1. Queries database for markets with stale data
2. Only processes markets needing updates
3. Skips markets with fresh data
4. ~90% faster for daily runs

**Code Changes:** Add `--incremental` flag to unified script

---

### Phase 3: Live Integration (4-6 hours)

**Goal:** Auto-update factors when new data arrives

**Deliverable:** Background task in trading orchestrator

**What it does:**
1. Monitors OHLCV collection
2. Auto-triggers factor updates for changed markets
3. Logs: "factors_updated_realtime" events
4. No manual intervention needed

**Code Changes:** Modify `TradingOrchestrator` tasks

---

## 📈 Expected Impact (Quantified)

### Before Optimization (Current State)
```
Historical Backfill (459 markets, 30 days):
  - OHLCV: ~4 hours (API rate limits)
  
Factor Backfill (459 markets):
  - Factor calculation: ~2 hours (database queries)

Total: ~6 hours for complete backfill
```

### After Phase 1 (Unified)
```
Unified Backfill (459 markets, 30 days):
  - OHLCV + Factors: ~4.5 hours (50% saved on factor calc)
  
Total: ~4.5 hours (25% faster)
```

### After Phase 2 (Incremental)
```
Daily Update (assuming 50 markets have new data):
  - Incremental update: ~30 minutes
  
Total: ~30 minutes (90% faster for daily runs)
```

### After Phase 3 (Live Integration)
```
Real-time:
  - Factors updated automatically
  - No manual intervention
  
Total: 0 minutes (fully automated)
```

---

## 🔧 Quick Start - Phase 1 Implementation

Here's the skeleton for `scripts/unified_backfill.py`:

```python
#!/usr/bin/env python3
"""
Unified backfill: OHLCV + Factor Analysis in single pass.

This eliminates redundant processing by calculating factors immediately
after backfilling price data for each market.

Usage:
    # Backfill all markets (last 30 days)
    python scripts/unified_backfill.py --all --days 30
    
    # Backfill specific market
    python scripts/unified_backfill.py --market-id 506865 --days 30
    
    # Incremental update (only stale markets)
    python scripts/unified_backfill.py --incremental --days 7
"""

import argparse
import asyncio
from datetime import datetime, timedelta

from polytrader.analytics.factors.factor_calculator import FactorCalculator
from polytrader.data.ingestion import BackfillService
from polytrader.data.storage import get_database, MarketRepository
from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.types import Timeframe

setup_logging()
logger = get_logger(__name__)


async def unified_backfill_market(
    market,
    start_date: datetime,
    end_date: datetime,
    backfill_service: BackfillService,
) -> dict:
    """
    Backfill OHLCV + calculate factors for single market.
    
    Returns:
        dict with 'bars', 'factors', 'success'
    """
    market_id = market.id
    result = {"bars": 0, "factors": False, "success": False}
    
    try:
        # Step 1: Backfill OHLCV
        ohlcv_results = backfill_service.backfill_market_all_outcomes(
            market_id=market_id,
            timeframe=Timeframe.HOUR_1,
            start_date=start_date,
            end_date=end_date,
            rate_limit_delay=0.5
        )
        
        total_bars = sum(ohlcv_results.values())
        result["bars"] = total_bars
        
        # Step 2: Calculate factors (only if we got data)
        if total_bars > 0:
            database = get_database()
            async with database.session() as session:
                factor_calc = FactorCalculator(session)
                
                # Get first outcome
                outcome_id = market.outcomes[0].id if market.outcomes else None
                
                if outcome_id:
                    factors = await factor_calc.calculate_factors(
                        market=market,
                        outcome_id=outcome_id,
                        reference_date=end_date
                    )
                    
                    await factor_calc.store_factors(
                        factors_dict={market_id: factors},
                        score_date=end_date
                    )
                    
                    result["factors"] = True
        
        result["success"] = True
        
    except Exception as e:
        logger.error("unified_backfill_failed", market_id=market_id, error=str(e))
        result["success"] = False
    
    return result


async def unified_backfill_all(
    start_date: datetime,
    end_date: datetime,
    incremental: bool = False,
    limit: int = None,
):
    """
    Unified backfill for all markets.
    """
    database = get_database()
    backfill_service = BackfillService()
    
    # Get markets to process
    with database.session() as session:
        market_repo = MarketRepository(session)
        
        if incremental:
            # Get only markets with stale data
            # TODO: Implement stale detection query
            markets = market_repo.list_open(limit=limit or 10000)
        else:
            # Get all open markets
            markets = market_repo.list_open(limit=limit or 10000)
    
    total_markets = len(markets)
    total_bars = 0
    total_factors = 0
    successful = 0
    failed = 0
    
    print(f"\n{'='*70}")
    print(f"UNIFIED BACKFILL: OHLCV + FACTORS")
    print(f"{'='*70}")
    print(f"Markets: {total_markets}")
    print(f"Date Range: {start_date.date()} to {end_date.date()}")
    print(f"Mode: {'Incremental' if incremental else 'Full'}")
    print(f"{'='*70}\n")
    
    for i, market in enumerate(markets, 1):
        question = market.question[:50] if market.question else "N/A"
        print(f"[{i}/{total_markets}] {market.id} - {question}...")
        
        result = await unified_backfill_market(
            market=market,
            start_date=start_date,
            end_date=end_date,
            backfill_service=backfill_service
        )
        
        if result["success"]:
            total_bars += result["bars"]
            if result["factors"]:
                total_factors += 1
            successful += 1
            
            print(f"  ✓ {result['bars']} bars, factors={'✓' if result['factors'] else '✗'}")
        else:
            failed += 1
            print(f"  ✗ Failed")
        
        # Progress update every 10 markets
        if i % 10 == 0:
            print(f"\n  Progress: {i}/{total_markets} ({successful} ✓, {failed} ✗)")
            print(f"  Total: {total_bars} bars, {total_factors} factors\n")
    
    backfill_service.close()
    
    print(f"\n{'='*70}")
    print("UNIFIED BACKFILL SUMMARY")
    print(f"{'='*70}")
    print(f"Markets Processed: {total_markets}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"Total Bars: {total_bars}")
    print(f"Total Factors: {total_factors}")
    print(f"{'='*70}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Unified backfill: OHLCV + Factor Analysis"
    )
    parser.add_argument("--market-id", type=str, help="Specific market ID")
    parser.add_argument("--all", action="store_true", help="Process all markets")
    parser.add_argument("--days", type=int, default=30, help="Days to backfill")
    parser.add_argument("--incremental", action="store_true", help="Only update stale markets")
    parser.add_argument("--limit", type=int, help="Max markets to process")
    
    args = parser.parse_args()
    
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=args.days)
    
    if args.market_id:
        # TODO: Single market backfill
        print("Single market backfill not yet implemented")
    else:
        # Backfill all
        asyncio.run(unified_backfill_all(
            start_date=start_date,
            end_date=end_date,
            incremental=args.incremental,
            limit=args.limit
        ))


if __name__ == "__main__":
    main()
```

---

## ✅ Action Items

### Immediate (Today)
1. **Review this analysis** with team
2. **Decide on Phase 1 priority** (recommended: HIGH)
3. **Estimate effort** for Phase 1 (recommended: 2-3 hours)

### Short-term (This Week)
1. **Implement Phase 1**: Unified backfill script
2. **Test on 10-20 markets** to validate performance gains
3. **Run full backfill** (459 markets) and measure time savings

### Medium-term (Next Week)
1. **Implement Phase 2**: Incremental updates
2. **Schedule daily incremental runs** (cron job)
3. **Monitor factor freshness** in logs

### Long-term (Optional)
1. **Implement Phase 3**: Live integration
2. **Add factor monitoring** to dashboard
3. **Build alerting** for stale factors

---

## 🎯 Summary

**The Big Picture:**
- You have 3 separate data processes that can be unified
- **Unified approach saves 25-50% processing time**
- **Incremental updates save 90% on daily runs**
- **Live integration eliminates manual work entirely**

**Recommended Next Step:**
Implement Phase 1 (unified backfill script) as proof-of-concept. If successful, proceed to Phase 2 and 3.

**ROI:**
- Effort: 2-3 hours (Phase 1)
- Benefit: 25% time savings + cleaner codebase
- Risk: Low (doesn't break existing code)

**Decision:** Implement Phase 1 now? ✅ Recommended
