# Agent 16: Alternative Data Engineering - Implementation Plan

**Created**: January 18, 2026  
**Priority**: P2  
**Status**: Ready to implement

---

## Overview

Build data pipelines for alternative data sources to enhance trading signals:
- Social sentiment (Reddit, Twitter/X, Discord)
- News feeds (NewsAPI, RSS)
- Cross-platform markets (Kalshi, Manifold)
- On-chain analytics (Polygon whale tracking)

**Goal**: Gain informational edge through alternative data that competitors may not be using systematically.

---

## Phase 1: MVP (Immediate Implementation)

### 1. News Feed Integration ⭐ HIGH PRIORITY

**Rationale**: News drives market movements. First-mover advantage on breaking news.

**Data Sources** (Free Tier):
- NewsAPI.org (100 requests/day free)
- Google News RSS feeds (unlimited)
- Event-specific RSS feeds (unlimited)

**Implementation**:
```
File: src/polytrader/data/alternative/news_feeds.py

Components:
- NewsAPIClient - Wrapper for NewsAPI.org
- RSSFeedCollector - Generic RSS parser
- NewsProcessor - Entity extraction, sentiment analysis
- NewsMarketMatcher - Link news to Polymarket markets
- NewsRepository - Database storage
```

**Database Schema**:
```sql
-- Migration 025_add_news_events.sql
CREATE TABLE news_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    market_id TEXT,
    published_at TIMESTAMPTZ NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    title TEXT NOT NULL,
    description TEXT,
    source TEXT NOT NULL,
    url TEXT UNIQUE,
    sentiment_score FLOAT,
    impact_score FLOAT,
    entity_tags TEXT[],
    is_breaking BOOLEAN DEFAULT FALSE,
    raw_content JSONB
);

CREATE INDEX idx_news_events_market_time ON news_events(market_id, published_at DESC);
CREATE INDEX idx_news_events_source_time ON news_events(source, published_at DESC);
CREATE INDEX idx_news_events_breaking ON news_events(is_breaking, published_at DESC) WHERE is_breaking = TRUE;
```

**Features**:
- Real-time news ingestion (every 2 minutes for high-value markets)
- Sentiment analysis using TextBlob or VADER (free, no API key)
- Entity extraction using spaCy
- Automatic market matching via keyword/entity overlap
- Breaking news detection (first to report, high velocity)

**Success Metrics**:
- Coverage: >80% of top 50 markets have at least 1 news event/day
- Latency: <5 minutes from publication to database
- Accuracy: >70% of news correctly matched to markets

---

### 2. Kalshi Cross-Platform Integration ⭐ HIGH PRIORITY

**Rationale**: Arbitrage opportunities, price comparison, volume insights.

**Data Source**:
- Kalshi API (free, no authentication for public market data)
- API: https://trading-api.kalshi.com/trade-api/v2/

**Implementation**:
```
File: src/polytrader/data/alternative/cross_platform.py

Components:
- KalshiClient - API wrapper
- MarketMatcher - Match Kalshi ↔ Polymarket
- ArbitrageDetector - Calculate price differentials
- CrossPlatformRepository - Database storage
```

**Database Schema**:
```sql
-- Migration 026_add_cross_platform_prices.sql
CREATE TABLE cross_platform_markets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    polymarket_market_id TEXT NOT NULL,
    platform TEXT NOT NULL,  -- 'kalshi', 'manifold', 'predictit'
    platform_market_id TEXT NOT NULL,
    platform_market_ticker TEXT,
    question_similarity_score FLOAT,
    last_matched_at TIMESTAMPTZ,
    UNIQUE(polymarket_market_id, platform, platform_market_id)
);

CREATE TABLE cross_platform_prices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cross_platform_market_id UUID REFERENCES cross_platform_markets(id),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    price NUMERIC,
    volume_24h NUMERIC,
    open_interest NUMERIC,
    liquidity NUMERIC,
    price_differential NUMERIC,  -- vs Polymarket
    FOREIGN KEY (cross_platform_market_id) REFERENCES cross_platform_markets(id)
);

CREATE INDEX idx_cross_platform_prices_market_time ON cross_platform_prices(cross_platform_market_id, timestamp DESC);
SELECT create_hypertable('cross_platform_prices', 'timestamp', if_not_exists => TRUE);
```

