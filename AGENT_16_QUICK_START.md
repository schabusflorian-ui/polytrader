# Agent 16: Alternative Data - Quick Start Guide

## 🚀 Get Started in 5 Minutes

The Alternative Data Engineering system is fully implemented and ready to deploy. Follow these steps:

### Step 1: Run Setup Script

```bash
cd /Users/florianschabus/polytrader
./scripts/setup_alternative_data.sh
```

This will:
- ✅ Install Python dependencies (transformers, torch, spacy, etc.)
- ✅ Download spaCy language model
- ✅ Apply database migrations (025 & 026)
- ✅ Verify tables were created
- ✅ Run basic tests

### Step 2: Configure API Keys (Optional but Recommended)

Edit your `.env` file and add:

```bash
# Alternative Data Configuration
ENABLE_NEWS_FEEDS=true
NEWS_API_KEY=your_newsapi_key_here          # Get from https://newsapi.org (100 requests/day free)

ENABLE_SOCIAL_SENTIMENT=true
REDDIT_CLIENT_ID=your_reddit_client_id      # Get from https://reddit.com/prefs/apps
REDDIT_CLIENT_SECRET=your_reddit_secret

ENABLE_CROSS_PLATFORM=true
ARBITRAGE_ALERT_THRESHOLD=0.05              # 5% minimum for arbitrage alerts

# Optional settings
NEWS_UPDATE_INTERVAL_MINUTES=30
SENTIMENT_UPDATE_INTERVAL_MINUTES=60
CROSS_PLATFORM_UPDATE_INTERVAL_MINUTES=5
SENTIMENT_MIN_CONFIDENCE=0.5
```

### Step 3: Test the System

```bash
# Test without API keys (validates core functionality)
python3 scripts/test_alternative_data.py
```

Expected output:
```
TEST 1: Sentiment Analysis                    ✓
TEST 2: Market Matching                       ✓
TEST 3: Cross-Platform Matching & Arbitrage   ✓
TEST 4: Integrated Pipeline                   ✓
```

### Step 4: Start Collection

The alternative data will collect automatically when the Intelligence Collector runs:

```python
from polytrader.data.intelligence.collector import IntelligenceCollector

collector = IntelligenceCollector()
await collector.collect_all()  # Includes alternative data if enabled
```

Or integrate with your existing collection loop:

```python
# In your main collection loop
if settings.enable_news_feeds or settings.enable_social_sentiment or settings.enable_cross_platform:
    alt_data_stats = await collector._collect_alternative_data(markets)
    logger.info("alternative_data_collected", **alt_data_stats)
```

### Step 5: Monitor Collection

```bash
# View real-time metrics
python3 scripts/monitor_alternative_data.py
```

This displays:
- 📰 News collection stats (articles, markets covered, breaking news)
- 💬 Social sentiment stats (posts, engagement, influential users)
- 🔄 Cross-platform stats (matched markets, arbitrage opportunities)
- 🔥 Trending markets (by mention count)

---

## 📊 What Was Implemented

### Core Features
- ✅ **Sentiment Analysis**: DistilBERT + financial lexicon + emoji detection
- ✅ **News Collection**: NewsAPI + RSS feeds (Google News, Yahoo Finance)
- ✅ **Reddit Sentiment**: PRAW integration with WSB-style features (🚀, DD, YOLO)
- ✅ **Market Matching**: Keyword + entity extraction + semantic embeddings
- ✅ **Cross-Platform**: Kalshi integration with arbitrage detection
- ✅ **Database**: 4 new tables + 4 materialized views
- ✅ **Integration**: Fully integrated with IntelligenceCollector
- ✅ **Tests**: Unit + integration tests included

### Database Tables Created
1. `news_events` - News articles with sentiment
2. `social_sentiment` - Reddit/Twitter posts with engagement
3. `cross_platform_markets` - Market matching across platforms
4. `cross_platform_prices` - Cross-platform price tracking (hypertable)

### Materialized Views
1. `sentiment_summary` - Aggregated sentiment by market/hour
2. `news_impact_summary` - News impact by market/source
3. `trending_markets` - Markets with high mention velocity
4. `arbitrage_opportunities` - Cross-platform arbitrage (>5% differential)

---

## 🔍 Quick Validation Queries

