-- Migration 087: Suppress noisy PostgreSQL LOG messages + idle connection safety
--
-- Railway's log system classifies ALL PostgreSQL stdout as "error" severity,
-- generating tens of thousands of false alarms from routine checkpoint and
-- connection lifecycle messages. These are PostgreSQL LOG level, not actual errors.
--
-- This migration:
-- 1. Sets log_min_messages to 'warning' so only actual problems are logged
-- 2. Disables log_disconnections to suppress "Connection reset by peer" messages
-- 3. Sets idle_in_transaction_session_timeout to kill stuck transactions (60s)
--
-- Actual WARNING, ERROR, FATAL, and PANIC messages will still appear.
-- If Railway doesn't allow ALTER DATABASE SET, this will fail gracefully.

DO $$
BEGIN
    EXECUTE format('ALTER DATABASE %I SET log_min_messages = ''warning''', current_database());
    EXECUTE format('ALTER DATABASE %I SET log_disconnections = ''off''', current_database());
    -- Kill sessions that sit idle-in-transaction for more than 60 seconds
    -- This is the safety net for connection leaks: if application code fails to
    -- commit/rollback, PostgreSQL will terminate the session after 60s
    EXECUTE format('ALTER DATABASE %I SET idle_in_transaction_session_timeout = ''60s''', current_database());
    RAISE NOTICE 'PostgreSQL log noise suppression and idle timeout configured successfully';
EXCEPTION
    WHEN insufficient_privilege THEN
        RAISE NOTICE 'Cannot alter database settings (insufficient privileges) - skipping';
    WHEN OTHERS THEN
        RAISE NOTICE 'Cannot alter database settings: % - skipping', SQLERRM;
END
$$;