**Features**:
- Market matching algorithm (fuzzy string matching on questions)
- Real-time price tracking (every 1 minute for matched markets)
- Arbitrage opportunity detection (price differential > 5%)
- Volume comparison
- Liquidity depth comparison

**Success Metrics**:
- Matched markets: >30 Kalshi markets matched to Polymarket
- Update frequency: Every 60 seconds for active markets
- Arbitrage detection: Alert on >5% price differential

---

### 3. Reddit Sentiment (Basic) ⭐ MEDIUM PRIORITY

**Rationale**: Community sentiment, early narrative detection, retail trader positioning.

**Data Source**:
- Reddit API (free, requires app credentials)
- PRAW (Python Reddit API Wrapper)
- Subreddits: r/polymarket, r/politics, r/wallstreetbets (for relevant markets)

**Implementation**:
```
File: src/polytrader/data/alternative/social_sentiment.py

Components:
- RedditCollector - PRAW wrapper
- SentimentAnalyzer - VADER/TextBlob for sentiment
- KeywordMatcher - Match posts to markets
- SentimentRepository - Database storage
```

**Database Schema**:
```sql
-- Migration 027_add_social_sentiment.sql
CREATE TABLE social_sentiment (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    market_id TEXT,
    source TEXT NOT NULL,  -- 'reddit', 'twitter', 'discord'
    source_post_id TEXT,
    timestamp TIMESTAMPTZ NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sentiment_score FLOAT,  -- -1 (negative) to 1 (positive)
    mention_count INTEGER DEFAULT 1,
    engagement_score FLOAT,  -- upvotes, comments, awards
    top_keywords TEXT[],
    is_influential BOOLEAN DEFAULT FALSE,
    raw_text_sample TEXT,
    metadata JSONB
);

CREATE INDEX idx_social_sentiment_market_time ON social_sentiment(market_id, timestamp DESC);
CREATE INDEX idx_social_sentiment_source_time ON social_sentiment(source, timestamp DESC);

-- Aggregated sentiment (materialized view)
CREATE MATERIALIZED VIEW sentiment_summary AS
SELECT
    market_id,
    source,
    DATE_TRUNC('hour', timestamp) AS hour,
    AVG(sentiment_score) AS avg_sentiment,
    SUM(mention_count) AS total_mentions,
    SUM(engagement_score) AS total_engagement,
    COUNT(*) AS post_count
FROM social_sentiment
WHERE timestamp > NOW() - INTERVAL '7 days'
GROUP BY market_id, source, DATE_TRUNC('hour', timestamp);

CREATE INDEX idx_sentiment_summary_market_hour ON sentiment_summary(market_id, hour DESC);
```

**Features**:
- Subreddit monitoring (every 5 minutes)
- Sentiment scoring (-1 to 1 scale)
- Engagement weighting (upvotes, awards)
- Keyword extraction
- Trend detection (sudden mention spikes)

**Success Metrics**:
- Coverage: Track top 20 markets in r/polymarket
- Latency: <10 minutes from post to database
- Signal quality: Sentiment shifts correlate with price movements (manual validation)

---

## Phase 2: Advanced Features (Future)

### 4. Twitter/X Integration

**Challenges**:
- API costs ($100/month minimum for basic access)
- Rate limits
- Real-time streaming

**Implementation**:
- Use Twitter API v2
- Track market-specific keywords
- Identify influential accounts
- Track retweet velocity

**Deferred until**: ROI proven from Phase 1, or free credits available.

---

### 5. On-Chain Analytics

**Features**:
- Polygon RPC for USDC transfers
- Whale wallet tracking
- Wallet clustering
- Cross-protocol activity

**Implementation**:
```
File: src/polytrader/data/alternative/onchain_analytics.py

Components:
- PolygonRPCClient
- WalletTracker
- WalletClassifier (whale, bot, institutional)
- OnchainRepository
```

**Deferred until**: Phase 1 proven successful.

---

### 6. Advanced Sentiment Analysis

**Features**:
- Fine-tuned transformer models (BERT, RoBERTa)
- Entity-specific sentiment (per candidate, per event)
- Narrative tracking over time
- Sarcasm/irony detection

