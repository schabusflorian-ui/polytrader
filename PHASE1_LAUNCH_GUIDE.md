# Phase 1: Live Data Test + Paper Trading Launch Guide

## 🎯 Overview

Phase 1 validates your alternative data quality system and full trading integration with real data.

**Phase 1A: Live Data Collection** (1 hour)
- Collects alternative data with quality filtering
- Monitors entity disambiguation in action
- Validates cross-validation logic

**Phase 1B: Paper Trading** (2 hours)
- Generates quality-filtered signals
- Executes with Kelly sizing
- Tracks expert metrics (CLV, calibration)

---

## ✅ Pre-Flight Checklist

### 1. Database Ready
```bash
# Verify credibility columns exist
python3 -c "
from sqlalchemy import text
from polytrader.data.storage import get_database
db = get_database()
with db.session() as session:
    result = session.execute(text(\"SELECT column_name FROM information_schema.columns WHERE table_name = 'news_events' AND column_name = 'credibility_score'\")).fetchone()
    print('✅ news_events.credibility_score' if result else '❌ Migration needed')
    
    result = session.execute(text(\"SELECT column_name FROM information_schema.columns WHERE table_name = 'social_sentiment' AND column_name = 'author_credibility_score'\")).fetchone()
    print('✅ social_sentiment.author_credibility_score' if result else '❌ Migration needed')
"
```

**Expected Output:**
```
✅ news_events.credibility_score
✅ social_sentiment.author_credibility_score
```

### 2. Configuration Set
```bash
# Check quality thresholds (should be in .env or use defaults)
python3 -c "
from polytrader.core.config import get_settings
s = get_settings()
print(f'Min News Credibility: {s.alt_data_min_news_credibility}')
print(f'Min Social Credibility: {s.alt_data_min_social_credibility}')
print(f'Min Engagement: {s.alt_data_min_engagement}')
print(f'Require Cross-Validation: {s.alt_data_require_cross_validation}')
print(f'Min Sources: {s.alt_data_min_sources}')
"
```

**Expected Output:**
```
Min News Credibility: 0.5
Min Social Credibility: 0.3
Min Engagement: 10.0
Require Cross-Validation: True
Min Sources: 2
```

### 3. API Keys (Optional for Phase 1)
If you want to test news/social collection:
```bash
# Add to .env (optional)
NEWS_API_KEY=your_key_here
REDDIT_CLIENT_ID=your_id_here
REDDIT_CLIENT_SECRET=your_secret_here
```

**Note:** Phase 1 can run without API keys - it will use existing market data and simulate collection.

---

## 🚀 Launch Phase 1A: Live Data Test

### Quick Start (10-minute test run)
```bash
cd /Users/florianschabus/polytrader

# Test run for 10 minutes with 1-minute updates
python3 scripts/phase1_live_test.py \
  --duration-minutes 10 \
  --update-interval-minutes 1
```

### Full Run (60-minute production test)
```bash
cd /Users/florianschabus/polytrader

# Production run for 1 hour with 2-minute updates
python3 scripts/phase1_live_test.py
```

### What You'll See

**Iteration Output:**
```
================================================================================
  Quality Report - Iteration 5
================================================================================

⏱️  Runtime: 10.0 minutes
🔄  Update: 2026-01-19 15:30:00 UTC

📰 NEWS QUALITY DISTRIBUTION
--------------------------------------------------------------------------------
   Total Articles: 47 (Last hour: 12)
   Avg Credibility: 0.683
   • Tier 1 (≥0.9):    8 ( 17.0%) ✅ Reuters, Bloomberg
   • Tier 2 (≥0.7):   15 ( 31.9%) ✅ NYTimes, Guardian
   • Tier 3 (≥0.5):   12 ( 25.5%) ⚠️  MarketWatch
   • Tier 4 (<0.5):   12 ( 25.5%) ❌ Filtered

   Qualified for signals: 35 (74.5%)

💬 SOCIAL SENTIMENT QUALITY
--------------------------------------------------------------------------------
   Total Posts: 234 (Last hour: 45)
   Avg Credibility: 0.562
   • High Cred (≥0.8):     23 (  9.8%) ✅
   • Medium Cred (≥0.5):  105 ( 44.9%) ✅
   • Low Cred (≥0.3):      78 ( 33.3%) ⚠️
   • Very Low (<0.3):      28 ( 12.0%) ❌ Filtered

   Above engagement threshold (≥10): 156 (66.7%)

🔗 CROSS-VALIDATION STATUS
--------------------------------------------------------------------------------
   Markets with validated data: 8
   (≥2 qualified news + ≥5 qualified social)
   ✅ Quality gates working - 8 markets ready for signals

⏰ Time remaining: 50.0 minutes
💤 Next update in 2 minutes...
```

