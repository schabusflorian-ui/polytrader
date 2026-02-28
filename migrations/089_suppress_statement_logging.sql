-- Migration 089: Suppress PostgreSQL statement logging
--
-- Railway may have log_statement = 'mod' at server level, which logs every
-- INSERT/UPDATE/DELETE including full SQL text and parameters. With batch
-- inserts (e.g., market_flow_metrics writing 280 rows × 20 columns), this
-- generates massive log entries that Railway surfaces as "errors".
--
-- This sets log_statement = 'none' at database level, overriding the server
-- setting. Statements that cause actual ERRORs are still logged via
-- log_min_error_statement (defaults to 'error'), so real problems remain visible.
--
-- Also ensures the unique index on market_flow_metrics exists for ON CONFLICT.
--
-- Depends on: 087_suppress_postgres_log_noise.sql

DO $$
BEGIN
    EXECUTE format('ALTER DATABASE %I SET log_statement = ''none''', current_database());
    -- Disable parallel query workers: Railway's shared_buffers=128MB instance
    -- doesn't have enough shared memory for parallel workers, causing
    -- "could not attach to dynamic shared area" errors.
    EXECUTE format('ALTER DATABASE %I SET max_parallel_workers_per_gather = 0', current_database());
    RAISE NOTICE 'Statement logging suppressed, parallel workers disabled';
EXCEPTION
    WHEN insufficient_privilege THEN
        RAISE NOTICE 'Cannot alter database settings (insufficient privileges) - skipping';
    WHEN OTHERS THEN
        RAISE NOTICE 'Cannot alter database settings: % - skipping', SQLERRM;
END
$$;

-- Ensure unique index exists for ON CONFLICT (market_id, outcome_id, timestamp)
-- This was created by bootstrap scripts but may be missing in some environments.
CREATE UNIQUE INDEX IF NOT EXISTS idx_flow_market_outcome_time
    ON market_flow_metrics (market_id, outcome_id, timestamp);