**Deferred until**: Basic sentiment proven valuable.

---

## Database Migrations Summary

**New Migrations** (3):
1. `025_add_news_events.sql` - News events table
2. `026_add_cross_platform_prices.sql` - Cross-platform market data
3. `027_add_social_sentiment.sql` - Social sentiment tracking

**Total New Tables**: 5
- `news_events`
- `cross_platform_markets`
- `cross_platform_prices`
- `social_sentiment`
- `sentiment_summary` (materialized view)

---

## API Endpoints (Intelligence API)

Add to `src/polytrader/api/routes/intelligence.py`:

```python
# News endpoints
GET /api/intelligence/markets/{market_id}/news
GET /api/intelligence/news/breaking

# Cross-platform endpoints
GET /api/intelligence/markets/{market_id}/cross-platform
GET /api/intelligence/arbitrage-opportunities

# Sentiment endpoints
GET /api/intelligence/markets/{market_id}/sentiment
GET /api/intelligence/sentiment/trending
```

---

## Configuration (Settings)

Add to `src/polytrader/core/config.py`:

```python
# News feeds
news_api_key: Optional[str] = None
enable_news_feeds: bool = False
news_update_interval_minutes: int = 2
news_min_impact_score: float = 0.3

# Cross-platform
kalshi_api_key: Optional[str] = None
enable_cross_platform: bool = False
cross_platform_update_interval_minutes: int = 1
arbitrage_alert_threshold: float = 0.05  # 5% price differential

# Social sentiment
reddit_client_id: Optional[str] = None
reddit_client_secret: Optional[str] = None
enable_social_sentiment: bool = False
sentiment_update_interval_minutes: int = 5
reddit_subreddits: List[str] = ["polymarket", "politics"]
```

---

## Collection Orchestration

Update `IntelligenceCollector` to include alternative data:

```python
# In src/polytrader/data/intelligence/collector.py

async def collect_all(self) -> dict[str, Any]:
    """Collect all data including alternative sources."""
    
    # Existing market data collection...
    
    # NEW: Alternative data collection
    if self.settings.enable_news_feeds:
        await self._collect_news_data()
    
    if self.settings.enable_cross_platform:
        await self._collect_cross_platform_data()
    
    if self.settings.enable_social_sentiment:
        await self._collect_social_sentiment()
```

---

## Implementation Order

### Week 1: Foundation
1. Create database migrations (025, 026, 027)
2. Apply migrations
3. Create ORM models in `src/polytrader/data/storage/models.py`
4. Create repositories in `src/polytrader/data/storage/repositories/`

### Week 2: News Feeds
1. Implement `NewsAPIClient`
2. Implement `RSSFeedCollector`
3. Implement `NewsProcessor` (sentiment, entities)
4. Implement `NewsMarketMatcher`
5. Test news collection pipeline
6. Add to `IntelligenceCollector`

### Week 3: Cross-Platform
1. Implement `KalshiClient`
2. Implement `MarketMatcher`
3. Implement price tracking
4. Implement arbitrage detection
5. Test cross-platform pipeline
6. Add to `IntelligenceCollector`

### Week 4: Social Sentiment
1. Implement `RedditCollector`
2. Implement `SentimentAnalyzer`
3. Test Reddit sentiment pipeline
4. Add to `IntelligenceCollector`
5. Create monitoring dashboards

---

## Dependencies

New Python packages needed:

```toml
# Add to pyproject.toml
dependencies = [
    # ... existing ...
    "newsapi-python>=0.2.7",  # NewsAPI.org client
    "feedparser>=6.0.10",      # RSS feed parsing
    "textblob>=0.17.1",        # Sentiment analysis
    "vaderSentiment>=3.3.2",   # Social media sentiment
    "spacy>=3.7.2",            # NLP, entity extraction
    "praw>=7.7.1",             # Reddit API
    "fuzzywuzzy>=0.18.0",      # Fuzzy string matching
    "python-Levenshtein>=0.23.0",  # Fuzzy matching speedup
]
```

Download spaCy model:
```bash
python3 -m spacy download en_core_web_sm
```

---

## Testing Strategy

### Unit Tests
- Test each client (NewsAPI, Kalshi, Reddit) with mocked responses
- Test sentiment analyzers with known examples
- Test market matching algorithms

