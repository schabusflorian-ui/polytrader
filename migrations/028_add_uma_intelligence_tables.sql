-- Migration: Add UMA Resolution Intelligence Tables
-- Description: Tables for tracking UMA disputes, voters, and resolution risk
-- Date: 2026-01-19

-- ============================================================================
-- UMA Disputes Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_disputes (
    dispute_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    disputed_at TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ,
    
    -- Parties and outcomes
    disputer_address TEXT,
    original_outcome TEXT,
    disputed_outcome TEXT,
    final_outcome TEXT,
    bond_amount NUMERIC,
    
    -- Status
    status TEXT NOT NULL,  -- 'active', 'voting', 'resolved'
    voting_ends_at TIMESTAMPTZ,
    
    -- Vote tallies
    total_votes_for NUMERIC DEFAULT 0,
    total_votes_against NUMERIC DEFAULT 0,
    votes_revealed INTEGER DEFAULT 0,
    votes_unrevealed INTEGER DEFAULT 0,
    
    -- Evidence
    evidence_for TEXT,
    evidence_against TEXT,
    
    -- Metadata
    metadata JSONB,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for disputes
CREATE INDEX IF NOT EXISTS idx_uma_disputes_market ON uma_disputes(market_id);
CREATE INDEX IF NOT EXISTS idx_uma_disputes_status ON uma_disputes(status);
CREATE INDEX IF NOT EXISTS idx_uma_disputes_disputed_at ON uma_disputes(disputed_at DESC);
CREATE INDEX IF NOT EXISTS idx_uma_disputes_voting_ends ON uma_disputes(voting_ends_at) WHERE voting_ends_at IS NOT NULL;

-- ============================================================================
-- UMA Votes Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_votes (
    vote_id TEXT PRIMARY KEY,
    dispute_id TEXT NOT NULL REFERENCES uma_disputes(dispute_id) ON DELETE CASCADE,
    voter_address TEXT NOT NULL,
    
    -- Timing
    voted_at TIMESTAMPTZ NOT NULL,
    revealed_at TIMESTAMPTZ,
    
    -- Vote details
    vote_direction TEXT,  -- 'for', 'against'
    vote_amount NUMERIC,
    is_revealed BOOLEAN DEFAULT false,
    was_with_majority BOOLEAN,
    outcome TEXT,  -- 'won', 'lost'
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for votes
CREATE INDEX IF NOT EXISTS idx_uma_votes_dispute ON uma_votes(dispute_id);
CREATE INDEX IF NOT EXISTS idx_uma_votes_voter ON uma_votes(voter_address);
CREATE INDEX IF NOT EXISTS idx_uma_votes_voted_at ON uma_votes(voted_at DESC);
CREATE INDEX IF NOT EXISTS idx_uma_votes_revealed ON uma_votes(is_revealed);

-- ============================================================================
-- UMA Voters Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_voters (
    voter_address TEXT PRIMARY KEY,
    
    -- Token holdings
    uma_token_balance NUMERIC DEFAULT 0,
    voting_power FLOAT DEFAULT 0,
    
    -- Voting statistics
    total_votes_cast INTEGER DEFAULT 0,
    total_votes_revealed INTEGER DEFAULT 0,
    total_votes_won INTEGER DEFAULT 0,
    reveal_rate FLOAT DEFAULT 0,
    alignment_with_majority FLOAT DEFAULT 0,
    
    -- Classification
    is_whale BOOLEAN DEFAULT false,
    is_delegate BOOLEAN DEFAULT false,
    likely_polymarket_affiliated BOOLEAN DEFAULT false,
    
    -- Behavioral metrics
    avg_time_to_vote_seconds INTEGER,
    
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for voters
CREATE INDEX IF NOT EXISTS idx_uma_voters_whale ON uma_voters(is_whale) WHERE is_whale = true;
CREATE INDEX IF NOT EXISTS idx_uma_voters_voting_power ON uma_voters(voting_power DESC);
CREATE INDEX IF NOT EXISTS idx_uma_voters_alignment ON uma_voters(alignment_with_majority DESC);

-- ============================================================================
-- Resolution Risk Assessments Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS resolution_risk_assessments (
    id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    assessed_at TIMESTAMPTZ NOT NULL,
    
    -- Risk scores
    dispute_probability FLOAT NOT NULL,
    ambiguity_score FLOAT NOT NULL,
    controversy_level TEXT NOT NULL,  -- 'low', 'medium', 'high'
    
    -- Prediction (if disputed)
    predicted_outcome TEXT,
    outcome_confidence FLOAT DEFAULT 0,
    
    -- Risk factors and actions
    risk_factors TEXT[],
    protective_actions TEXT[],
    
    -- Detailed scores
    objectivity_score FLOAT DEFAULT 0.5,
    measurability_score FLOAT DEFAULT 0.5,
    data_availability_score FLOAT DEFAULT 0.5,
    precedent_score FLOAT DEFAULT 0.5,
    
    -- Metadata
    metadata JSONB,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for risk assessments
CREATE INDEX IF NOT EXISTS idx_risk_assessments_market ON resolution_risk_assessments(market_id);
CREATE INDEX IF NOT EXISTS idx_risk_assessments_assessed_at ON resolution_risk_assessments(assessed_at DESC);
CREATE INDEX IF NOT EXISTS idx_risk_assessments_dispute_prob ON resolution_risk_assessments(dispute_probability DESC);
CREATE INDEX IF NOT EXISTS idx_risk_assessments_controversy ON resolution_risk_assessments(controversy_level);

-- ============================================================================
-- Dispute Predictions Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_dispute_predictions (
    prediction_id TEXT PRIMARY KEY,
    dispute_id TEXT NOT NULL REFERENCES uma_disputes(dispute_id) ON DELETE CASCADE,
    predicted_at TIMESTAMPTZ NOT NULL,
    
    -- Prediction
    outcome_probabilities JSONB NOT NULL,  -- {outcome: probability}
    confidence FLOAT NOT NULL,
    
    -- Vote analysis
    revealed_vote_ratio FLOAT NOT NULL,
    unrevealed_voting_power FLOAT NOT NULL,
    
    -- Evidence analysis
    evidence_quality_for FLOAT DEFAULT 0.5,
    evidence_quality_against FLOAT DEFAULT 0.5,
    
    -- Supporting info
    key_factors TEXT[],
    risks TEXT[],
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for predictions
CREATE INDEX IF NOT EXISTS idx_dispute_predictions_dispute ON uma_dispute_predictions(dispute_id);
CREATE INDEX IF NOT EXISTS idx_dispute_predictions_predicted_at ON uma_dispute_predictions(predicted_at DESC);
CREATE INDEX IF NOT EXISTS idx_dispute_predictions_confidence ON uma_dispute_predictions(confidence DESC);

-- ============================================================================
-- Coordination Signals Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_coordination_signals (
    signal_id TEXT PRIMARY KEY,
    dispute_id TEXT NOT NULL REFERENCES uma_disputes(dispute_id) ON DELETE CASCADE,
    detected_at TIMESTAMPTZ NOT NULL,
    
    -- Coordination details
    coordinated_voters TEXT[],
    coordination_type TEXT NOT NULL,  -- 'simultaneous_votes', 'wallet_funding', 'social_signal'
    confidence FLOAT NOT NULL,
    
    -- Evidence
    evidence JSONB,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for coordination signals
CREATE INDEX IF NOT EXISTS idx_coordination_signals_dispute ON uma_coordination_signals(dispute_id);
CREATE INDEX IF NOT EXISTS idx_coordination_signals_detected_at ON uma_coordination_signals(detected_at DESC);
CREATE INDEX IF NOT EXISTS idx_coordination_signals_type ON uma_coordination_signals(coordination_type);

-- ============================================================================
-- Voter Influence History Table
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_voter_influence_history (
    id SERIAL PRIMARY KEY,
    voter_address TEXT NOT NULL REFERENCES uma_voters(voter_address) ON DELETE CASCADE,
    recorded_at TIMESTAMPTZ NOT NULL,
    
    -- Influence metrics
    influence_score FLOAT NOT NULL,
    voting_power FLOAT NOT NULL,
    alignment_with_majority FLOAT NOT NULL,
    reveal_rate FLOAT NOT NULL,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for influence history
CREATE INDEX IF NOT EXISTS idx_influence_history_voter ON uma_voter_influence_history(voter_address);
CREATE INDEX IF NOT EXISTS idx_influence_history_recorded_at ON uma_voter_influence_history(recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_influence_history_score ON uma_voter_influence_history(influence_score DESC);

-- ============================================================================
-- UMA Signals Table (for tracking UMA-based trading signals)
-- ============================================================================
CREATE TABLE IF NOT EXISTS uma_trading_signals (
    signal_id TEXT PRIMARY KEY,
    market_id TEXT NOT NULL,
    outcome_id TEXT NOT NULL,
    dispute_id TEXT REFERENCES uma_disputes(dispute_id) ON DELETE SET NULL,
    
    -- Signal details
    direction TEXT NOT NULL,  -- 'LONG', 'SHORT', 'SELL'
    confidence FLOAT NOT NULL,
    strength FLOAT NOT NULL,
    strategy_name TEXT NOT NULL,
    
    -- Reasoning
    reasoning TEXT[],
    
    -- Metadata
    metadata JSONB,
    
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for UMA signals
CREATE INDEX IF NOT EXISTS idx_uma_signals_market ON uma_trading_signals(market_id);
CREATE INDEX IF NOT EXISTS idx_uma_signals_dispute ON uma_trading_signals(dispute_id) WHERE dispute_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_uma_signals_created_at ON uma_trading_signals(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_uma_signals_strategy ON uma_trading_signals(strategy_name);

-- ============================================================================
-- Update Triggers
-- ============================================================================

-- Update updated_at timestamp for disputes
CREATE OR REPLACE FUNCTION update_uma_disputes_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_update_uma_disputes_updated_at
    BEFORE UPDATE ON uma_disputes
    FOR EACH ROW
    EXECUTE FUNCTION update_uma_disputes_updated_at();

-- Update updated_at timestamp for votes
CREATE OR REPLACE FUNCTION update_uma_votes_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_update_uma_votes_updated_at
    BEFORE UPDATE ON uma_votes
    FOR EACH ROW
    EXECUTE FUNCTION update_uma_votes_updated_at();

-- ============================================================================
-- Views for Convenience
-- ============================================================================

-- Active disputes with vote counts
CREATE OR REPLACE VIEW uma_active_disputes_summary AS
SELECT 
    d.dispute_id,
    d.market_id,
    d.status,
    d.disputed_at,
    d.voting_ends_at,
    d.total_votes_for,
    d.total_votes_against,
    CASE 
        WHEN (d.total_votes_for + d.total_votes_against) > 0 
        THEN d.total_votes_for / (d.total_votes_for + d.total_votes_against)
        ELSE 0.5
    END as vote_ratio_for,
    d.votes_revealed,
    d.votes_unrevealed,
    COUNT(DISTINCT v.vote_id) as vote_count
FROM uma_disputes d
LEFT JOIN uma_votes v ON d.dispute_id = v.dispute_id
WHERE d.status IN ('active', 'voting')
GROUP BY d.dispute_id;

-- Whale voters summary
CREATE OR REPLACE VIEW uma_whale_voters_summary AS
SELECT 
    voter_address,
    uma_token_balance,
    voting_power,
    total_votes_cast,
    total_votes_won,
    CASE 
        WHEN total_votes_cast > 0 
        THEN total_votes_won::FLOAT / total_votes_cast
        ELSE 0
    END as win_rate,
    reveal_rate,
    alignment_with_majority,
    is_delegate,
    likely_polymarket_affiliated
FROM uma_voters
WHERE is_whale = true
ORDER BY voting_power DESC;

-- High risk markets
CREATE OR REPLACE VIEW high_risk_markets AS
SELECT 
    rra.market_id,
    rra.assessed_at,
    rra.dispute_probability,
    rra.ambiguity_score,
    rra.controversy_level,
    rra.risk_factors,
    rra.protective_actions,
    d.dispute_id,
    d.status as dispute_status
FROM resolution_risk_assessments rra
LEFT JOIN uma_disputes d ON rra.market_id = d.market_id AND d.status IN ('active', 'voting')
WHERE rra.dispute_probability >= 0.7 OR rra.ambiguity_score >= 0.7
ORDER BY rra.assessed_at DESC;

-- ============================================================================
-- Comments
-- ============================================================================

COMMENT ON TABLE uma_disputes IS 'UMA oracle disputes for Polymarket markets';
COMMENT ON TABLE uma_votes IS 'Individual votes cast in UMA disputes';
COMMENT ON TABLE uma_voters IS 'UMA voter profiles and behavioral patterns';
COMMENT ON TABLE resolution_risk_assessments IS 'Resolution risk assessments for markets';
COMMENT ON TABLE uma_dispute_predictions IS 'Predictions for active dispute outcomes';
COMMENT ON TABLE uma_coordination_signals IS 'Detected coordination between voters';
COMMENT ON TABLE uma_voter_influence_history IS 'Historical influence scores for voters';
COMMENT ON TABLE uma_trading_signals IS 'Trading signals generated from UMA intelligence';
