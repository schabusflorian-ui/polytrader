-- Migration: Add alt data cache and sentiment history tables
-- Description: Enables caching of external data (news, social, on-chain, economic, events)

-- Alt data cache table
CREATE TABLE IF NOT EXISTS alt_data_cache (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    data_type VARCHAR(50) NOT NULL,  -- 'news', 'social', 'onchain', 'economic', 'events'
    data JSONB NOT NULL,
    last_updated TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP WITH TIME ZONE,
    UNIQUE(market_id, data_type)
);

CREATE INDEX IF NOT EXISTS idx_alt_data_market_type ON alt_data_cache (market_id, data_type);
CREATE INDEX IF NOT EXISTS idx_alt_data_expires ON alt_data_cache (expires_at);

-- Sentiment history table
CREATE TABLE IF NOT EXISTS sentiment_history (
    id SERIAL PRIMARY KEY,
    market_id VARCHAR(255) NOT NULL,
    source VARCHAR(50) NOT NULL,  -- 'news', 'twitter', 'reddit'
    sentiment_score NUMERIC(5, 4) NOT NULL,
    volume INTEGER DEFAULT 0,
    timestamp TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sentiment_market_timestamp ON sentiment_history (market_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_sentiment_source ON sentiment_history (source, timestamp DESC);

-- Add comments
COMMENT ON TABLE alt_data_cache IS 'Cache for external data sources (news, social, on-chain, economic, events)';
COMMENT ON TABLE sentiment_history IS 'Historical sentiment data for trend analysis';
COMMENT ON COLUMN alt_data_cache.data_type IS 'Type of alt data: news, social, onchain, economic, events';
COMMENT ON COLUMN sentiment_history.source IS 'Data source: news, twitter, reddit, etc.';
