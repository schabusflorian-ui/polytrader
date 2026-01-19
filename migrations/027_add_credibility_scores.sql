-- Migration 027: Add credibility scores to alternative data tables
--
-- Adds credibility_score fields to news_events and social_sentiment tables
-- to enable quality-based filtering and weighting of signals.

-- Add credibility score to news events
ALTER TABLE news_events 
ADD COLUMN IF NOT EXISTS credibility_score FLOAT DEFAULT 0.5;

-- Add credibility score to social sentiment
ALTER TABLE social_sentiment 
ADD COLUMN IF NOT EXISTS author_credibility_score FLOAT DEFAULT 0.5;

-- Add quality score (calculated field for combined quality metrics)
ALTER TABLE news_events 
ADD COLUMN IF NOT EXISTS quality_score FLOAT DEFAULT 0.5;

ALTER TABLE social_sentiment 
ADD COLUMN IF NOT EXISTS quality_score FLOAT DEFAULT 0.5;

-- Create indexes for efficient filtering
CREATE INDEX IF NOT EXISTS idx_news_credibility ON news_events(credibility_score);
CREATE INDEX IF NOT EXISTS idx_news_quality ON news_events(quality_score);
CREATE INDEX IF NOT EXISTS idx_news_credibility_time ON news_events(credibility_score, published_at DESC);

CREATE INDEX IF NOT EXISTS idx_social_credibility ON social_sentiment(author_credibility_score);
CREATE INDEX IF NOT EXISTS idx_social_quality ON social_sentiment(quality_score);
CREATE INDEX IF NOT EXISTS idx_social_credibility_time ON social_sentiment(author_credibility_score, timestamp DESC);

-- Add comment explaining the credibility scoring
COMMENT ON COLUMN news_events.credibility_score IS 'Source credibility (0.3-0.95): Tier 1=0.95, Tier 2=0.75, Tier 3=0.55, Tier 4=0.35';
COMMENT ON COLUMN social_sentiment.author_credibility_score IS 'Author credibility (0.0-1.0): Based on karma and account age';
COMMENT ON COLUMN news_events.quality_score IS 'Overall quality score (0.0-1.0): Combines credibility, engagement, and recency';
COMMENT ON COLUMN social_sentiment.quality_score IS 'Overall quality score (0.0-1.0): Combines credibility, engagement, and recency';
