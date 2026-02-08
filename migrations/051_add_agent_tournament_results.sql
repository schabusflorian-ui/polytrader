-- Migration 051: Agent Tournament Results
-- Stores agent bundle tournament results for tracking and historical analysis

-- ============================================================================
-- Agent Tournament Results
-- ============================================================================
-- Main tournament metadata
CREATE TABLE IF NOT EXISTS agent_tournament_results (
    id SERIAL PRIMARY KEY,
    tournament_id TEXT UNIQUE NOT NULL,
    run_date TIMESTAMPTZ NOT NULL,
    start_date TIMESTAMPTZ NOT NULL,
    end_date TIMESTAMPTZ NOT NULL,

    -- Tournament configuration
    initial_capital DECIMAL(20, 6) NOT NULL,
    bundles_entered INTEGER NOT NULL,
    bundles_completed INTEGER NOT NULL,
    total_run_time_seconds DECIMAL(10, 2),

    -- Summary statistics
    avg_sharpe DECIMAL(10, 4),
    avg_return DECIMAL(10, 2),
    best_bundle TEXT,
    worst_bundle TEXT,

    -- Top performers
    top_3 TEXT[],
    bottom_3 TEXT[],

    -- Full results (JSON for detailed analysis)
    full_results JSONB,

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_tournament_run_date ON agent_tournament_results(run_date DESC);
CREATE INDEX IF NOT EXISTS idx_agent_tournament_best_bundle ON agent_tournament_results(best_bundle);

-- ============================================================================
-- Agent Bundle Scores (per tournament)
-- ============================================================================
-- Individual bundle performance in each tournament
CREATE TABLE IF NOT EXISTS agent_bundle_tournament_scores (
    id SERIAL PRIMARY KEY,
    tournament_id TEXT NOT NULL REFERENCES agent_tournament_results(tournament_id) ON DELETE CASCADE,
    bundle_name TEXT NOT NULL,

    -- Bundle metadata
    specialization TEXT NOT NULL,
    num_strategies INTEGER NOT NULL,
    num_successful INTEGER NOT NULL,
    num_failed INTEGER NOT NULL,

    -- Aggregated performance
    sharpe_ratio DECIMAL(10, 4),
    total_return_pct DECIMAL(10, 2),
    max_drawdown_pct DECIMAL(10, 2),
    win_rate DECIMAL(5, 2),
    total_trades INTEGER,
    profit_factor DECIMAL(10, 4),
    sortino_ratio DECIMAL(10, 4),
    composite_score DECIMAL(10, 4),

    -- Ranking
    rank INTEGER NOT NULL,

    -- Individual strategy results
    strategy_breakdown JSONB,

    -- Timing
    run_time_seconds DECIMAL(10, 2),

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_bundle_scores_tournament ON agent_bundle_tournament_scores(tournament_id);
CREATE INDEX IF NOT EXISTS idx_bundle_scores_bundle ON agent_bundle_tournament_scores(bundle_name);
CREATE INDEX IF NOT EXISTS idx_bundle_scores_rank ON agent_bundle_tournament_scores(tournament_id, rank);
CREATE INDEX IF NOT EXISTS idx_bundle_scores_composite ON agent_bundle_tournament_scores(composite_score DESC);

-- ============================================================================
-- Strategy Performance (per bundle, per tournament)
-- ============================================================================
-- Individual strategy results within each bundle
CREATE TABLE IF NOT EXISTS strategy_tournament_performance (
    id SERIAL PRIMARY KEY,
    tournament_id TEXT NOT NULL REFERENCES agent_tournament_results(tournament_id) ON DELETE CASCADE,
    bundle_name TEXT NOT NULL,
    strategy_name TEXT NOT NULL,

    -- Performance metrics
    sharpe_ratio DECIMAL(10, 4),
    total_return_pct DECIMAL(10, 2),
    max_drawdown_pct DECIMAL(10, 2),
    win_rate DECIMAL(5, 2),
    total_trades INTEGER,
    profit_factor DECIMAL(10, 4),
    sortino_ratio DECIMAL(10, 4),

    -- Execution
    run_time_seconds DECIMAL(10, 2),
    error TEXT,

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_strategy_perf_tournament ON strategy_tournament_performance(tournament_id);
CREATE INDEX IF NOT EXISTS idx_strategy_perf_bundle ON strategy_tournament_performance(bundle_name);
CREATE INDEX IF NOT EXISTS idx_strategy_perf_strategy ON strategy_tournament_performance(strategy_name);

-- ============================================================================
-- Tournament-Triggered Claude Decisions
-- ============================================================================
-- Links tournament results to Claude AI decisions made based on those results
CREATE TABLE IF NOT EXISTS tournament_claude_decisions (
    id SERIAL PRIMARY KEY,
    tournament_id TEXT NOT NULL REFERENCES agent_tournament_results(tournament_id) ON DELETE CASCADE,
    bundle_name TEXT NOT NULL,
    decision_id INTEGER REFERENCES claude_agent_decisions(id) ON DELETE SET NULL,

    -- Decision context
    tournament_rank INTEGER,
    tournament_sharpe DECIMAL(10, 4),

    -- Recommendation
    recommendation TEXT,  -- promote|retire|reoptimize|continue
    confidence DECIMAL(5, 4),

    -- Metadata
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tournament_claude_tournament ON tournament_claude_decisions(tournament_id);
CREATE INDEX IF NOT EXISTS idx_tournament_claude_bundle ON tournament_claude_decisions(bundle_name);

-- ============================================================================
-- Migration Complete
-- ============================================================================
