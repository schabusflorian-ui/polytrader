-- Migration 030: Enhance Cross-Platform Market Matches
-- Adds detailed scoring, verification workflow, and lifecycle management

BEGIN;

-- ============================================
-- ENHANCE CROSS-PLATFORM MARKETS TABLE
-- ============================================

-- Add new scoring columns
ALTER TABLE cross_platform_markets 
ADD COLUMN IF NOT EXISTS keyword_score FLOAT CHECK (keyword_score >= 0 AND keyword_score <= 1),
ADD COLUMN IF NOT EXISTS fuzzy_score FLOAT CHECK (fuzzy_score >= 0 AND fuzzy_score <= 1),
ADD COLUMN IF NOT EXISTS semantic_score FLOAT CHECK (semantic_score >= 0 AND semantic_score <= 1),
ADD COLUMN IF NOT EXISTS entity_score FLOAT CHECK (entity_score >= 0 AND entity_score <= 1),
ADD COLUMN IF NOT EXISTS ensemble_score FLOAT CHECK (ensemble_score >= 0 AND ensemble_score <= 1);

-- Add verification workflow columns
ALTER TABLE cross_platform_markets
ADD COLUMN IF NOT EXISTS verification_status TEXT NOT NULL DEFAULT 'pending' 
    CHECK (verification_status IN ('pending', 'verified', 'rejected')),
ADD COLUMN IF NOT EXISTS verified_by TEXT,
ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;

-- Add metadata columns
ALTER TABLE cross_platform_markets
ADD COLUMN IF NOT EXISTS matched_entities TEXT[],
ADD COLUMN IF NOT EXISTS match_confidence TEXT NOT NULL DEFAULT 'low'
    CHECK (match_confidence IN ('high', 'medium', 'low'));

-- Add lifecycle management columns
ALTER TABLE cross_platform_markets
ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT true,
ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
ADD COLUMN IF NOT EXISTS deactivated_at TIMESTAMPTZ,
ADD COLUMN IF NOT EXISTS deactivation_reason TEXT;

-- Add notes field
ALTER TABLE cross_platform_markets
ADD COLUMN IF NOT EXISTS notes TEXT;

-- ============================================
-- ADD INDEXES FOR NEW COLUMNS
-- ============================================

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_verification 
    ON cross_platform_markets(verification_status);

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_active 
    ON cross_platform_markets(is_active) WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_confidence 
    ON cross_platform_markets(match_confidence, ensemble_score DESC);

CREATE INDEX IF NOT EXISTS idx_cross_platform_markets_updated 
    ON cross_platform_markets(updated_at DESC);

-- ============================================
-- CREATE UPDATED_AT TRIGGER
-- ============================================

CREATE OR REPLACE FUNCTION update_cross_platform_markets_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_update_cross_platform_markets_updated_at 
    ON cross_platform_markets;

CREATE TRIGGER trigger_update_cross_platform_markets_updated_at
    BEFORE UPDATE ON cross_platform_markets
    FOR EACH ROW
    EXECUTE FUNCTION update_cross_platform_markets_updated_at();

-- ============================================
-- ADD COMMENTS FOR DOCUMENTATION
-- ============================================

COMMENT ON COLUMN cross_platform_markets.keyword_score IS 'Keyword overlap score (0-1)';
COMMENT ON COLUMN cross_platform_markets.fuzzy_score IS 'Fuzzy string matching score (0-1)';
COMMENT ON COLUMN cross_platform_markets.semantic_score IS 'Semantic similarity score from sentence transformers (0-1)';
COMMENT ON COLUMN cross_platform_markets.entity_score IS 'Named entity overlap score (0-1)';
COMMENT ON COLUMN cross_platform_markets.ensemble_score IS 'Weighted ensemble score of all matching methods (0-1)';
COMMENT ON COLUMN cross_platform_markets.verification_status IS 'Manual verification status: pending, verified, or rejected';
COMMENT ON COLUMN cross_platform_markets.match_confidence IS 'Confidence level: high (>0.9), medium (0.75-0.9), low (<0.75)';
COMMENT ON COLUMN cross_platform_markets.is_active IS 'Whether this match is currently active for arbitrage detection';

COMMIT;
