-- Migration 081: Fix portfolio_correlations constraint naming
--
-- PROBLEM: Migration 024 created an unnamed UNIQUE constraint, but the code
-- expects a named constraint "uq_portfolio_correlation" for ON CONFLICT clauses.
--
-- Error: constraint "uq_portfolio_correlation" for table "portfolio_correlations" does not exist
--
-- FIX: Drop the unnamed constraint and add a properly named one.

-- PostgreSQL auto-generates constraint names when not specified
-- Common format: {table}_{columns}_key
-- We'll drop all possible auto-generated names, then add the correct one

-- Drop old unnamed constraints (IF EXISTS to handle various PostgreSQL versions)
DO $$
BEGIN
    -- Try the most common auto-generated constraint name
    IF EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE table_name = 'portfolio_correlations'
          AND constraint_name LIKE 'portfolio_correlations_%key'
          AND constraint_type = 'UNIQUE'
    ) THEN
        EXECUTE (
            SELECT 'ALTER TABLE portfolio_correlations DROP CONSTRAINT ' || constraint_name || ';'
            FROM information_schema.table_constraints
            WHERE table_name = 'portfolio_correlations'
              AND constraint_name LIKE 'portfolio_correlations_%key'
              AND constraint_type = 'UNIQUE'
            LIMIT 1
        );
    END IF;
EXCEPTION
    WHEN OTHERS THEN
        RAISE NOTICE 'Could not drop old constraint: %', SQLERRM;
END $$;

-- Clean up duplicate data before adding constraint
-- Keep only the most recent correlation for each (position_id_1, position_id_2, lookback_hours) tuple
DO $$
DECLARE
    deleted_count INT;
BEGIN
    WITH duplicates AS (
        SELECT id,
               ROW_NUMBER() OVER (
                   PARTITION BY position_id_1, position_id_2, lookback_hours
                   ORDER BY calculation_timestamp DESC
               ) as rn
        FROM portfolio_correlations
    )
    DELETE FROM portfolio_correlations
    WHERE id IN (
        SELECT id FROM duplicates WHERE rn > 1
    );

    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RAISE NOTICE 'Cleaned up % duplicate correlation entries', deleted_count;
END $$;

-- Add the properly named constraint
-- Use IF NOT EXISTS-style logic via DO block
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE table_name = 'portfolio_correlations'
          AND constraint_name = 'uq_portfolio_correlation'
    ) THEN
        ALTER TABLE portfolio_correlations
        ADD CONSTRAINT uq_portfolio_correlation
        UNIQUE (position_id_1, position_id_2, lookback_hours);

        RAISE NOTICE 'Added constraint uq_portfolio_correlation';
    ELSE
        RAISE NOTICE 'Constraint uq_portfolio_correlation already exists';
    END IF;
END $$;

-- Verify the constraint exists
DO $$
DECLARE
    constraint_count INT;
BEGIN
    SELECT COUNT(*) INTO constraint_count
    FROM information_schema.table_constraints
    WHERE table_name = 'portfolio_correlations'
      AND constraint_name = 'uq_portfolio_correlation';

    IF constraint_count = 0 THEN
        RAISE EXCEPTION 'Constraint uq_portfolio_correlation was not created successfully';
    ELSE
        RAISE NOTICE 'Verification successful: uq_portfolio_correlation exists';
    END IF;
END $$;
