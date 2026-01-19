# Agent 16: Alternative Data Engineering

## Mission
Build data pipelines for alternative data sources to enhance trading signals: social sentiment (Twitter/X, Reddit, Discord), news feeds, on-chain activity beyond Polymarket, and cross-platform market data (Kalshi, Manifold).

## ⚠️ CRITICAL REQUIREMENT: Risk Controls

**ALL strategies MUST implement automated risk controls.**

### Quick Start (3 Steps)

1. **Read**: `docs/RISK_CONTROLS_FOR_FUTURE_AGENTS.md` (5-minute read)
2. **Copy**: Template for your strategy type from the guide
3. **Paste**: Into your strategy's `get_risk_controls_for_signal()` method

**For VALUE strategies, recommended risk profile:**
- **Stop-loss**: -15% (only exit if thesis invalidated)
- **Take-profit**: +50% to +100% (wait for value realization)
- **Time exit**: None (hold to resolution - value takes time)
- **Trailing stop**: Optional (can add after 25%+ profit)

**Rationale**: Value investing requires patience. Don't get shaken out by short-term noise. Only exit if fundamental thesis breaks.

**Choose your own values based on:**
- ✅ Your strategy's expected hold time
- ✅ Typical volatility of your target markets
- ✅ How quickly you expect moves to happen
- ✅ Your win rate and risk/reward profile

See `docs/STRATEGY_RISK_CONTROL_GUIDE.md` for full implementation examples.


## Context
- Competitive builders (Betmoar, Polyagent) use news and social data
- Our intelligence layer could be enhanced with real-time sentiment
- Cross-platform data enables arbitrage detection
- On-chain wallet clustering provides early signals

## Key Files
- `src/polytrader/data/intelligence/collector.py` - Data collection orchestration
- `src/polytrader/data/polymarket/data_client.py` - Polymarket API client
- New: `src/polytrader/data/alternative/` - Alternative data sources

## Requirements

### 1. Social Sentiment Pipeline

**Twitter/X Integration:**
- Stream tweets mentioning markets, candidates, events
- Calculate sentiment scores using NLP (positive/negative/neutral)
- Track mention volume and velocity (sudden spikes)
- Identify influential accounts and their positions
- Correlate sentiment shifts with price movements

**Reddit Integration:**
- Monitor relevant subreddits: r/polymarket, r/politics, event-specific subs
- Track post/comment sentiment and engagement
- Identify emerging narratives before mainstream
- Measure community conviction (upvotes, awards, comment depth)

**Discord/Telegram Monitoring (opt-in channels):**
- Track public market discussion channels
- Measure trader sentiment in real-time
- Detect coordinated activity or manipulation attempts

Implementation: `src/polytrader/data/alternative/social_sentiment.py`

### 2. News Feed Integration

**Data Sources:**
- Reuters, Bloomberg APIs (if available/affordable)
- Free: Google News API, NewsAPI.org
- RSS feeds from major publications
- Polymarket's own news terminal integration

**Processing:**
- Real-time news ingestion and classification
- Entity extraction (candidates, events, markets)
- Link news articles to relevant Polymarket markets
- Calculate news impact scores (sentiment × reach × recency)
- Track narrative evolution over time

**Features:**
- News velocity (articles per hour on topic)
- Sentiment delta (positive to negative shift)
- Source diversity (single vs multiple sources)
- Breaking news detection (first to report)

Implementation: `src/polytrader/data/alternative/news_feeds.py`

### 3. Cross-Platform Market Data

**Kalshi Integration:**
- Fetch Kalshi market data via API
- Match Kalshi markets to Polymarket equivalents
- Calculate price differentials for arbitrage
- Track volume and liquidity differences
- Monitor resolution timing differences

**Manifold Markets:**
- Track prediction markets on Manifold
- Use as sentiment indicator (lower friction = more participants)
- Compare probability estimates across platforms

**Other Platforms:**
- PredictIt (political markets)
- Futuur, Hedgehog Markets (crypto prediction markets)

Implementation: `src/polytrader/data/alternative/cross_platform.py`

### 4. On-Chain Analytics

**Beyond Polymarket:**
- Track large USDC transfers on Polygon (potential whale moves)
- Monitor wallet clustering and connections
- Identify wallet freshness (new vs veteran traders)
- Track cross-protocol activity (DeFi positions, NFT holdings as wealth proxy)