### Integration Tests
- Test end-to-end news collection
- Test cross-platform price updates
- Test sentiment aggregation

### Manual Validation
- Verify news matching accuracy (sample 50 markets)
- Verify Kalshi market matches (sample 20 markets)
- Verify sentiment scores make sense (manual review)

---

## Monitoring & Alerts

**Key Metrics**:
- News collection rate (events/hour)
- News matching accuracy (% correctly matched)
- Cross-platform update latency (seconds)
- Arbitrage opportunities detected (count/day)
- Sentiment data freshness (minutes since last update)
- API error rates

**Alerts**:
- News API quota exhausted
- Kalshi API down
- Reddit API rate limit hit
- Sentiment pipeline stalled (>15 min since update)
- Large arbitrage opportunity detected (>10% differential)

---

## Privacy & Compliance

**Data Collection**:
- Only public data (no private accounts, no DMs)
- Respect robots.txt and API ToS
- No personal identification (anonymize handles)

**Data Storage**:
- Raw text samples truncated to 500 chars
- No storage of personal identifiable information
- GDPR compliance (right to be forgotten)

**API Usage**:
- Stay within rate limits
- Use API keys properly (environment variables)
- No scraping (use official APIs only)

---

## Cost Analysis

**Phase 1 (MVP) - FREE**:
- NewsAPI.org: Free tier (100 requests/day) = $0
- RSS feeds: Unlimited = $0
- Kalshi API: Free public data = $0
- Reddit API: Free with app credentials = $0
- Total: **$0/month**

**Phase 2 (Advanced) - PAID**:
- Twitter API: Basic tier = $100/month
- Polygon RPC (Alchemy): Free tier = $0, Growth = $49/month
- Advanced sentiment (OpenAI): ~$50/month
- Total: **$150-200/month**

**Decision**: Start with Phase 1 (free), prove ROI before Phase 2.

---

## Success Criteria (Phase 1)

After 2 weeks of operation:

**News Feeds**:
- ✅ >100 news events collected/day
- ✅ >80% of top 50 markets have news coverage
- ✅ <5 min latency from publication to database
- ✅ >70% news-to-market matching accuracy

**Cross-Platform**:
- ✅ >30 Kalshi markets matched to Polymarket
- ✅ Price updates every 60 seconds
- ✅ >3 arbitrage opportunities detected/week (>5% differential)

**Social Sentiment**:
- ✅ >50 Reddit posts/day collected
- ✅ Sentiment scores for top 20 markets
- ✅ <10 min latency from post to database

**Overall**:
- ✅ Alternative data adds value to at least 1 trading strategy
- ✅ Data pipeline uptime >99%
- ✅ Zero API quota violations

---

## Risk Mitigation

**Risk**: API rate limits exceeded
- **Mitigation**: Implement exponential backoff, use multiple API keys, prioritize high-value markets

**Risk**: News matching accuracy too low
- **Mitigation**: Use fuzzy matching, entity overlap scoring, manual validation for top markets

**Risk**: Sentiment signals are noise
- **Mitigation**: Validate against price movements, weight by engagement, filter low-quality posts

**Risk**: Kalshi market matching fails
- **Mitigation**: Manual matching for top markets, improve algorithm iteratively

**Risk**: Data pipeline failures
- **Mitigation**: Robust error handling, alerting, automatic retries, graceful degradation

---

## Next Steps (Immediate)

1. **Review & Approve Plan**: Get confirmation on Phase 1 scope
2. **Set Up API Keys**: NewsAPI, Reddit, Kalshi
3. **Install Dependencies**: `newsapi-python`, `praw`, `feedparser`, etc.
4. **Create Migrations**: 025, 026, 027
5. **Start Implementation**: News feeds first (highest value)

---

## Questions for User

1. Do you have API keys for NewsAPI, Reddit, Kalshi? (I can provide setup instructions)
2. Should I start with all 3 Phase 1 components, or prioritize one? (Recommend: News feeds first)
3. Any specific markets or categories to prioritize for initial testing?
4. Do you want real-time collection running, or just the infrastructure for now?

---

**Status**: Plan complete, awaiting approval to proceed with implementation.
