-- Migration 025: Add Alternative Data Tables (SQLite Compatible)
-- News events, social sentiment, and aggregates

BEGIN TRANSACTION;

-- ============================================
-- NEWS EVENTS TABLE
-- ============================================
CREATE TABLE IF NOT EXISTS news_events (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    market_id TEXT REFERENCES markets(id),
    published_at TIMESTAMP NOT NULL,
    collected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- Content
    title TEXT NOT NULL,
    description TEXT,
    source TEXT NOT NULL,
    url TEXT UNIQUE,
    author TEXT,
    
    -- Sentiment analysis
    sentiment_score REAL,  -- -1 (negative) to 1 (positive)
    sentiment_label TEXT CHECK (sentiment_label IN ('positive', 'negative', 'neutral')),
    confidence REAL CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Metadata (JSON as TEXT in SQLite)
    entity_tags TEXT,  -- JSON array
    keywords TEXT,     -- JSON array
    is_breaking INTEGER DEFAULT 0 CHECK (is_breaking IN (0, 1)),
    impact_score REAL,
    
    -- Raw data
    raw_content TEXT,  -- JSON
    
    CHECK (sentiment_score >= -1 AND sentiment_score <= 1)
);

-- Indexes for news events
CREATE INDEX IF NOT EXISTS idx_news_events_market_time 
    ON news_events(market_id, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_events_source_time 
    ON news_events(source, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_news_events_breaking 
    ON news_events(is_breaking, published_at DESC) 
    WHERE is_breaking = 1;

CREATE INDEX IF NOT EXISTS idx_news_events_collected 
    ON news_events(collected_at DESC);

-- ============================================
-- SOCIAL SENTIMENT TABLE
-- ============================================
CREATE TABLE IF NOT EXISTS social_sentiment (
    id TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
    market_id TEXT REFERENCES markets(id),
    
    -- Source info
    source TEXT NOT NULL CHECK (source IN ('reddit', 'twitter', 'discord', 'telegram')),
    post_id TEXT NOT NULL,
    subreddit TEXT,
    thread_id TEXT,
    
    -- Timestamps
    timestamp TIMESTAMP NOT NULL,
    collected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    
    -- Content
    content TEXT,
    title TEXT,
    url TEXT,
    
    -- Sentiment analysis
    sentiment_score REAL CHECK (sentiment_score >= -1 AND sentiment_score <= 1),
    sentiment_label TEXT CHECK (sentiment_label IN ('positive', 'negative', 'neutral')),
    confidence REAL CHECK (confidence >= 0 AND confidence <= 1),
    
    -- Engagement metrics
    engagement_score REAL,
    comment_count INTEGER DEFAULT 0,
    share_count INTEGER DEFAULT 0,
    
    -- Author info
    author TEXT,
    author_karma INTEGER,
    is_influential INTEGER DEFAULT 0 CHECK (is_influential IN (0, 1)),
    
    -- Special features
    has_rockets INTEGER DEFAULT 0,
    mentions_buy INTEGER DEFAULT 0 CHECK (mentions_buy IN (0, 1)),
    mentions_sell INTEGER DEFAULT 0 CHECK (mentions_sell IN (0, 1)),
    is_dd INTEGER DEFAULT 0 CHECK (is_dd IN (0, 1)),
    is_yolo INTEGER DEFAULT 0 CHECK (is_yolo IN (0, 1)),
    
    -- Metadata
    metadata TEXT,  -- JSON
    
    UNIQUE(source, post_id)
);

-- Indexes for social sentiment
CREATE INDEX IF NOT EXISTS idx_social_sentiment_market_time 
    ON social_sentiment(market_id, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_source_time 
    ON social_sentiment(source, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_collected 
    ON social_sentiment(collected_at DESC);

CREATE INDEX IF NOT EXISTS idx_social_sentiment_engagement 
    ON social_sentiment(engagement_score DESC);

-- ============================================
-- SENTIMENT SUMMARY VIEW (Not materialized in SQLite)
-- ============================================
CREATE VIEW IF NOT EXISTS sentiment_summary AS
SELECT
    market_id,
    source,
    DATETIME(STRFTIME('%Y-%m-%d %H:00:00', timestamp)) AS hour,
    AVG(sentiment_score) AS avg_sentiment,
    -- STDDEV not available in SQLite, use approximation
    AVG((sentiment_score - (SELECT AVG(sentiment_score) FROM social_sentiment s2 
         WHERE s2.market_id = s1.market_id AND s2.source = s1.source)) * 
        (sentiment_score - (SELECT AVG(sentiment_score) FROM social_sentiment s2 
         WHERE s2.market_id = s1.market_id AND s2.source = s1.source))) AS sentiment_volatility,
    SUM(engagement_score) AS total_engagement,
    COUNT(*) AS mention_count,
    SUM(CASE WHEN sentiment_label = 'positive' THEN 1 ELSE 0 END) AS positive_count,
    SUM(CASE WHEN sentiment_label = 'negative' THEN 1 ELSE 0 END) AS negative_count,
    SUM(CASE WHEN sentiment_label = 'neutral' THEN 1 ELSE 0 END) AS neutral_count,
    MAX(timestamp) AS latest_mention
FROM social_sentiment s1
WHERE timestamp > DATETIME('now', '-7 days')
GROUP BY market_id, source, STRFTIME('%Y-%m-%d %H:00:00', timestamp);

-- ============================================
-- NEWS IMPACT SUMMARY VIEW
-- ============================================
CREATE VIEW IF NOT EXISTS news_impact_summary AS
SELECT
    market_id,
    source,
    DATETIME(STRFTIME('%Y-%m-%d %H:00:00', published_at)) AS hour,
    COUNT(*) AS article_count,
    AVG(sentiment_score) AS avg_sentiment,
    AVG(impact_score) AS avg_impact,
    SUM(CASE WHEN is_breaking = 1 THEN 1 ELSE 0 END) AS breaking_count,
    MAX(published_at) AS latest_article
FROM news_events
WHERE published_at > DATETIME('now', '-7 days')
GROUP BY market_id, source, STRFTIME('%Y-%m-%d %H:00:00', published_at);

-- ============================================
-- TRENDING MARKETS VIEW
-- ============================================
CREATE VIEW IF NOT EXISTS trending_markets AS
SELECT
    market_id,
    SUM(mention_count) AS total_mentions,
    AVG(avg_sentiment) AS avg_sentiment,
    SUM(total_engagement) AS total_engagement,
    COUNT(DISTINCT source) AS source_count,
    MAX(latest_mention) AS latest_mention,
    -- Trend score calculation
    (
        SUM(mention_count) * 
        (1 + COALESCE(SUM(total_engagement), 0) / 1000.0) *
        (1 + (JULIANDAY('now') - JULIANDAY(MAX(latest_mention))) * 24.0)
    ) AS trend_score
FROM sentiment_summary
WHERE hour > DATETIME('now', '-24 hours')
GROUP BY market_id
HAVING SUM(mention_count) >= 5
ORDER BY trend_score DESC;

COMMIT;