```sql
-- Check news collection
SELECT COUNT(*), MAX(collected_at) FROM news_events;

-- Check sentiment collection
SELECT source, COUNT(*) FROM social_sentiment GROUP BY source;

-- Check cross-platform matches
SELECT platform, COUNT(*) FROM cross_platform_markets GROUP BY platform;

-- View trending markets
SELECT * FROM trending_markets LIMIT 10;

-- View arbitrage opportunities
SELECT * FROM arbitrage_opportunities LIMIT 10;
```

---

## 📈 Success Metrics

### News Collection
- **Target**: >100 articles/day
- **Latency**: <5 minutes from publication
- **Coverage**: >80% of top 50 markets
- **Breaking News**: <2 minutes detection

### Social Sentiment
- **Target**: >50 posts/day
- **Latency**: <10 minutes from post
- **Coverage**: Top 20 markets
- **Accuracy**: >75% sentiment accuracy

### Cross-Platform
- **Target**: >30 matched markets
- **Update**: Every 60 seconds
- **Arbitrage**: >3 opportunities/week
- **Match Accuracy**: >70% precision

---

## 🛠️ Troubleshooting

### No Data Collected?

**Check 1: Feature flags enabled?**
```bash
grep -E "ENABLE_NEWS|ENABLE_SOCIAL|ENABLE_CROSS" .env
```

**Check 2: API keys configured?**
```bash
grep -E "NEWS_API_KEY|REDDIT_CLIENT" .env
```

**Check 3: IntelligenceCollector running?**
```python
# Make sure your collection loop includes alternative data
collector = IntelligenceCollector()
await collector.collect_all()
```

### Sentiment Analysis Errors?

**Download spaCy model:**
```bash
python3 -m spacy download en_core_web_sm
```

**Check transformers installation:**
```bash
pip install transformers torch --upgrade
```

### Database Errors?

**Verify migrations applied:**
```sql
SELECT table_name FROM information_schema.tables 
WHERE table_name IN ('news_events', 'social_sentiment');
```

**Re-apply if needed:**
```bash
psql $DATABASE_URL -f migrations/025_add_alternative_data_tables.sql
psql $DATABASE_URL -f migrations/026_add_cross_platform_tables.sql
```

---

## 📚 Documentation

- **Full Implementation**: `docs/ALTERNATIVE_DATA_IMPLEMENTATION_COMPLETE.md`
- **Validation Guide**: `docs/ALTERNATIVE_DATA_VALIDATION.md`
- **Status Report**: `AGENT_16_IMPLEMENTATION_STATUS.txt`
- **Implementation Plan**: `alternative_data_implementation_plan.md`

---

## 🎯 Next Steps

### Immediate (Today)
1. ✅ Run setup script
2. ✅ Configure API keys
3. ✅ Run test script
4. ✅ Start collection
5. ✅ Monitor metrics

### Short-Term (This Week)
1. Fine-tune sentiment model on Polymarket data
2. Optimize collection intervals based on usage
3. Add more news sources (RSS feeds)
4. Build trading signals from alternative data

### Long-Term (This Month)
1. Add Twitter/X integration (when API available)
2. Add Discord and Telegram monitoring
3. Integrate Manifold Markets and PredictIt
4. Build sentiment dashboard in frontend
5. Implement auto-trading on arbitrage opportunities

---

## 🆘 Need Help?

**Test not passing?**
- Most tests work without API keys
- Transformer model downloads on first run (takes 1-2 minutes)
- Check logs for detailed error messages

**Low collection rates?**
- Verify API rate limits not exceeded
- Check network connectivity
- Increase collection intervals if rate-limited

**Questions or issues?**
- Review documentation in `docs/`
- Check implementation status in `AGENT_16_IMPLEMENTATION_STATUS.txt`
- Review validation guide for SQL queries

---

## ✅ Checklist

- [ ] Dependencies installed (`./scripts/setup_alternative_data.sh`)
- [ ] Migrations applied (tables created)
- [ ] Tests passing (`python3 scripts/test_alternative_data.py`)
- [ ] API keys configured in `.env`
- [ ] Features enabled (ENABLE_NEWS_FEEDS, etc.)
- [ ] Collection running (IntelligenceCollector)
- [ ] Monitoring working (`python3 scripts/monitor_alternative_data.py`)
- [ ] Data appearing in database (check with SQL queries)

---

## 🎉 You're All Set!

The Alternative Data Engineering system is now operational. You have:
- 📰 News sentiment analysis
- 💬 Social media monitoring
- 🔄 Cross-platform arbitrage detection
- 📊 Real-time metrics and trending markets

**Status**: ✅ Production Ready
