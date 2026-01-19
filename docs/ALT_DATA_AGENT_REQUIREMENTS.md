# Alt Data Agent Requirements

## Overview

This document specifies the requirements for the Alt Data Agent, responsible for integrating external data sources (news, sentiment, social media, on-chain data, economic indicators) into the trading strategy framework.

## Goals

1. **Enable sentiment-based strategies** - Provide news and social media sentiment data
2. **Support on-chain analysis** - Integrate blockchain data for crypto-related markets
3. **Enhance market analysis** - Add economic indicators and event data
4. **Maintain data quality** - Ensure reliable, timely, and accurate data
5. **Optimize performance** - Minimize latency and API costs

## Data Sources Required

### 1. News Sentiment Data

**Priority**: High

**Data Sources**:
- NewsAPI (https://newsapi.org/)
- Alpha Vantage News & Sentiment API
- Custom news aggregators
- RSS feeds for market-specific news

**Data Format**:
```json
{
  "news_sentiment": {
    "score": 0.75,  // -1.0 (very negative) to 1.0 (very positive)
    "volume": 42,  // Number of articles
    "articles": [
      {
        "title": "Article title",
        "url": "https://...",
        "published_at": "2024-01-15T10:30:00Z",
        "source": "Reuters",
        "sentiment": 0.8,
        "relevance": 0.9  // 0.0 to 1.0, how relevant to market
      }
    ],
    "last_updated": "2024-01-15T10:30:00Z"
  }
}
```

**Update Frequency**: Real-time or hourly

**Integration Point**: `MarketData.external_data["news_sentiment"]`

**Specifications**:
- Market-specific news filtering (by category, keywords, market question)
- Sentiment analysis using VADER, TextBlob, or ML models
- Article count and recency tracking
- Source credibility weighting
- Multi-language support (optional)

**API Endpoints Needed**:
- `GET /api/data/news/{market_id}` - Get news sentiment for specific market
- `GET /api/data/news/sentiment` - Bulk sentiment lookup
- `POST /api/data/news/refresh` - Trigger manual refresh

### 2. Social Media Sentiment

**Priority**: High

**Data Sources**:
- Twitter API (X API v2)
- Reddit API
- Discord (if available)
- Telegram channels (if available)

**Data Format**:
```json
{
  "social_sentiment": {
    "score": 0.65,  // Combined sentiment (-1.0 to 1.0)
    "twitter": {
      "sentiment": 0.7,
      "volume": 1250,  // Tweet count
      "mentions": 890,  // Unique mentions
      "influencers": [
        {
          "username": "@trader123",
          "followers": 50000,
          "sentiment": 0.8
        }
      ]
    },
    "reddit": {
      "sentiment": 0.6,
      "volume": 45,  // Post count
      "subreddits": ["r/polymarket", "r/predictions"],
      "upvotes": 1200
    },
    "last_updated": "2024-01-15T10:30:00Z"
  }
}
```

**Update Frequency**: Real-time or every 15 minutes

**Integration Point**: `MarketData.external_data["social_sentiment"]`

**Specifications**:
- Market-specific keyword tracking
- Sentiment analysis (VADER, TextBlob, or ML models)
- Volume metrics (tweet/post count)
- Influencer tracking (optional)
- Sentiment trend analysis (improving/worsening)

**API Endpoints Needed**:
- `GET /api/data/social/{market_id}` - Get social sentiment
- `GET /api/data/social/volume` - Get volume metrics
- `GET /api/data/social/trends` - Get sentiment trends

### 3. On-Chain Data (Crypto Markets)

**Priority**: Medium

**Data Sources**:
- Blockchain explorers (Etherscan, PolygonScan)
- On-chain analytics (Dune Analytics, Nansen)
- Wallet tracking services
- Transaction monitoring APIs

**Data Format**:
```json
{
  "onchain": {
    "wallet_activity": {
      "large_holders": [
        {
          "address": "0x...",
          "position_size": 100000.0,
          "recent_activity": "buying",
          "reputation_score": 0.85
        }
      ],
      "transaction_volume_24h": 500000.0,
      "unique_wallets": 1250
    },
    "market_metrics": {
      "liquidity": 2000000.0,
      "volume_24h": 500000.0,
      "holder_concentration": 0.15  // Gini coefficient
    },
    "last_updated": "2024-01-15T10:30:00Z"
  }
}
```

**Update Frequency**: Real-time or hourly

**Integration Point**: `MarketData.external_data["onchain"]`

**Specifications**:
- Large wallet tracking (> threshold holdings)
- Transaction volume analysis
- Holder concentration metrics
- Smart contract activity
- Whale movement alerts

**API Endpoints Needed**:
- `GET /api/data/onchain/{market_id}` - Get on-chain data
- `GET /api/data/onchain/whales` - Get whale activity
- `GET /api/data/onchain/volume` - Get transaction volume

### 4. Economic Indicators

**Priority**: Medium

**Data Sources**:
- FRED (Federal Reserve Economic Data)
- World Bank Open Data
- Trading Economics API
- Central bank APIs

**Data Format**:
```json
{
  "economic": {
    "indicators": {
      "gdp_growth": 2.5,
      "inflation_rate": 3.2,
      "unemployment_rate": 3.7,
      "interest_rate": 5.25
    },
    "macro_trends": {
      "recession_probability": 0.15,
      "market_sentiment": "bullish",
      "policy_indicators": {
        "monetary_policy": "tightening",
        "fiscal_policy": "neutral"
      }
    },
    "market_specific": {
      "category": "politics",
      "relevant_indicators": ["election_polls", "approval_ratings"]
    },
    "last_updated": "2024-01-15T10:30:00Z"
  }
}
```

**Update Frequency**: Daily or weekly (depends on indicator)

**Integration Point**: `MarketData.external_data["economic"]`

**Specifications**:
- GDP, inflation, unemployment data
- Interest rates, monetary policy
- Market-specific economic factors
- Historical trends and forecasts

**API Endpoints Needed**:
- `GET /api/data/economic/{category}` - Get economic indicators for category
- `GET /api/data/economic/indicators` - Get all indicators
- `GET /api/data/economic/trends` - Get macro trends

### 5. Event Data

**Priority**: Medium

**Data Sources**:
- Event calendars
- News feeds
- Official announcements
- Social media event detection

**Data Format**:
```json
{
  "events": {
    "upcoming_events": [
      {
        "event_id": "evt_123",
        "title": "Election Day",
        "date": "2024-11-05T00:00:00Z",
        "category": "politics",
        "relevance": 0.95,  // Relevance to market
        "impact_score": 0.8  // Expected market impact
      }
    ],
    "event_probability": 0.75,  // Probability of event occurring
    "historical_impact": {
      "similar_events": 5,
      "average_price_change": 0.15
    },
    "last_updated": "2024-01-15T10:30:00Z"
  }
}
```

**Update Frequency**: Real-time

**Integration Point**: `MarketData.external_data["events"]`

**Specifications**:
- Upcoming events for market category
- Event probability estimates
- Historical event impact analysis
- Event-driven strategy triggers

**API Endpoints Needed**:
- `GET /api/data/events/{market_id}` - Get events for market
- `GET /api/data/events/upcoming` - Get all upcoming events
- `GET /api/data/events/impact` - Get historical impact data

## Data Pipeline Architecture

### Components

1. **Alt Data Ingestion Service**
   - Location: `src/polytrader/data/ingestion/alt_data/`
   - Responsibilities:
     - Fetch data from external APIs
     - Process and normalize data
     - Store in database
     - Update `MarketData.external_data`

2. **Sentiment Analysis Pipeline**
   - Text processing and cleaning
   - Sentiment scoring (VADER, TextBlob, or ML models)
   - Aggregation and normalization
   - Quality checks

3. **Data Quality Monitoring**
   - Data freshness checks
   - Quality metrics
   - Alerting on data issues
   - Fallback handling

### Database Schema

**Table: `alt_data_cache`**
```sql
CREATE TABLE alt_data_cache (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    data_type VARCHAR(50) NOT NULL,  -- 'news', 'social', 'onchain', 'economic', 'events'
    data JSONB NOT NULL,
    last_updated TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP WITH TIME ZONE,
    UNIQUE(market_id, data_type)
);

CREATE INDEX idx_alt_data_market_type ON alt_data_cache (market_id, data_type);
CREATE INDEX idx_alt_data_expires ON alt_data_cache (expires_at);
```

**Table: `sentiment_history`**
```sql
CREATE TABLE sentiment_history (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    source VARCHAR(50) NOT NULL,  -- 'news', 'twitter', 'reddit'
    sentiment_score NUMERIC(5, 4) NOT NULL,
    volume INTEGER DEFAULT 0,
    timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_sentiment_market_timestamp ON sentiment_history (market_id, timestamp DESC);
```

## Integration with SignalEngine

### Requirements

1. **Automatic Loading**
   - Alt data automatically loaded into `MarketData.external_data`
   - Configurable data sources (enable/disable per source)
   - Fallback handling (graceful degradation if data unavailable)

2. **Performance Optimization**
   - Caching layer (Redis or in-memory)
   - Batch processing for multiple markets
   - Async data loading
   - Rate limiting per API provider

3. **Configuration**
   - Enable/disable specific data sources
   - Update frequency per source
   - Cache TTL settings
   - API key management

### Implementation

Modify `SignalEngine._load_market_data()` to fetch alt data:

```python
# In SignalEngine._load_market_data()
if self.alt_data_enabled:
    alt_data = self._load_alt_data(market)
    market_data.external_data = alt_data
```

Create `AltDataLoader` class:

```python
class AltDataLoader:
    def __init__(self, database, config):
        self.database = database
        self.config = config
        self.cache = {}  # In-memory cache
    
    def load_alt_data(self, market: Market) -> dict:
        """Load all enabled alt data sources for market."""
        alt_data = {}
        
        if self.config.news_enabled:
            alt_data["news_sentiment"] = self._load_news_sentiment(market)
        
        if self.config.social_enabled:
            alt_data["social_sentiment"] = self._load_social_sentiment(market)
        
        # ... other sources
        
        return alt_data
```

## Data Formats and Schemas

### Standardized JSON Schemas

All alt data must follow standardized schemas for consistency:

**Sentiment Schema**:
```json
{
  "score": float,  // -1.0 to 1.0
  "volume": int,
  "confidence": float,  // 0.0 to 1.0
  "timestamp": "ISO8601"
}
```

**Volume Schema**:
```json
{
  "count": int,
  "unique_users": int,
  "engagement": float,  // Likes, retweets, etc.
  "timestamp": "ISO8601"
}
```

### Timestamp Normalization

- All timestamps in ISO 8601 format (UTC)
- Consistent timezone handling
- Timestamp validation

### Market ID Mapping

- Map market IDs to data source identifiers
- Handle market category mapping
- Support for market aliases

## Data Quality Requirements

### Freshness

- News: < 1 hour old
- Social: < 15 minutes old
- On-chain: < 1 hour old
- Economic: < 24 hours old (depends on indicator)
- Events: Real-time

### Accuracy

- Sentiment scores validated against manual review
- Volume metrics cross-checked with source APIs
- Data completeness checks (> 80% coverage)

### Reliability

- Error handling and retry logic
- Fallback to cached data if API fails
- Graceful degradation (return None if unavailable)

## Performance Requirements

### Latency

- Data fetch time: < 100ms (cached) or < 2s (fresh)
- Batch processing: Support 100+ markets simultaneously
- API rate limiting: Respect provider limits

### Caching

- In-memory cache for frequently accessed data
- Redis cache for distributed systems
- Cache TTL: Configurable per data source

### Scalability

- Support 1000+ markets
- Handle 10,000+ requests/hour
- Efficient database queries (indexed)

## Error Handling

### API Failures

- Retry with exponential backoff
- Fallback to cached data
- Log errors for monitoring
- Alert on persistent failures

### Data Quality Issues

- Validate data before storing
- Flag suspicious data
- Alert on anomalies
- Manual review queue

### Rate Limiting

- Respect API provider limits
- Queue requests if limit exceeded
- Prioritize critical markets
- Distribute load across time

## Testing Requirements

### Unit Tests

- Test each data source integration
- Test sentiment analysis accuracy
- Test data normalization
- Test error handling

### Integration Tests

- Test end-to-end data flow
- Test caching behavior
- Test fallback mechanisms
- Test performance under load

### Data Quality Tests

- Validate sentiment score ranges
- Check timestamp formats
- Verify market ID mapping
- Test data freshness

## Deployment Plan

### Phase 1: News Sentiment (Week 1)

1. Integrate NewsAPI
2. Implement sentiment analysis
3. Create database schema
4. Integrate with SignalEngine
5. Test and validate

### Phase 2: Social Media (Week 2)

1. Integrate Twitter API
2. Integrate Reddit API
3. Implement sentiment aggregation
4. Add volume tracking
5. Test and validate

### Phase 3: On-Chain Data (Week 3)

1. Integrate blockchain explorers
2. Implement wallet tracking
3. Add transaction analysis
4. Test with crypto markets
5. Validate data quality

### Phase 4: Economic & Events (Week 4)

1. Integrate economic data APIs
2. Implement event detection
3. Add historical analysis
4. Test and validate
5. Documentation

## API Specifications

### Endpoints

**Base URL**: `/api/data`

**Endpoints**:
- `GET /news/{market_id}` - Get news sentiment
- `GET /social/{market_id}` - Get social sentiment
- `GET /onchain/{market_id}` - Get on-chain data
- `GET /economic/{category}` - Get economic indicators
- `GET /events/{market_id}` - Get events
- `POST /refresh/{market_id}` - Trigger data refresh
- `GET /health` - Health check

### Response Format

```json
{
  "data": { ... },
  "metadata": {
    "source": "newsapi",
    "last_updated": "2024-01-15T10:30:00Z",
    "freshness": "fresh",  // or "cached"
    "confidence": 0.95
  }
}
```

## Configuration

### Environment Variables

```bash
# News API
NEWS_API_KEY=...
NEWS_API_ENABLED=true
NEWS_UPDATE_FREQUENCY=3600  # seconds

# Social Media
TWITTER_API_KEY=...
TWITTER_API_SECRET=...
REDDIT_CLIENT_ID=...
REDDIT_CLIENT_SECRET=...
SOCIAL_ENABLED=true
SOCIAL_UPDATE_FREQUENCY=900  # seconds

# On-Chain
ETHERSCAN_API_KEY=...
ONCHAIN_ENABLED=true

# Economic
FRED_API_KEY=...
ECONOMIC_ENABLED=true
```

### Configuration File

```yaml
alt_data:
  enabled: true
  sources:
    news:
      enabled: true
      api_key: ${NEWS_API_KEY}
      update_frequency: 3600
      cache_ttl: 1800
    social:
      enabled: true
      update_frequency: 900
      cache_ttl: 600
    onchain:
      enabled: false
    economic:
      enabled: true
      update_frequency: 86400
  cache:
    type: "memory"  # or "redis"
    ttl: 3600
```

## Success Criteria

### Functional

✅ All data sources integrated and working
✅ Data automatically loaded into `MarketData.external_data`
✅ Sentiment scores accurate (> 80% correlation with manual review)
✅ Data freshness meets requirements
✅ Error handling robust

### Performance

✅ Data fetch < 100ms (cached) or < 2s (fresh)
✅ Support 1000+ markets
✅ Handle 10,000+ requests/hour
✅ Cache hit rate > 80%

### Quality

✅ Data completeness > 80%
✅ Sentiment accuracy > 80%
✅ Uptime > 99%
✅ Error rate < 1%

## Next Steps

1. **Review and approve requirements** - Strategy agent review
2. **Set up API accounts** - Obtain API keys
3. **Implement Phase 1** - News sentiment integration
4. **Test and iterate** - Validate with real markets
5. **Deploy incrementally** - Gradual rollout

## Questions or Clarifications

If any requirements are unclear or need adjustment, please contact the Strategy Agent for clarification.