### Success Criteria for Phase 1A

✅ **Entity Disambiguation Working:**
- Tier 4 (low credibility) should be 20-40% of news
- This represents filtered false positives

✅ **Source Credibility Scoring:**
- Avg news credibility should be 0.6-0.8
- Avg social credibility should be 0.4-0.6

✅ **Cross-Validation:**
- At least 3-5 markets with validated data after 30 minutes
- Number should grow over time

✅ **Quality Filtering:**
- 60-80% of news articles qualified (Tier 1-3)
- 60-70% of social posts above engagement threshold

---

## 🎯 Launch Phase 1B: Paper Trading

### Prerequisites
- Phase 1A has run for at least 30 minutes (some data collected)
- Or existing market data in database

### Quick Start (30-minute test)
```bash
cd /Users/florianschabus/polytrader

# Test run for 30 minutes with 2-minute updates
python3 -c "
import asyncio
from decimal import Decimal
from phase2_paper_trader import Phase2PaperTrader

async def main():
    trader = Phase2PaperTrader(starting_balance=Decimal('10000'))
    await trader.run_phase2(duration_minutes=30, update_interval_minutes=2)

asyncio.run(main())
"
```

### Full Run (2-hour production test)
```bash
cd /Users/florianschabus/polytrader

# Production run for 2 hours with 5-minute updates
python3 scripts/phase2_paper_trading.py
```

### What You'll See

**Iteration Output:**
```
================================================================================
  Paper Trading Report - Iteration 12
================================================================================

⏱️  Runtime: 60.0 minutes
💰  Balance: $10,000.00
🔄  Update: 2026-01-19 16:30:00 UTC

📊 SIGNALS GENERATED THIS ITERATION
--------------------------------------------------------------------------------
   • alternative_data      :   3 signals
   • trend                 :   5 signals

   Total this iteration: 8
   Total cumulative: 47

💼 PORTFOLIO STATUS
--------------------------------------------------------------------------------
   Active Positions: 12
   Total Exposure: $2,456.78
   Avg P&L: +2.34%

   Orders Placed: 47
   Positions Opened: 35

🎯 EXPERT METRICS (24h)
--------------------------------------------------------------------------------
   CLV Tracking:
      • Total Bets: 47
      • Avg CLV: +0.0023 (+0.23%)
      • Positive CLV: 28/47 (59.6%)
      ✅ Beating closing line!

   Calibration:
      • Total Predictions: 47
      • Avg Brier Score: 0.1834 (lower is better, perfect = 0)
      • Avg Log Score: -0.4521
      ✅ Well-calibrated predictions!

⏰ Time remaining: 60.0 minutes
💤 Next update in 5 minutes...
```

### Success Criteria for Phase 1B

✅ **Signal Generation:**
- Alternative data signals generated (quality-filtered)
- Mix of signal types (trend, momentum, alternative)
- Signals only for cross-validated markets

✅ **Expert Metrics Working:**
- CLV tracked for all bets
- Positive CLV rate > 50% (indicates edge)
- Brier score < 0.25 (good calibration)

✅ **Risk Controls:**
- No position > 2% of balance
- Kelly sizing applied
- Portfolio exposure managed

✅ **Integration Validated:**
- Signals → Kelly sizing → Execution → Tracking
- No errors in the pipeline
- Metrics updating correctly