**Wallet Intelligence:**
- Build wallet reputation scores
- Classify wallets: whale, institutional, bot, casual
- Track wallet strategies across markets
- Detect Sybil attacks or wash trading

Implementation: `src/polytrader/data/alternative/onchain_analytics.py`

### 5. Data Storage & Access

**Database Schema:**
```sql
-- Social sentiment
CREATE TABLE social_sentiment (
    id UUID PRIMARY KEY,
    market_id TEXT,
    source TEXT,  -- 'twitter', 'reddit', 'discord'
    timestamp TIMESTAMPTZ NOT NULL,
    sentiment_score FLOAT,  -- -1 to 1
    mention_count INTEGER,
    engagement_score FLOAT,
    influential_mentions INTEGER,
    top_keywords TEXT[],
    raw_text_sample TEXT
);

-- News events
CREATE TABLE news_events (
    id UUID PRIMARY KEY,
    market_id TEXT,
    published_at TIMESTAMPTZ NOT NULL,
    title TEXT NOT NULL,
    source TEXT NOT NULL,
    url TEXT,
    sentiment_score FLOAT,
    impact_score FLOAT,
    entity_tags TEXT[],
    is_breaking BOOLEAN
);

-- Cross-platform prices
CREATE TABLE cross_platform_prices (
    id UUID PRIMARY KEY,
    polymarket_market_id TEXT,
    platform TEXT,  -- 'kalshi', 'manifold', 'predictit'
    platform_market_id TEXT,
    timestamp TIMESTAMPTZ NOT NULL,
    price NUMERIC,
    volume_24h NUMERIC,
    liquidity NUMERIC,
    price_differential NUMERIC  -- vs Polymarket
);

CREATE INDEX idx_social_sentiment_market_time ON social_sentiment(market_id, timestamp DESC);
CREATE INDEX idx_news_events_market_time ON news_events(market_id, published_at DESC);
CREATE INDEX idx_cross_platform_market_time ON cross_platform_prices(polymarket_market_id, timestamp DESC);
```

### 6. Data Quality & Reliability

- Rate limiting and backoff for APIs
- Data validation and sanitization
- Handle missing/delayed data gracefully
- Deduplication of news and social posts
- Alert on data pipeline failures
- Maintain data freshness SLAs (< 5 min for real-time sources)

### 7. Privacy & Compliance

- Only collect public data
- Respect robots.txt and API terms of service
- No personal identification of traders (wallet addresses only)
- Anonymize social media handles in storage
- GDPR compliance for EU data

## Data API Endpoints

Add to intelligence API:
```python
GET /api/intelligence/markets/{market_id}/sentiment
  → Returns aggregated sentiment scores

GET /api/intelligence/markets/{market_id}/news
  → Returns relevant news events

GET /api/intelligence/arbitrage-opportunities
  → Returns cross-platform price differentials

GET /api/intelligence/wallet/{address}/profile
  → Returns wallet intelligence data
```

## Configuration

```python
# Social sentiment
twitter_api_key: Optional[str] = None
reddit_client_id: Optional[str] = None
enable_social_sentiment: bool = False
sentiment_update_interval_minutes: int = 5

# News feeds
news_api_keys: Dict[str, str] = {}
enable_news_feeds: bool = True
news_update_interval_minutes: int = 2

# Cross-platform
kalshi_api_key: Optional[str] = None
enable_cross_platform: bool = False
arbitrage_check_interval_minutes: int = 1

# On-chain
polygon_rpc_url: str = "https://polygon-rpc.com"
enable_onchain_analytics: bool = False
```

## Success Metrics

- Sentiment data latency < 5 minutes
- News coverage > 80% of relevant Polymarket markets
- Cross-platform price updates every 60 seconds
- Data pipeline uptime > 99.5%
- < 1% duplicate records

## Priority

**P1 - High** - Enables multiple high-value features (arbitrage, sentiment signals, narrative tracking)

## Risks & Mitigations

- **API rate limits** → Use multiple keys, implement caching, batch requests
- **Cost** → Start with free tiers, prove ROI before paid APIs
- **Data quality** → Validate signals, compare with ground truth, manual spot checks
- **Legal** → Consult legal on ToS compliance, especially for Twitter scraping

## Phase 1 (MVP)
- News feeds (free APIs)
- Kalshi cross-platform data
- Basic social sentiment (Reddit only)

## Phase 2 (Full)
- Twitter integration
- On-chain analytics
- Advanced sentiment analysis
- Real-time narrative tracking
