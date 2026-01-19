-- Migration 025: Add Alternative Data Tables
-- News events, social sentiment, and aggregates

BEGIN;

-- ============================================
-- NEWS EVENTS TABLE
-- ============================================
CREATE TABLE IF NOT EXISTS news_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    market_id TEXT REFERENCES markets(id),
    published_at TIMESTAMPTZ NOT NULL,
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Content
    title TEXT NOT NULL,
    description TEXT,
    source TEXT NOT NULL,
    url TEXT UNIQUE,
    author TEXT,
    
    -- Sentiment analysis
    sentiment_score FLOAT,  -- -1 (negative) to 1 (positive)
    sentiment_label TEXT CHECK (sentiment_label IN ('positive', 'negative', 'neutral')),
    confidence FLOAT CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Metadata
    entity_tags TEXT[],  -- Extracted entities (PERSON, ORG, GPE, EVENT)
    keywords TEXT[],
    is_breaking BOOLEAN DEFAULT FALSE,
    impact_score FLOAT,  -- Calculated impact (0-1)
    
    -- Raw data
    raw_content JSONB,
    
    CONSTRAINT valid_sentiment_score CHECK (sentiment_score >= -1 AND sentiment_score <= 1)
);

-- Indexes for news events
CREATE INDEX IF NOT EXISTS idx_news_events_market_time 
    ON news_events(market_id, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_events_source_time 
    ON news_events(source, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_events_breaking 
    ON news_events(is_breaking, published_at DESC) 
    WHERE is_breaking = TRUE;

CREATE INDEX IF NOT EXISTS idx_news_events_collected 
    ON news_events(collected_at DESC);

-- GIN index for entity tags and keywords
CREATE INDEX IF NOT EXISTS idx_news_events_entity_tags 
    ON news_events USING GIN (entity_tags);

CREATE INDEX IF NOT EXISTS idx_news_events_keywords 
    ON news_events USING GIN (keywords);


-- ============================================
-- SOCIAL SENTIMENT TABLE (Reddit, Twitter, etc.)
-- ============================================
CREATE TABLE IF NOT EXISTS social_sentiment (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    market_id TEXT REFERENCES markets(id),
    
    -- Source info
    source TEXT NOT NULL CHECK (source IN ('reddit', 'twitter', 'discord', 'telegram')),
    post_id TEXT NOT NULL,
    subreddit TEXT,  -- For Reddit
    thread_id TEXT,  -- For Discord/Telegram
    
    -- Timestamps
    timestamp TIMESTAMPTZ NOT NULL,  -- Original post time
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Content
    content TEXT,
    title TEXT,  -- For Reddit posts
    url TEXT,
    
    -- Sentiment analysis
    sentiment_score FLOAT CHECK (sentiment_score >= -1 AND sentiment_score <= 1),
    sentiment_label TEXT CHECK (sentiment_label IN ('positive', 'negative', 'neutral')),
    confidence FLOAT CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Engagement metrics
    engagement_score FLOAT,  -- Upvotes, retweets, etc.
    comment_count INTEGER DEFAULT 0,
    share_count INTEGER DEFAULT 0,
    
    -- Author info (anonymized)
    author TEXT,
    author_karma INTEGER,  -- For Reddit
    is_influential BOOLEAN DEFAULT FALSE,
    
    -- Special features (from Investment Project)
    has_rockets INTEGER DEFAULT 0,  -- 🚀 emoji count
    mentions_buy BOOLEAN DEFAULT FALSE,
    mentions_sell BOOLEAN DEFAULT FALSE,
    is_dd BOOLEAN DEFAULT FALSE,  -- Due diligence
    is_yolo BOOLEAN DEFAULT FALSE,  -- YOLO trade
    
    -- Metadata
    metadata JSONB,
    
    CONSTRAINT unique_source_post UNIQUE(source, post_id)
);

-- Indexes for social sentiment
CREATE INDEX IF NOT EXISTS idx_social_sentiment_market_time 
    ON social_sentiment(market_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_source_time 
    ON social_sentiment(source, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_collected 
    ON social_sentiment(collected_at DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_engagement 
    ON social_sentiment(engagement_score DESC NULLS LAST);

-- ============================================
-- SENTIMENT SUMMARY (Materialized View)
-- ============================================
CREATE MATERIALIZED VIEW IF NOT EXISTS sentiment_summary AS
SELECT
    market_id,
    source,
    DATE_TRUNC('hour', timestamp) AS hour,
    AVG(sentiment_score) AS avg_sentiment,
    STDDEV(sentiment_score) AS sentiment_volatility,
    SUM(engagement_score) AS total_engagement,
    COUNT(*) AS mention_count,
    COUNT(CASE WHEN sentiment_label = 'positive' THEN 1 END) AS positive_count,
    COUNT(CASE WHEN sentiment_label = 'negative' THEN 1 END) AS negative_count,
    COUNT(CASE WHEN sentiment_label = 'neutral' THEN 1 END) AS neutral_count,
    MAX(timestamp) AS latest_mention
FROM social_sentiment
WHERE timestamp > NOW() - INTERVAL '7 days'
GROUP BY market_id, source, DATE_TRUNC('hour', timestamp);

-- Index for sentiment summary
CREATE INDEX IF NOT EXISTS idx_sentiment_summary_market_hour 
    ON sentiment_summary(market_id, hour DESC);

CREATE INDEX IF NOT EXISTS idx_sentiment_summary_source 
    ON sentiment_summary(source, hour DESC);

-- ============================================
-- NEWS IMPACT SUMMARY (Materialized View)
-- ============================================
CREATE MATERIALIZED VIEW IF NOT EXISTS news_impact_summary AS
SELECT
    market_id,
    source,
    DATE_TRUNC('hour', published_at) AS hour,
    COUNT(*) AS article_count,
    AVG(sentiment_score) AS avg_sentiment,
    AVG(impact_score) AS avg_impact,
    SUM(CASE WHEN is_breaking THEN 1 ELSE 0 END) AS breaking_count,
    MAX(published_at) AS latest_article
FROM news_events
WHERE published_at > NOW() - INTERVAL '7 days'
GROUP BY market_id, source, DATE_TRUNC('hour', published_at);

-- Index for news impact summary
CREATE INDEX IF NOT EXISTS idx_news_impact_summary_market_hour 
    ON news_impact_summary(market_id, hour DESC);

-- ============================================
-- TRENDING MARKETS (Materialized View)
-- ============================================
CREATE MATERIALIZED VIEW IF NOT EXISTS trending_markets AS
SELECT
    market_id,
    SUM(mention_count) AS total_mentions,
    AVG(avg_sentiment) AS avg_sentiment,
    SUM(total_engagement) AS total_engagement,
    COUNT(DISTINCT source) AS source_count,
    MAX(latest_mention) AS latest_mention,
    -- Trend score: mentions * engagement * recency
    (
        SUM(mention_count) * 
        (1 + COALESCE(SUM(total_engagement), 0) / 1000.0) *
        (1 + EXTRACT(EPOCH FROM (NOW() - MAX(latest_mention))) / 3600.0)
    ) AS trend_score
FROM sentiment_summary
WHERE hour > NOW() - INTERVAL '24 hours'
GROUP BY market_id
HAVING SUM(mention_count) >= 5  -- At least 5 mentions
ORDER BY trend_score DESC;

-- Index for trending markets
CREATE INDEX IF NOT EXISTS idx_trending_markets_score 
    ON trending_markets(trend_score DESC);

COMMIT;