---

## 📊 Monitoring During Phase 1

### Terminal 1: Run Phase 1A
```bash
python3 scripts/phase1_live_test.py
```

### Terminal 2: Watch Database (Optional)
```bash
# Watch quality metrics update in real-time
watch -n 60 'psql postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader -c "
SELECT 
    COUNT(*) as total_news,
    AVG(credibility_score) as avg_cred,
    SUM(CASE WHEN credibility_score >= 0.5 THEN 1 ELSE 0 END) as qualified
FROM news_events
WHERE collected_at > NOW() - INTERVAL '\''1 hour'\''
"'
```

### Terminal 3: Watch Logs (Optional)
```bash
# Follow structured logs
tail -f logs/polytrader.log | grep -E "entity_filtered|cross_validated|signal_generated"
```

---

## 🛠️ Troubleshooting

### Issue: No signals generated
**Check:**
```bash
python3 -c "
from polytrader.data.storage import get_database
from polytrader.data.repositories import MarketRepository

db = get_database()
with db.session() as session:
    repo = MarketRepository(session)
    markets = repo.list_open(limit=10)
    print(f'Open markets: {len(markets)}')
    for m in markets[:5]:
        print(f'  - {m.question[:50]}')
"
```

**Solution:** Need open markets in database. Run market discovery first.

### Issue: All signals rejected
**Check quality thresholds:**
```python
from polytrader.core.config import get_settings
s = get_settings()
# Try lowering thresholds for testing
s.alt_data_min_signal_confidence = 0.4  # Down from 0.6
s.alt_data_require_cross_validation = False  # Temporarily disable
```

### Issue: Database connection errors
**Check connection:**
```bash
psql postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader -c "SELECT 1"
```

---

## 🎉 Phase 1 Complete!

### What You've Validated

✅ **Alternative Data Quality System**
- Entity disambiguation prevents false positives
- Source credibility scoring works
- Cross-validation requires multiple sources
- Quality filtering rejects low-signal data

✅ **Expert Metrics Integration**
- Kelly sizing with correlation adjustment
- CLV tracking on every bet
- Calibration monitoring on predictions
- Automated metric updates

✅ **Full Trading Pipeline**
- Data collection → Quality filtering
- Signal generation → Risk controls
- Order execution → Performance tracking
- Everything integrated end-to-end

### Next Steps

**Option 1: Deploy Live (Recommended after validation)**
```bash
# Start continuous data collection
python3 -m polytrader.data.intelligence.collector --daemon

# Start live trading (small positions)
python3 -m polytrader.cli live-trade \
  --enable-expert-metrics \
  --enable-alternative-data \
  --max-position-size 100
```

**Option 2: Extended Testing**
- Run Phase 1 for 24 hours
- Collect more historical data
- Fine-tune quality thresholds
- Optimize signal parameters

**Option 3: Build Dashboard**
- Visualize quality metrics
- Monitor CLV in real-time
- Track calibration curves
- Display arbitrage opportunities

---

## 📝 Notes

- **Phase 1A Duration:** 1 hour is minimum, 2-3 hours is better for more data
- **Phase 1B Duration:** 2 hours is recommended for meaningful statistics
- **Interruption:** You can Ctrl+C and restart anytime - data persists
- **Performance:** Expect 5-20 signals per hour depending on market activity
- **CLV:** Positive CLV confirms edge - this is the key metric
- **Calibration:** Brier < 0.25 is good, < 0.15 is excellent

---

## 🚨 Emergency Stop

If anything goes wrong:

```bash
# Stop all Python processes
pkill -f "phase1_live_test"
pkill -f "phase2_paper_trading"

# Check database is still accessible
psql $DATABASE_URL -c "SELECT COUNT(*) FROM markets"

# Review logs
tail -100 logs/polytrader.log
```

All Phase 1 operations are **read-only on live data** and **paper trading only** - no real money at risk!

---

**Ready to launch? Start with Phase 1A!** 🚀
