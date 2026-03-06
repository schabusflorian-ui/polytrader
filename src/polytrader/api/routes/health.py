"""
Health check and system status endpoints.

Provides comprehensive health checks for all system components,
including database circuit breaker status.
"""

from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from datetime import datetime, timezone

from polytrader.core.cache import CacheHealthCheck, is_redis_cache
from polytrader.core.circuit_breaker import get_circuit_breaker
from polytrader.core.database_circuit_breaker import (
    DatabaseHealthCheck,
    get_db_circuit_breaker,
)
from polytrader.core.latency_tracker import get_e2e_latency_tracker, get_latency_tracker
from polytrader.core.logging import get_logger
from polytrader.core.rate_limiter import _RATE_LIMITER_REGISTRY
from polytrader.data.storage import get_database

logger = get_logger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


def _check_ohlcv_freshness(database) -> dict:
    """Check OHLCV data freshness. Data older than 30 min = stale, >2 hours = dead.

    Age is computed in SQL (NOW() - MAX(timestamp)) to avoid timezone
    mismatches between the DB server and Python process.
    """
    with database.session() as session:
        row = session.execute(
            text(
                "SELECT MAX(timestamp), "
                "EXTRACT(EPOCH FROM (NOW() - MAX(timestamp))) / 60.0 AS age_minutes "
                "FROM ohlcv_bars WHERE timeframe = '5m'"
            )
        ).fetchone()

    if not row or not row[0] or row[1] is None:
        return {"status": "unknown", "latest_bar": None, "age_minutes": None}

    latest = row[0]
    age_minutes = round(float(row[1]), 1)

    if age_minutes <= 30:
        status = "fresh"
    elif age_minutes <= 120:
        status = "stale"
    else:
        status = "dead"

    return {"status": status, "latest_bar": str(latest), "age_minutes": age_minutes}


class HealthStatus(BaseModel):
    """Health status response."""
    
    status: str  # "healthy", "degraded", "unhealthy"
    database: str
    gamma_api: str
    clob_api: str
    data_api: str
    websocket: str
    details: dict


class ComponentHealth(BaseModel):
    """Individual component health."""
    
    status: str
    message: str
    circuit_breaker_state: Optional[str] = None


@router.get("/", response_model=HealthStatus)
async def health_check():
    """Comprehensive health check for all system components.
    
    Returns:
        HealthStatus with overall status and component details.
    """
    components = {}
    details = {}
    
    # Check database (including circuit breaker)
    try:
        db = get_database()
        pool_status = db.get_pool_status()
        db_health_check = DatabaseHealthCheck(database=db)
        cb_status = db_health_check.get_status()
        
        pool_healthy = pool_status["utilization"] < 0.9
        cb_healthy = cb_status["healthy"]
        
        if pool_healthy and cb_healthy:
            components["database"] = "healthy"
        elif not cb_healthy:
            components["database"] = "unhealthy"
            details["database_circuit_breaker"] = cb_status["circuit_state"]
        else:
            components["database"] = "degraded"
            details["database_pool_utilization"] = pool_status["utilization"]
    except Exception as e:
        logger.error("database_health_check_failed", error=str(e))
        components["database"] = "unhealthy"
        details["database_error"] = str(e)
    
    # Check API circuit breakers
    for api_name in ["gamma_api", "clob_api", "data_api", "websocket"]:
        try:
            cb = get_circuit_breaker(api_name)
            state = cb.get_state()
            if state.state.value == "closed":
                components[api_name] = "healthy"
            elif state.state.value == "half_open":
                components[api_name] = "degraded"
            else:
                components[api_name] = "unhealthy"
        except (KeyError, AttributeError, ValueError) as e:
            # Circuit breaker not initialized yet
            logger.debug("circuit_breaker_not_initialized", api_name=api_name, error=str(e))
            components[api_name] = "unknown"

    # Check OHLCV data freshness (catches silent pipeline failures)
    try:
        freshness = _check_ohlcv_freshness(db)
        details["data_freshness"] = freshness
        if freshness["status"] == "dead":
            components["data_freshness"] = "unhealthy"
        elif freshness["status"] == "stale":
            components["data_freshness"] = "degraded"
        else:
            components["data_freshness"] = "healthy"
    except Exception as e:
        logger.error("data_freshness_check_failed", error=str(e))
        components["data_freshness"] = "unknown"

    # Determine overall status
    if all(status == "healthy" for status in components.values() if status != "unknown"):
        overall_status = "healthy"
    elif any(status == "unhealthy" for status in components.values()):
        overall_status = "unhealthy"
    else:
        overall_status = "degraded"

    details["message"] = f"System is {overall_status}"
    
    return HealthStatus(
        status=overall_status,
        database=components["database"],
        gamma_api=components["gamma_api"],
        clob_api=components["clob_api"],
        data_api=components["data_api"],
        websocket=components["websocket"],
        details=details,
    )


@router.get("/data-freshness")
async def data_freshness():
    """OHLCV data freshness check.

    Returns the age of the most recent OHLCV bar. If data is older than
    30 minutes, the pipeline is likely broken.

    Status values:
    - fresh: < 30 minutes old
    - stale: 30 min to 2 hours old
    - dead: > 2 hours old (pipeline is down)
    """
    try:
        db = get_database()
        result = _check_ohlcv_freshness(db)
        status_code = 200 if result["status"] == "fresh" else 503
        return JSONResponse(content=result, status_code=status_code)
    except Exception as e:
        logger.error("data_freshness_endpoint_failed", error=str(e))
        return JSONResponse(
            content={"status": "error", "error": str(e)},
            status_code=500,
        )


@router.get("/database")
async def database_health():
    """Database health check with connection pool and circuit breaker status.

    Returns:
        Database health details including pool metrics and circuit breaker state.
    """
    try:
        db = get_database()
        pool_status = db.get_pool_status()
        
        # Get circuit breaker status
        db_health_check = DatabaseHealthCheck(database=db)
        cb_status = db_health_check.get_status()
        
        # Determine overall status based on both pool and circuit breaker
        pool_healthy = pool_status["utilization"] < 0.9
        cb_healthy = cb_status["healthy"]
        
        if pool_healthy and cb_healthy:
            status = "healthy"
        elif not cb_healthy:
            status = "unhealthy"
        else:
            status = "degraded"
        
        return {
            "status": status,
            "pool": pool_status,
            "circuit_breaker": cb_status,
        }
    except Exception as e:
        logger.error("database_health_check_failed", error=str(e))
        return {
            "status": "unhealthy",
            "error": str(e),
        }


@router.get("/database/connections")
async def database_connections():
    """Monitor active database connections and detect idle-in-transaction issues.

    This endpoint helps identify connection leaks and idle-in-transaction
    connections that can exhaust the connection pool and cause bloat.

    Returns:
        Connection statistics including:
        - Connection states (active, idle, idle in transaction)
        - Idle-in-transaction connection details (PID, duration, query preview)
        - Connection pool utilization
        - Alert severity (ok/warning/critical)
    """
    try:
        db = get_database()

        with db.engine.connect() as conn:
            # Get connection states summary
            result = conn.execute(text("""
                SELECT
                    state,
                    COUNT(*) as count,
                    MAX(EXTRACT(EPOCH FROM (NOW() - state_change))) as max_duration_sec
                FROM pg_stat_activity
                WHERE datname = current_database()
                  AND pid != pg_backend_pid()
                GROUP BY state
            """)).fetchall()

            states = {
                row[0]: {
                    "count": row[1],
                    "max_duration_sec": float(row[2]) if row[2] else 0
                }
                for row in result
            }

            # Get idle-in-transaction connections (the problem!)
            idle_in_tx_result = conn.execute(text("""
                SELECT
                    pid,
                    usename,
                    application_name,
                    state,
                    EXTRACT(EPOCH FROM (NOW() - state_change)) as duration_sec,
                    EXTRACT(EPOCH FROM (NOW() - query_start)) as query_age_sec,
                    LEFT(query, 100) as query_preview
                FROM pg_stat_activity
                WHERE state = 'idle in transaction'
                  AND datname = current_database()
                  AND pid != pg_backend_pid()
                ORDER BY state_change
            """)).fetchall()

            idle_connections = [
                {
                    "pid": row[0],
                    "user": row[1],
                    "app": row[2],
                    "duration_sec": float(row[4]) if row[4] else 0,
                    "query_age_sec": float(row[5]) if row[5] else 0,
                    "query_preview": row[6]
                }
                for row in idle_in_tx_result
            ]

            # Determine severity based on idle-in-transaction count
            idle_count = len(idle_connections)
            if idle_count > 5:
                severity = "critical"
                alert = f"CRITICAL: {idle_count} idle-in-transaction connections detected!"
            elif idle_count > 0:
                severity = "warning"
                alert = f"WARNING: {idle_count} idle-in-transaction connection(s) detected"
            else:
                severity = "ok"
                alert = None

            max_idle_duration = max([c["duration_sec"] for c in idle_connections], default=0)

            # Get pool status
            pool_status = db.get_pool_status()

            return {
                "status": severity,
                "connection_states": states,
                "pool": pool_status,
                "idle_in_transaction": {
                    "count": idle_count,
                    "max_duration_sec": max_idle_duration,
                    "connections": idle_connections
                },
                "alert": alert,
                "recommendations": [
                    "Check application code for unclosed database sessions",
                    "Look for long-running transactions without commits",
                    "Review FastAPI endpoint exception handling"
                ] if idle_count > 0 else []
            }

    except Exception as e:
        logger.error("connection_monitoring_failed", error=str(e), exc_info=True)
        return {
            "status": "error",
            "error": str(e)
        }


@router.get("/apis")
async def apis_health():
    """API health check for all external APIs.

    Returns:
        Health status for each API with circuit breaker states.
    """
    api_status = {}
    
    for api_name in ["gamma_api", "clob_api", "data_api", "websocket"]:
        try:
            cb = get_circuit_breaker(api_name)
            state = cb.get_state()
            api_status[api_name] = {
                "status": "healthy" if state.state.value == "closed" else "degraded",
                "circuit_breaker_state": state.state.value,
                "failure_count": state.failure_count,
                "last_failure_time": state.last_failure_time.isoformat() if state.last_failure_time else None,
            }
        except Exception as e:
            api_status[api_name] = {
                "status": "unknown",
                "error": str(e),
            }
    
    return api_status


@router.get("/ready")
async def readiness_check():
    """Kubernetes-style readiness probe.

    Returns 200 if system is ready to accept traffic.
    Returns 503 if system is not ready (for proper load balancer behavior).

    CRITICAL: Uses 85% threshold to prevent pool exhaustion.
    """
    try:
        db = get_database()
        pool_status = db.get_pool_status()

        # CRITICAL: Alert at 85% to prevent exhaustion (not 100%)
        # With overflow, utilization can exceed 100% but at that point we're in trouble
        if pool_status["utilization"] > 0.85:
            logger.warning(
                "connection_pool_near_capacity",
                utilization=pool_status["utilization"],
                active=pool_status.get("active", 0),
                pool_size=pool_status.get("pool_size", 0),
            )
            return JSONResponse(
                status_code=503,
                content={
                    "ready": False,
                    "reason": f"Connection pool at {pool_status['utilization']:.0%} capacity",
                    "utilization": pool_status["utilization"],
                }
            )

        # Quick database health check
        try:
            with db.engine.connect() as conn:
                conn.execute(text("SELECT 1")).fetchone()
        except Exception as db_error:
            logger.error("database_not_ready", error=str(db_error))
            return JSONResponse(
                status_code=503,
                content={"ready": False, "reason": f"Database error: {str(db_error)}"}
            )

        return {"ready": True, "utilization": pool_status["utilization"]}
    except Exception as e:
        logger.error("readiness_check_failed", error=str(e))
        return JSONResponse(
            status_code=503,
            content={"ready": False, "reason": str(e)}
        )


@router.get("/live")
async def liveness_check():
    """Kubernetes-style liveness probe.

    Returns 200 if application is alive and can reach the database.
    Returns 503 if application is stuck or database unreachable.

    CRITICAL: Actually checks database connectivity with timeout.
    This allows container orchestration (Railway/K8s) to restart hung containers.
    """
    try:
        db = get_database()

        # Quick database ping with 2-second timeout
        # If we can't reach the database in 2 seconds, we're likely stuck
        with db.engine.connect() as conn:
            # Use a simple query that should complete very quickly
            result = conn.execute(text("SELECT 1")).fetchone()
            if result is None or result[0] != 1:
                return JSONResponse(
                    status_code=503,
                    content={"alive": False, "error": "Database returned unexpected result"}
                )

        return {"alive": True}

    except Exception as e:
        logger.error("liveness_check_failed", error=str(e))
        return JSONResponse(
            status_code=503,
            content={"alive": False, "error": str(e)}
        )


@router.post("/migrate")
async def run_missing_migrations():
    """One-time: create missing tables (e.g. trader_composite_scores) if they don't exist.
    
    Safe to call multiple times (idempotent). Use after deploying to Railway
    when the DB was bootstrapped before these tables were added.
    
    Example:
        curl -X POST https://your-api.railway.app/health/migrate
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                conn.execute(text("""
                    CREATE TABLE IF NOT EXISTS trader_composite_scores (
                        trader_id VARCHAR(255) PRIMARY KEY REFERENCES trader_profiles(trader_id) ON DELETE CASCADE,
                        composite_score DECIMAL(10,4) NOT NULL,
                        pnl_score DECIMAL(5,2),
                        winrate_score DECIMAL(5,2),
                        roi_score DECIMAL(5,2),
                        sharpe_score DECIMAL(5,2),
                        consistency_score DECIMAL(5,2),
                        volume_score DECIMAL(5,2),
                        updated_at TIMESTAMP DEFAULT NOW()
                    )
                """))
                conn.execute(text(
                    "CREATE INDEX IF NOT EXISTS idx_composite_scores_score "
                    "ON trader_composite_scores(composite_score DESC)"
                ))
                # Add trader_profiles columns expected by API (bootstrap uses different names)
                for stmt in [
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS first_seen_timestamp TIMESTAMP DEFAULT NOW()",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS api_last_updated TIMESTAMP DEFAULT NOW()",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS is_fresh_wallet BOOLEAN DEFAULT FALSE",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS wallet_age_hours DECIMAL(10,2)",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS total_volume_traded NUMERIC(20,8)",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS total_trades INTEGER DEFAULT 0",
                    "ALTER TABLE trader_profiles ADD COLUMN IF NOT EXISTS trader_tier VARCHAR(50)",
                ]:
                    try:
                        conn.execute(text(stmt))
                    except Exception as e:
                        # Column may exist with different type - this is expected during migrations
                        logger.debug("alter_table_column_skipped", stmt=stmt[:50], error=str(e))
                # Backfill from bootstrap column names (first_seen_at, last_active_at, total_volume, trade_count, tier)
                try:
                    conn.execute(text("""
                        UPDATE trader_profiles SET
                            first_seen_timestamp = COALESCE(first_seen_timestamp, first_seen_at),
                            api_last_updated = COALESCE(api_last_updated, last_active_at),
                            total_volume_traded = COALESCE(total_volume_traded, total_volume),
                            total_trades = COALESCE(total_trades, trade_count),
                            trader_tier = COALESCE(trader_tier, tier)
                        WHERE (first_seen_at IS NOT NULL OR last_active_at IS NOT NULL OR total_volume IS NOT NULL OR trade_count IS NOT NULL OR tier IS NOT NULL)
                    """))
                except Exception as e:
                    # Schema may not have bootstrap column names - this is expected for newer schemas
                    logger.debug("backfill_bootstrap_columns_skipped", error=str(e))
                conn.commit()
            logger.info("migration_run", table="trader_composite_scores", status="ok")
            return {"ok": True, "message": "trader_composite_scores and trader_profiles columns created or updated"}
        finally:
            engine.dispose()
    except Exception as e:
        logger.error("migration_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.post("/settle-zombie")
async def settle_zombie_position():
    """Settle the 3 known zombie positions on resolved markets.

    Idempotent: positions already at qty=0 are skipped.

    curl -X POST https://your-api.railway.app/health/settle-zombie
    """
    try:
        from sqlalchemy import create_engine, text as sa_text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(
            database_url,
            connect_args={"application_name": "polytrader-settle-zombie"},
            poolclass=NullPool,
        )

        # Three zombies: (position_id, settlement_price, description)
        zombies = [
            (574, 0, "market 572473: Trump/Shelton Fed chair — outcome LOST"),
            (572, 0, "market 1435464: Pelicans vs Lakers — outcome LOST"),
            (567, 1, "market 1405340: Musk tweets 180-199 — outcome WON"),
        ]

        results = []
        try:
            with engine.connect() as conn:
                for pos_id, settle_price, desc in zombies:
                    # Check current state
                    row = conn.execute(sa_text(
                        "SELECT id, market_id, outcome_id, quantity, "
                        "outcome_token_quantity, entry_price, current_price "
                        "FROM positions WHERE id = :pid"
                    ), {"pid": pos_id}).fetchone()

                    if not row:
                        results.append({"position_id": pos_id, "status": "not_found"})
                        continue

                    qty = float(row[4] or row[3] or 0)
                    if qty == 0:
                        results.append({"position_id": pos_id, "status": "already_settled"})
                        continue

                    entry_price = float(row[5] or 0)
                    realized_pnl = (settle_price - entry_price) * qty
                    cash_credit = settle_price * qty

                    # Zero out position
                    conn.execute(sa_text(
                        "UPDATE positions SET quantity = 0, "
                        "outcome_token_quantity = CASE WHEN outcome_token_quantity IS NOT NULL THEN 0 ELSE NULL END, "
                        "current_price = :sp, updated_at = NOW() "
                        "WHERE id = :pid"
                    ), {"sp": settle_price, "pid": pos_id})

                    # Mark market resolved
                    conn.execute(sa_text(
                        "UPDATE markets SET status = 'resolved' WHERE id = :mid AND status != 'resolved'"
                    ), {"mid": row[1]})

                    # Credit account cash (only for winning outcomes)
                    if cash_credit > 0:
                        conn.execute(sa_text(
                            "UPDATE accounts SET cash = cash + :credit, updated_at = NOW() "
                            "WHERE account_id = 'default'"
                        ), {"credit": cash_credit})

                    results.append({
                        "position_id": pos_id,
                        "status": "settled",
                        "market_id": row[1],
                        "quantity": qty,
                        "entry_price": entry_price,
                        "settlement_price": settle_price,
                        "realized_pnl": round(realized_pnl, 2),
                        "cash_credit": round(cash_credit, 2),
                        "description": desc,
                    })

                conn.commit()

            logger.info("zombie_positions_settled", results=results)
            return {"ok": True, "results": results}
        finally:
            engine.dispose()
    except Exception as e:
        logger.error("zombie_settlement_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.post("/migrate-signal-dedup")
async def migrate_signal_deduplication():
    """Run migration 073: Add signal deduplication (signal_bucket column + unique constraint).

    Safe to call multiple times (idempotent via IF NOT EXISTS/IF EXISTS checks).

    Example:
        curl -X POST https://your-api.railway.app/health/migrate-signal-dedup
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        try:
            with engine.connect() as conn:
                # Step 1: Add bucket column if not exists
                conn.execute(text("""
                    ALTER TABLE signals
                    ADD COLUMN IF NOT EXISTS signal_bucket TIMESTAMP WITH TIME ZONE
                """))
                conn.commit()
                logger.info("migration_073_step1", status="column_added")

                # Step 2: Backfill existing signals (compute 5-minute bucket from timestamp)
                result = conn.execute(text("""
                    UPDATE signals
                    SET signal_bucket = date_trunc('minute', timestamp) -
                        (EXTRACT(MINUTE FROM timestamp)::int % 5) * INTERVAL '1 minute'
                    WHERE signal_bucket IS NULL
                """))
                conn.commit()
                backfilled = result.rowcount
                logger.info("migration_073_step2", status="backfilled", rows=backfilled)

                # Step 3: Remove duplicates before adding constraint (keep latest per bucket)
                result = conn.execute(text("""
                    WITH ranked AS (
                        SELECT id,
                               ROW_NUMBER() OVER (
                                   PARTITION BY market_id, outcome_id, source, signal_bucket
                                   ORDER BY timestamp DESC
                               ) as rn
                        FROM signals
                        WHERE market_id IS NOT NULL
                    )
                    DELETE FROM signals WHERE id IN (
                        SELECT id FROM ranked WHERE rn > 1
                    )
                """))
                conn.commit()
                deleted = result.rowcount
                logger.info("migration_073_step3", status="duplicates_removed", rows=deleted)

                # Step 4: Make column NOT NULL
                conn.execute(text("""
                    ALTER TABLE signals
                    ALTER COLUMN signal_bucket SET NOT NULL
                """))
                conn.commit()
                logger.info("migration_073_step4", status="not_null_set")

                # Step 5: Add unique constraint (if not exists)
                try:
                    conn.execute(text("""
                        ALTER TABLE signals
                        ADD CONSTRAINT uq_signals_market_outcome_source_bucket
                        UNIQUE (market_id, outcome_id, source, signal_bucket)
                    """))
                    conn.commit()
                    logger.info("migration_073_step5", status="constraint_added")
                except Exception as e:
                    conn.rollback()  # Rollback failed transaction to allow subsequent operations
                    if "already exists" in str(e).lower():
                        logger.info("migration_073_step5", status="constraint_exists")
                    else:
                        raise

                # Step 6: Add indexes
                for idx_name, idx_sql in [
                    ("idx_signals_bucket", "CREATE INDEX IF NOT EXISTS idx_signals_bucket ON signals(signal_bucket DESC)"),
                    ("idx_signals_market_source_bucket", "CREATE INDEX IF NOT EXISTS idx_signals_market_source_bucket ON signals(market_id, source, signal_bucket DESC)"),
                ]:
                    try:
                        conn.execute(text(idx_sql))
                        conn.commit()
                        logger.info("migration_073_step6", status="index_created", index=idx_name)
                    except Exception as e:
                        conn.rollback()  # Rollback failed transaction to allow subsequent operations
                        if "already exists" in str(e).lower():
                            logger.info("migration_073_step6", status="index_exists", index=idx_name)
                        else:
                            raise

            return {
                "ok": True,
                "message": "Migration 073 complete: signal deduplication enabled",
                "backfilled": backfilled,
                "duplicates_removed": deleted
            }
        finally:
            engine.dispose()
    except Exception as e:
        logger.error("migration_073_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.post("/seed-agents")
async def seed_agents():
    """Seed all 11 trading agents into the database.

    Safe to call multiple times (idempotent via ON CONFLICT DO UPDATE).
    Run this after deploying to Railway to initialize agents.

    Example:
        curl -X POST https://your-api.railway.app/health/seed-agents
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        try:
            # Agent configurations: (name, strategies, regime_map)
            # Strategy names must match registry exactly (43 total strategies available)
            agents = [
                # Agent 01: Value Hunter (5 strategies)
                ('agent_01', ['value_based_market_selection', 'clear_win_detection', 'mean_reversion_value_strategy', 'momentum_value_strategy', 'time_decay_value_strategy'],
                 '{"QUIET": ["value_based_market_selection", "mean_reversion_value_strategy"], "HIGH_VOLATILITY": ["clear_win_detection", "momentum_value_strategy"], "MEAN_REVERTING": ["mean_reversion_value_strategy"], "TRENDING": ["momentum_value_strategy"]}'),
                # Agent 02: Sentiment Trader (6 strategies)
                ('agent_02', ['sentiment_mean_reversion_enhanced', 'contrarian_enhanced', 'whale_following_enhanced', 'sentiment_divergence', 'contrarian_reversal', 'volatility_sentiment'],
                 '{"QUIET": ["sentiment_mean_reversion_enhanced", "sentiment_divergence"], "HIGH_VOLATILITY": ["contrarian_enhanced", "contrarian_reversal"], "TRENDING": ["whale_following_enhanced"], "MEAN_REVERTING": ["sentiment_mean_reversion_enhanced", "volatility_sentiment"]}'),
                # Agent 03: Arbitrage Specialist (4 strategies)
                ('agent_03', ['statistical_arbitrage', 'correlation_arbitrage', 'cross_platform_arbitrage', 'triangular_arbitrage'],
                 '{"QUIET": ["statistical_arbitrage", "correlation_arbitrage"], "HIGH_VOLATILITY": ["statistical_arbitrage", "triangular_arbitrage"], "TRENDING": ["correlation_arbitrage", "cross_platform_arbitrage"], "MEAN_REVERTING": ["statistical_arbitrage"]}'),
                # Agent 04: Information Edge (6 strategies)
                ('agent_04', ['information_asymmetry', 'whale_following', 'information_flow', 'predictive_orderflow', 'whale_following_enhanced', 'insider_signal'],
                 '{"QUIET": ["information_flow", "predictive_orderflow"], "HIGH_VOLATILITY": ["information_asymmetry", "insider_signal"], "TRENDING": ["whale_following", "whale_following_enhanced"], "MEAN_REVERTING": ["information_flow"]}'),
                # Agent 05: Timing Master (4 strategies)
                ('agent_05', ['temporal_pattern_strategy', 'optimal_timing_strategy', 'time_decay_strategy', 'agent_05_enhanced'],
                 '{"QUIET": ["temporal_pattern_strategy", "time_decay_strategy"], "HIGH_VOLATILITY": ["optimal_timing_strategy", "agent_05_enhanced"], "TRENDING": ["optimal_timing_strategy"], "MEAN_REVERTING": ["temporal_pattern_strategy"]}'),
                # Agent 06: Market Maker (4 strategies)
                ('agent_06', ['orderflow_strategy', 'spread_capture_strategy', 'liquidity_farming_strategy', 'bonding_strategy'],
                 '{"HIGH_VOLATILITY": ["orderflow_strategy"], "QUIET": ["spread_capture_strategy", "liquidity_farming_strategy", "bonding_strategy"], "TRENDING": ["orderflow_strategy"], "MEAN_REVERTING": ["spread_capture_strategy"]}'),
                # Agent 07: Market Efficiency (1 strategy)
                ('agent_07', ['market_efficiency_strategy'],
                 '{"QUIET": ["market_efficiency_strategy"], "HIGH_VOLATILITY": ["market_efficiency_strategy"], "TRENDING": ["market_efficiency_strategy"], "MEAN_REVERTING": ["market_efficiency_strategy"]}'),
                # Agent 08: Tail Risk / Time Decay (5 strategies)
                ('agent_08', ['tail_risk_optionality', 'tail_risk_taleb_style', 'tail_risk_vol_scaled', 'tail_risk_financed', 'favorite_overpricing'],
                 '{"QUIET": ["tail_risk_optionality", "favorite_overpricing"], "HIGH_VOLATILITY": ["tail_risk_taleb_style", "tail_risk_vol_scaled"], "TRENDING": ["tail_risk_financed"], "MEAN_REVERTING": ["tail_risk_optionality"]}'),
                # Agent 09: Systematic Portfolio (3 strategies)
                ('agent_09', ['systematic_risk_parity', 'regime_adaptive_systematic', 'thorp_quantitative'],
                 '{"QUIET": ["systematic_risk_parity", "thorp_quantitative"], "HIGH_VOLATILITY": ["regime_adaptive_systematic"], "TRENDING": ["systematic_risk_parity"], "MEAN_REVERTING": ["systematic_risk_parity"]}'),
                # Agent 10: Technical Execution (1 strategy)
                ('agent_10', ['technical_pattern_recognition'],
                 '{"QUIET": ["technical_pattern_recognition"], "HIGH_VOLATILITY": ["technical_pattern_recognition"], "TRENDING": ["technical_pattern_recognition"], "MEAN_REVERTING": ["technical_pattern_recognition"]}'),
                # Agent 15: Microstructure (2 strategies)
                ('agent_15', ['imbalance_reversion', 'informed_flow_following'],
                 '{"HIGH_VOLATILITY": ["informed_flow_following"], "QUIET": ["imbalance_reversion"], "TRENDING": ["informed_flow_following"], "MEAN_REVERTING": ["imbalance_reversion"]}'),
            ]

            deployed = 0
            with engine.connect() as conn:
                for agent_name, strategies, regime_map in agents:
                    # Convert Python list to PostgreSQL array literal
                    strategies_array = "{" + ",".join(f'"{s}"' for s in strategies) + "}"
                    conn.execute(text("""
                        INSERT INTO agent_deployment_state (
                            agent_name, agent_version, deployment_mode, lifecycle_stage,
                            active_strategy_names, current_regime, regime_strategy_map,
                            allocated_capital, initial_capital,
                            max_drawdown_trigger, current_drawdown_pct,
                            created_at, updated_at
                        ) VALUES (
                            :name, '1.0.0', 'paper', 'PAPER',
                            CAST(:strategies AS text[]), 'QUIET', CAST(:regime_map AS jsonb),
                            10000, 10000,
                            20.0, 0.0,
                            NOW(), NOW()
                        ) ON CONFLICT (agent_name) DO UPDATE SET
                            active_strategy_names = EXCLUDED.active_strategy_names,
                            regime_strategy_map = EXCLUDED.regime_strategy_map,
                            lifecycle_stage = EXCLUDED.lifecycle_stage,
                            deployment_mode = EXCLUDED.deployment_mode,
                            updated_at = NOW()
                    """), {"name": agent_name, "strategies": strategies_array, "regime_map": regime_map})
                    deployed += 1
                conn.commit()

            # Verify deployment
            with engine.connect() as conn:
                result = conn.execute(text("""
                    SELECT agent_name, lifecycle_stage, array_length(active_strategy_names, 1) as strategies
                    FROM agent_deployment_state
                    ORDER BY agent_name
                """))
                agents_in_db = [{"agent": row[0], "stage": row[1], "strategies": row[2]} for row in result]

            logger.info("agents_seeded", count=deployed)
            return {
                "ok": True,
                "message": f"Seeded {deployed} agents",
                "agents": agents_in_db
            }
        finally:
            engine.dispose()
    except Exception as e:
        logger.error("seed_agents_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/cache")
async def cache_health():
    """Cache health check with detailed status.

    Returns:
        Cache health details including type, stats, factor cache metrics,
        and memory health status.
    """
    try:
        from polytrader.data.storage.repositories.cached_factor_repository import (
            get_factor_cache_stats,
        )
        from polytrader.core.cache import check_cache_memory

        cache_health_check = CacheHealthCheck()
        status = cache_health_check.get_status()
        factor_stats = get_factor_cache_stats()

        # Check memory health and create alerts if thresholds exceeded
        memory_status = check_cache_memory()

        # Determine overall status (worst of base health and memory health)
        overall_status = "healthy"
        if not status["healthy"]:
            overall_status = "unhealthy"
        elif memory_status.get("status") == "critical":
            overall_status = "critical"
        elif memory_status.get("status") == "warning":
            overall_status = "warning"

        return {
            "status": overall_status,
            "type": status.get("type", "unknown"),
            "is_redis": is_redis_cache(),
            "stats": status.get("stats", {}),
            "factor_cache": factor_stats,
            "memory": {
                "status": memory_status.get("status", "unknown"),
                "used_bytes": memory_status.get("memory_bytes", 0),
                "used_human": memory_status.get("memory_human", "unknown"),
                "maxmemory_bytes": memory_status.get("maxmemory_bytes", 0),
                "utilization": memory_status.get("utilization"),
            },
        }
    except Exception as e:
        logger.error("cache_health_check_failed", error=str(e))
        return {
            "status": "unhealthy",
            "error": str(e),
        }


@router.get("/orderbook-cache")
async def orderbook_cache_health():
    """Orderbook cache health check with spread percentile cache statistics.

    Returns:
        Orderbook cache statistics including hit rate, queries saved, and TTL config.
    """
    try:
        from polytrader.data.storage.repositories.cached_orderbook_repository import (
            get_orderbook_cache_stats,
        )

        stats = get_orderbook_cache_stats()

        return {
            "status": "healthy",
            "enabled": stats.get("enabled", False),
            "cache_hits": stats.get("cache_hits", 0),
            "cache_misses": stats.get("cache_misses", 0),
            "hit_rate_pct": stats.get("hit_rate_pct", 0.0),
            "db_queries": stats.get("db_queries", 0),
            "db_queries_saved": stats.get("db_queries_saved", 0),
            "ttl_seconds": 900,  # 15 minutes
            "description": "Spread percentile cache (reduces DB load for factor calculations)",
        }
    except Exception as e:
        logger.error("orderbook_cache_health_check_failed", error=str(e))
        return {
            "status": "unhealthy",
            "error": str(e),
        }


@router.get("/websocket")
async def websocket_health():
    """WebSocket connection health check with detailed metrics.

    Returns:
        WebSocket health details including connection state, message stats,
        and circuit breaker status.
    """
    try:
        from polytrader.data.polymarket.websocket_client import get_websocket_stats

        ws_stats = get_websocket_stats()

        # Get circuit breaker status for WebSocket
        cb_status = "unknown"
        cb_failure_count = 0
        try:
            cb = get_circuit_breaker("websocket")
            state = cb.get_state()
            cb_status = state.state.value
            cb_failure_count = state.failure_count
        except Exception:
            pass

        # Determine overall status
        if ws_stats["connected"] and cb_status == "closed":
            status = "healthy"
        elif cb_status == "half_open" or (not ws_stats["connected"] and ws_stats["total_connects"] > 0):
            status = "degraded"
        else:
            status = "unhealthy" if cb_status == "open" else "unknown"

        return {
            "status": status,
            "connected": ws_stats["connected"],
            "uptime_seconds": ws_stats["uptime_seconds"],
            "active_subscriptions": ws_stats["active_subscriptions"],
            "circuit_breaker": {
                "state": cb_status,
                "failure_count": cb_failure_count,
            },
            "connection_stats": {
                "total_connects": ws_stats["total_connects"],
                "total_disconnects": ws_stats["total_disconnects"],
                "total_reconnects": ws_stats["total_reconnects"],
                "connection_failures": ws_stats["connection_failures"],
                "current_reconnect_attempt": ws_stats["current_reconnect_attempt"],
            },
            "message_stats": {
                "received": ws_stats["messages_received"],
                "sent": ws_stats["messages_sent"],
                "errors": ws_stats["message_errors"],
            },
        }
    except Exception as e:
        logger.error("websocket_health_check_failed", error=str(e))
        return {
            "status": "unhealthy",
            "error": str(e),
        }


@router.post("/cache/clear")
async def clear_cache():
    """Clear all entries from the cache.

    Use this to flush stale or corrupted cache data.
    Required after cache serialization format changes.

    Returns:
        Status of the cache clear operation.
    """
    try:
        from polytrader.core.cache import get_cache

        cache = get_cache()
        cache.clear()

        logger.info("cache_cleared_via_api")
        return {
            "ok": True,
            "message": "Cache cleared successfully",
            "cache_type": "redis" if is_redis_cache() else "memory",
        }
    except Exception as e:
        logger.error("cache_clear_failed", error=str(e))
        return {
            "ok": False,
            "error": str(e),
        }


@router.get("/cache/debug")
async def cache_debug():
    """Detailed cache debug info - shows all keys, types, and memory usage.

    Use this to validate Redis is actually being used by services.

    Returns:
        Detailed cache contents and Redis INFO stats.
    """
    try:
        from polytrader.core.cache import get_cache

        cache = get_cache()
        result = {
            "cache_type": "redis" if is_redis_cache() else "memory",
            "is_redis": is_redis_cache(),
        }

        if is_redis_cache():
            # Get the underlying Redis client
            redis_client = cache._redis

            # Get all keys with their types
            keys = redis_client.keys("*")
            key_details = []
            total_memory = 0

            for key in keys[:50]:  # Limit to first 50 keys
                key_str = key.decode() if isinstance(key, bytes) else key
                key_type = redis_client.type(key)
                key_type_str = key_type.decode() if isinstance(key_type, bytes) else key_type

                # Get memory usage if available (Redis 4.0+)
                try:
                    memory = redis_client.memory_usage(key) or 0
                    total_memory += memory
                except Exception:
                    memory = None

                # Get TTL
                ttl = redis_client.ttl(key)

                key_details.append({
                    "key": key_str,
                    "type": key_type_str,
                    "memory_bytes": memory,
                    "ttl_seconds": ttl if ttl > 0 else ("no_expiry" if ttl == -1 else "expired"),
                })

            result["keys"] = key_details
            result["total_keys"] = len(keys)
            result["keys_shown"] = len(key_details)
            result["estimated_memory_bytes"] = total_memory

            # Get detailed Redis INFO
            info = redis_client.info()
            result["redis_info"] = {
                "redis_version": info.get("redis_version"),
                "connected_clients": info.get("connected_clients"),
                "used_memory_human": info.get("used_memory_human"),
                "used_memory_peak_human": info.get("used_memory_peak_human"),
                "total_connections_received": info.get("total_connections_received"),
                "total_commands_processed": info.get("total_commands_processed"),
                "keyspace_hits": info.get("keyspace_hits"),
                "keyspace_misses": info.get("keyspace_misses"),
                "hit_rate": f"{info.get('keyspace_hits', 0) / max(info.get('keyspace_hits', 0) + info.get('keyspace_misses', 1), 1) * 100:.1f}%",
                "instantaneous_ops_per_sec": info.get("instantaneous_ops_per_sec"),
                "uptime_in_seconds": info.get("uptime_in_seconds"),
                "uptime_in_days": info.get("uptime_in_days"),
            }

            # Get client list (who's connected)
            try:
                clients = redis_client.client_list()
                result["connected_clients"] = [
                    {
                        "addr": c.get("addr"),
                        "age": c.get("age"),
                        "cmd": c.get("cmd"),
                    }
                    for c in clients[:20]  # Limit to 20 clients
                ]
            except Exception as e:
                result["connected_clients_error"] = str(e)
        else:
            # In-memory cache - show what we can
            result["note"] = "Using in-memory cache - Redis not connected"
            result["cache_size"] = len(cache._cache) if hasattr(cache, "_cache") else "unknown"

        return result
    except Exception as e:
        logger.error("cache_debug_failed", error=str(e), exc_info=True)
        return {
            "ok": False,
            "error": str(e),
        }


@router.get("/cache/impact")
async def cache_impact_analysis():
    """Quantitative analysis of Redis cache impact.

    Shows:
    - Cache hit/miss rates
    - What's being cached
    - API call savings
    - Database query patterns
    - Cost reduction estimates

    Returns:
        Detailed cache impact metrics and recommendations.
    """
    try:
        from polytrader.core.cache import get_cache

        result = {
            "cache_enabled": is_redis_cache(),
        }

        if not is_redis_cache():
            result["error"] = "Redis not enabled - using in-memory cache"
            result["recommendation"] = "Set CACHE_TYPE=redis to enable Redis caching"
            return result

        cache = get_cache()
        redis_client = cache._redis

        # Get Redis stats
        info = redis_client.info()
        hits = info.get('keyspace_hits', 0)
        misses = info.get('keyspace_misses', 0)
        total_lookups = hits + misses
        hit_rate = (hits / total_lookups * 100) if total_lookups > 0 else 0

        result["redis_stats"] = {
            "redis_version": info.get('redis_version'),
            "uptime_days": info.get('uptime_in_days', 0),
            "connected_clients": info.get('connected_clients'),
            "total_commands_processed": info.get('total_commands_processed', 0),
            "memory_used": info.get('used_memory_human'),
            "memory_peak": info.get('used_memory_peak_human'),
        }

        result["cache_performance"] = {
            "total_lookups": total_lookups,
            "hits": hits,
            "misses": misses,
            "hit_rate_pct": round(hit_rate, 2),
            "miss_rate_pct": round(100 - hit_rate, 2),
        }

        # Analyze cached data
        keys = redis_client.keys("*")
        key_prefixes = {}
        for key in keys:
            key_str = key.decode() if isinstance(key, bytes) else key
            prefix = key_str.split(":")[0] if ":" in key_str else "other"
            key_prefixes[prefix] = key_prefixes.get(prefix, 0) + 1

        total_keys = len(keys)
        result["cached_data"] = {
            "total_keys": total_keys,
            "by_type": {
                prefix: {
                    "count": count,
                    "percentage": round(count / total_keys * 100, 1) if total_keys > 0 else 0
                }
                for prefix, count in sorted(key_prefixes.items(), key=lambda x: x[1], reverse=True)
            }
        }

        # Calculate savings
        saved_api_calls = hits
        estimated_time_saved_sec = saved_api_calls * 0.1  # 100ms per API call

        result["cost_savings"] = {
            "api_calls_avoided": saved_api_calls,
            "time_saved_seconds": round(estimated_time_saved_sec, 1),
            "time_saved_hours": round(estimated_time_saved_sec / 3600, 2),
            "rate_limit_slots_saved": saved_api_calls,
            "estimated_api_cost_saved_usd": round(saved_api_calls * 0.0001, 2),  # Rough estimate
        }

        # Check database query patterns
        db = get_database()
        result["database_analysis"] = {}

        with db.engine.connect() as conn:
            # Try to get pg_stat_statements data
            try:
                check = conn.execute(text("SELECT COUNT(*) FROM pg_stat_statements LIMIT 1")).fetchone()
                if check:
                    # Get most frequent queries
                    rows = conn.execute(text("""
                        SELECT
                            substring(query, 1, 80) as query_short,
                            calls,
                            total_exec_time::numeric(10,2) as total_ms,
                            mean_exec_time::numeric(10,2) as mean_ms
                        FROM pg_stat_statements
                        WHERE query NOT LIKE '%pg_stat_statements%'
                          AND query NOT LIKE '%pg_catalog%'
                        ORDER BY calls DESC
                        LIMIT 10
                    """)).fetchall()

                    result["database_analysis"]["most_frequent_queries"] = [
                        {
                            "query": row[0],
                            "calls": row[1],
                            "total_time_ms": float(row[2]),
                            "mean_time_ms": float(row[3]),
                        }
                        for row in rows
                    ]
            except Exception as e:
                result["database_analysis"]["pg_stat_statements"] = "not_enabled"
                result["database_analysis"]["note"] = "Cannot analyze query patterns without pg_stat_statements extension"

        # Recommendations
        recommendations = []

        if hit_rate < 50:
            recommendations.append({
                "severity": "warning",
                "issue": "Low cache hit rate (<50%)",
                "action": "Add more data to cache or increase TTLs"
            })
        elif hit_rate > 80:
            recommendations.append({
                "severity": "success",
                "issue": "Excellent cache hit rate (>80%)",
                "action": "Cache is performing well"
            })

        if 'gamma' in key_prefixes and key_prefixes['gamma'] > 50:
            recommendations.append({
                "severity": "success",
                "issue": "API response caching working",
                "action": f"Caching {key_prefixes['gamma']} Polymarket API responses"
            })
        else:
            recommendations.append({
                "severity": "warning",
                "issue": "Few API responses cached",
                "action": "Verify gamma_client is using cache correctly"
            })

        # Check for database query caching
        db_related = sum(v for k, v in key_prefixes.items()
                        if k in ['intelligence', 'market', 'factor', 'trader'])
        if db_related < 10:
            recommendations.append({
                "severity": "info",
                "issue": "Limited database query caching",
                "action": "Consider caching: market factor scores, trader profiles, intelligence reports"
            })

        result["recommendations"] = recommendations

        return result

    except Exception as e:
        logger.error("cache_impact_analysis_failed", error=str(e), exc_info=True)
        return {
            "ok": False,
            "error": str(e),
        }


@router.get("/diagnostic")
async def trading_diagnostic():
    """Quick diagnostic of signal generation and trading activity.

    Returns signal counts, trade activity, and agent status.
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        result = {}

        with engine.connect() as conn:
            # Signal generation (12h)
            row = conn.execute(text("""
                SELECT COUNT(*) as total,
                       COUNT(DISTINCT source) as sources,
                           COUNT(DISTINCT market_id) as markets
                    FROM signals
                    WHERE timestamp > NOW() - INTERVAL '12 hours'
                """)).fetchone()
            result["signals_12h"] = {
                "total": row[0],
                "sources": row[1],
                "markets": row[2],
            }

            # Signals by source (top 10)
            rows = conn.execute(text("""
                SELECT source, COUNT(*) as count
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '12 hours'
                GROUP BY source ORDER BY count DESC LIMIT 10
            """)).fetchall()
            result["signals_by_source"] = [{"source": r[0], "count": r[1]} for r in rows]

            # Signal rate per hour (last 6)
            rows = conn.execute(text("""
                SELECT DATE_TRUNC('hour', timestamp) as hour, COUNT(*) as signals
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '6 hours'
                GROUP BY 1 ORDER BY 1 DESC
            """)).fetchall()
            result["signal_rate_hourly"] = [
                {"hour": r[0].isoformat() if r[0] else None, "count": r[1]} for r in rows
            ]

            # Orders (12h)
            rows = conn.execute(text("""
                SELECT status, COUNT(*) as count
                FROM orders
                WHERE created_at > NOW() - INTERVAL '12 hours'
                GROUP BY status
            """)).fetchall()
            result["orders_12h"] = {r[0]: r[1] for r in rows} if rows else {}

            # Trades (12h)
            row = conn.execute(text("""
                SELECT COUNT(*) as trades,
                       COALESCE(SUM(quantity::numeric * price::numeric), 0) as volume
                FROM trades
                WHERE timestamp > NOW() - INTERVAL '12 hours'
            """)).fetchone()
            result["trades_12h"] = {"count": row[0], "volume": float(row[1])}

            # Agent deployment
            rows = conn.execute(text("""
                SELECT agent_name, lifecycle_stage,
                       array_length(active_strategy_names, 1) as strategies,
                       allocated_capital
                FROM agent_deployment_state
                ORDER BY agent_name
            """)).fetchall()
            result["agents"] = [
                {"name": r[0], "stage": r[1], "strategies": r[2], "capital": float(r[3])}
                for r in rows
            ]

            # Positions
            row = conn.execute(text("""
                SELECT COUNT(*) as count,
                       COALESCE(SUM((current_price - entry_price)::numeric * quantity::numeric), 0) as unrealized_pnl
                FROM positions WHERE quantity != 0
            """)).fetchone()
            result["positions"] = {"count": row[0], "unrealized_pnl": float(row[1])}

            # Intelligence enrichment stats (M-042)
            try:
                from polytrader.signals.polymarket.signal_engine import get_intelligence_enrichment_stats
                result["intelligence_enrichment"] = get_intelligence_enrichment_stats()
            except Exception:
                result["intelligence_enrichment"] = {"success_count": 0, "failure_count": 0}

            # Market discovery stats
            row = conn.execute(text("""
                SELECT
                    COUNT(*) as total_markets,
                    COUNT(*) FILTER (WHERE status = 'open') as open_markets,
                    COUNT(*) FILTER (WHERE status = 'open' AND end_date > NOW()) as tradeable_markets
                FROM markets
            """)).fetchone()
            result["markets"] = {
                "total": row[0],
                "open": row[1],
                "tradeable": row[2],
            }

            # Outcomes count
            row = conn.execute(text("""
                SELECT COUNT(*) FROM outcomes
            """)).fetchone()
            result["outcomes_total"] = row[0]

            # Recent market discovery
            row = conn.execute(text("""
                SELECT COUNT(*)
                FROM markets
                WHERE created_at > NOW() - INTERVAL '24 hours'
            """)).fetchone()
            result["markets_discovered_24h"] = row[0]

            # Filter failure breakdown - why aren't more markets generating signals?
            # Using thresholds from config/strategy_thresholds.yaml
            row = conn.execute(text("""
                WITH market_analysis AS (
                    SELECT
                        m.id,
                        m.status,
                        m.end_date,
                        m.liquidity,
                        m.volume_24h,
                        EXTRACT(EPOCH FROM (m.end_date - NOW())) / 3600 AS hours_to_close,
                        EXISTS (
                            SELECT 1 FROM signals s
                            WHERE s.market_id = m.id
                            AND s.timestamp > NOW() - INTERVAL '12 hours'
                        ) AS has_signals
                    FROM markets m
                    WHERE m.status = 'open'
                    AND m.end_date > NOW()
                )
                SELECT
                    -- Total tradeable markets
                    COUNT(*) AS tradeable,
                    -- Markets with signals (12h)
                    COUNT(*) FILTER (WHERE has_signals) AS with_signals,
                    -- Filter failures
                    COUNT(*) FILTER (
                        WHERE liquidity IS NULL OR liquidity < 10
                    ) AS fail_liquidity_filter_tier,
                    COUNT(*) FILTER (
                        WHERE liquidity IS NOT NULL AND liquidity >= 10 AND liquidity < 100
                    ) AS low_liquidity_tier,
                    COUNT(*) FILTER (
                        WHERE liquidity IS NOT NULL AND liquidity >= 100 AND liquidity < 1000
                    ) AS medium_liquidity_tier,
                    COUNT(*) FILTER (
                        WHERE liquidity IS NOT NULL AND liquidity >= 1000
                    ) AS high_liquidity_tier,
                    -- Time to close failures
                    COUNT(*) FILTER (
                        WHERE hours_to_close < 0.5
                    ) AS fail_too_close_to_end,
                    COUNT(*) FILTER (
                        WHERE hours_to_close > 4320
                    ) AS fail_too_far_out,
                    -- Volume check (Gamma API may not provide this)
                    COUNT(*) FILTER (
                        WHERE volume_24h IS NULL OR volume_24h = 0
                    ) AS no_volume_data,
                    -- Breakdown by hours to close
                    COUNT(*) FILTER (
                        WHERE hours_to_close >= 0.5 AND hours_to_close <= 24
                    ) AS closing_within_24h,
                    COUNT(*) FILTER (
                        WHERE hours_to_close > 24 AND hours_to_close <= 168
                    ) AS closing_1_7_days,
                    COUNT(*) FILTER (
                        WHERE hours_to_close > 168 AND hours_to_close <= 720
                    ) AS closing_7_30_days,
                    COUNT(*) FILTER (
                        WHERE hours_to_close > 720 AND hours_to_close <= 4320
                    ) AS closing_30_180_days
                FROM market_analysis
            """)).fetchone()

            result["filter_breakdown"] = {
                "tradeable_markets": row[0],
                "markets_with_signals_12h": row[1],
                "markets_without_signals": row[0] - row[1] if row[0] and row[1] else 0,
                "liquidity_tiers": {
                    "FILTER (<$10)": row[2],
                    "LOW ($10-$100)": row[3],
                    "MEDIUM ($100-$1k)": row[4],
                    "HIGH (>$1k)": row[5],
                },
                "time_failures": {
                    "too_close_to_end (<30min)": row[6],
                    "too_far_out (>180 days)": row[7],
                },
                "volume": {
                    "no_volume_data": row[8],
                },
                "time_to_close_distribution": {
                    "0-24h": row[9],
                    "1-7 days": row[10],
                    "7-30 days": row[11],
                    "30-180 days": row[12],
                },
            }

            # Markets that PASS basic filters but still have no signals
            # (These are the interesting ones - why no strategy picked them?)
            row = conn.execute(text("""
                WITH filtered_markets AS (
                    SELECT m.id
                    FROM markets m
                    WHERE m.status = 'open'
                    AND m.end_date > NOW()
                    AND m.liquidity IS NOT NULL
                    AND m.liquidity >= 100  -- MEDIUM+ tier
                    AND EXTRACT(EPOCH FROM (m.end_date - NOW())) / 3600 >= 0.5  -- Not too close
                    AND EXTRACT(EPOCH FROM (m.end_date - NOW())) / 3600 <= 4320  -- Not too far
                )
                SELECT
                    COUNT(*) AS pass_basic_filters,
                    COUNT(*) FILTER (
                        WHERE EXISTS (
                            SELECT 1 FROM signals s
                            WHERE s.market_id = fm.id
                            AND s.timestamp > NOW() - INTERVAL '12 hours'
                        )
                    ) AS with_signals
                FROM filtered_markets fm
            """)).fetchone()

            result["filter_breakdown"]["pass_basic_filters"] = {
                "count": row[0],
                "with_signals": row[1],
                "without_signals": row[0] - row[1] if row[0] and row[1] else 0,
                "note": "Markets with MEDIUM+ liquidity, valid time range - should be evaluated by strategies"
            }

            # Why aren't markets getting signals? Analyze outcome prices for edge potential
            # Edge exists when price deviates significantly from 0.5 (binary markets)
            # min_edge_threshold is typically 2-5%, so prices need to be < 0.48 or > 0.52
            row = conn.execute(text("""
                WITH market_outcomes AS (
                    SELECT
                        m.id as market_id,
                        m.category,
                        o.price,
                        ABS(o.price - 0.5) as deviation_from_fair
                    FROM markets m
                    JOIN outcomes o ON o.market_id = m.id
                    WHERE m.status = 'open'
                    AND m.end_date > NOW()
                    AND m.liquidity IS NOT NULL
                    AND m.liquidity >= 100  -- MEDIUM+ tier
                    AND EXTRACT(EPOCH FROM (m.end_date - NOW())) / 3600 >= 0.5
                    AND EXTRACT(EPOCH FROM (m.end_date - NOW())) / 3600 <= 4320
                    AND o.price IS NOT NULL
                    AND o.price > 0 AND o.price < 1
                ),
                market_edge_potential AS (
                    SELECT
                        market_id,
                        category,
                        MAX(deviation_from_fair) as max_deviation,
                        -- Edge potential: how much the best outcome deviates from 0.5
                        CASE
                            WHEN MAX(deviation_from_fair) >= 0.40 THEN 'extreme_edge'    -- 90%+ or 10%- prices
                            WHEN MAX(deviation_from_fair) >= 0.30 THEN 'high_edge'       -- 80%+ or 20%- prices
                            WHEN MAX(deviation_from_fair) >= 0.20 THEN 'medium_edge'     -- 70%+ or 30%- prices
                            WHEN MAX(deviation_from_fair) >= 0.10 THEN 'low_edge'        -- 60%+ or 40%- prices
                            WHEN MAX(deviation_from_fair) >= 0.02 THEN 'minimal_edge'    -- 52%+ or 48%- prices
                            ELSE 'no_edge'                                               -- ~50/50 prices
                        END as edge_category
                    FROM market_outcomes
                    GROUP BY market_id, category
                )
                SELECT
                    edge_category,
                    COUNT(*) as count,
                    COUNT(*) FILTER (
                        WHERE EXISTS (
                            SELECT 1 FROM signals s
                            WHERE s.market_id = market_edge_potential.market_id
                            AND s.timestamp > NOW() - INTERVAL '12 hours'
                        )
                    ) as with_signals
                FROM market_edge_potential
                GROUP BY edge_category
                ORDER BY
                    CASE edge_category
                        WHEN 'extreme_edge' THEN 1
                        WHEN 'high_edge' THEN 2
                        WHEN 'medium_edge' THEN 3
                        WHEN 'low_edge' THEN 4
                        WHEN 'minimal_edge' THEN 5
                        WHEN 'no_edge' THEN 6
                    END
            """)).fetchall()

            result["filter_breakdown"]["edge_potential_analysis"] = {
                r[0]: {"markets": r[1], "with_signals": r[2], "signal_rate": f"{r[2]/r[1]*100:.1f}%" if r[1] > 0 else "0%"}
                for r in row
            }

            # Signal generation by strategy - which strategies are producing?
            rows = conn.execute(text("""
                SELECT
                    source as strategy,
                    COUNT(DISTINCT market_id) as unique_markets,
                    COUNT(*) as total_signals
                FROM signals
                WHERE timestamp > NOW() - INTERVAL '12 hours'
                GROUP BY source
                ORDER BY unique_markets DESC
            """)).fetchall()

            result["filter_breakdown"]["signals_by_strategy"] = [
                {"strategy": r[0], "unique_markets": r[1], "total_signals": r[2]}
                for r in rows
            ]

            # Category breakdown - where are signals concentrated?
            rows = conn.execute(text("""
                WITH category_stats AS (
                    SELECT
                        m.category,
                        COUNT(DISTINCT m.id) as total_markets,
                        COUNT(DISTINCT m.id) FILTER (
                            WHERE EXISTS (
                                SELECT 1 FROM signals s
                                WHERE s.market_id = m.id
                                AND s.timestamp > NOW() - INTERVAL '12 hours'
                            )
                        ) as markets_with_signals
                    FROM markets m
                    WHERE m.status = 'open'
                    AND m.end_date > NOW()
                    AND m.liquidity IS NOT NULL
                    AND m.liquidity >= 100
                    GROUP BY m.category
                    HAVING COUNT(*) > 10  -- Only categories with 10+ markets
                )
                SELECT
                    category,
                    total_markets,
                    markets_with_signals,
                    ROUND(markets_with_signals::numeric / total_markets * 100, 1) as signal_rate_pct
                FROM category_stats
                ORDER BY markets_with_signals DESC
                LIMIT 10
            """)).fetchall()

            result["filter_breakdown"]["signals_by_category"] = [
                {"category": r[0], "total_markets": r[1], "with_signals": r[2], "signal_rate": f"{r[3]}%"}
                for r in rows
            ]

            # Check factor scores - critical for trade planning
            # If no factor scores exist, plan_trades() returns empty!
            row = conn.execute(text("""
                SELECT
                    COUNT(*) as total_scores,
                    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '1 hour') as scores_1h,
                    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '12 hours') as scores_12h,
                    MAX(created_at) as latest_score
                FROM market_factor_scores
            """)).fetchone()

            result["factor_scores"] = {
                "total": row[0] if row[0] else 0,
                "last_1h": row[1] if row[1] else 0,
                "last_12h": row[2] if row[2] else 0,
                "latest": row[3].isoformat() if row[3] else None,
                "warning": "NO FACTOR SCORES - plan_trades() will return empty!" if (row[0] or 0) == 0 else None,
            }

            # Check unified_signals - these should convert to orders
            row = conn.execute(text("""
                SELECT
                    COUNT(*) as total,
                    COUNT(*) FILTER (WHERE created_at > NOW() - INTERVAL '1 hour') as last_1h,
                    COUNT(DISTINCT market_id) as unique_markets,
                    AVG(confidence::float) as avg_confidence,
                    AVG(expected_edge::float) as avg_edge
                FROM unified_signals
                WHERE created_at > NOW() - INTERVAL '12 hours'
            """)).fetchone()

            result["unified_signals"] = {
                "total_12h": row[0] if row[0] else 0,
                "last_1h": row[1] if row[1] else 0,
                "unique_markets": row[2] if row[2] else 0,
                "avg_confidence": f"{row[3]:.2%}" if row[3] else None,
                "avg_edge": f"{row[4]:.2%}" if row[4] else None,
            }

        return {"ok": True, **result}
    except Exception as e:
        logger.error("diagnostic_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/trade-planning-debug")
async def trade_planning_debug():
    """Debug endpoint for trade planning - shows why signals aren't converting to orders.

    Returns:
        - Kill switch status
        - Paper account balance
        - Recent orders (last 24h)
        - Trade planner skip counters (if available)
        - Signal-to-order conversion metrics
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings

        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        result = {"ok": True}

        with engine.connect() as conn:
            # 1. Check kill switch status
            try:
                row = conn.execute(text("""
                    SELECT is_active, activated_at, activation_reason, activated_by
                    FROM kill_switch_state
                    WHERE id = 1
                """)).fetchone()

                if row:
                    result["kill_switch"] = {
                        "is_active": row[0],
                        "activated_at": row[1].isoformat() if row[1] else None,
                        "activation_reason": row[2],
                        "activated_by": row[3],
                        "status": "BLOCKING" if row[0] else "OK"
                    }
                else:
                    result["kill_switch"] = {"status": "NOT_CONFIGURED"}
            except Exception as e:
                result["kill_switch"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 2. Check paper account balance
            try:
                row = conn.execute(text("""
                    SELECT account_id, cash, equity, unrealized_pnl, updated_at
                    FROM accounts
                    WHERE account_id = 'default'
                    ORDER BY updated_at DESC
                    LIMIT 1
                """)).fetchone()

                if row:
                    equity = float(row[2]) if row[2] else 0
                    # Check if equity < 10% of initial capital (bankruptcy protection)
                    initial_capital = 10000.0  # Default for paper trading
                    bankruptcy_threshold = initial_capital * 0.10

                    result["account_balance"] = {
                        "account_id": row[0],
                        "cash": float(row[1]) if row[1] else 0,
                        "equity": equity,
                        "unrealized_pnl": float(row[3]) if row[3] else 0,
                        "updated_at": row[4].isoformat() if row[4] else None,
                        "bankruptcy_threshold": bankruptcy_threshold,
                        "would_trigger_bankruptcy": equity <= bankruptcy_threshold,
                        "status": "BANKRUPTCY_PROTECTION" if equity <= bankruptcy_threshold else "OK"
                    }
                else:
                    result["account_balance"] = {"status": "NOT_FOUND"}
            except Exception as e:
                result["account_balance"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 3. Check recent orders (last 24h)
            try:
                rows = conn.execute(text("""
                    SELECT
                        created_at,
                        status,
                        error_message,
                        quantity,
                        side,
                        market_id
                    FROM orders
                    WHERE created_at > NOW() - INTERVAL '24 hours'
                    ORDER BY created_at DESC
                    LIMIT 20
                """)).fetchall()

                result["recent_orders"] = {
                    "count": len(rows),
                    "orders": [
                        {
                            "created_at": r[0].isoformat() if r[0] else None,
                            "status": r[1],
                            "error_message": r[2],
                            "quantity": float(r[3]) if r[3] else 0,
                            "side": r[4],
                            "market_id": r[5]
                        }
                        for r in rows
                    ]
                }
            except Exception as e:
                result["recent_orders"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 4. Signal-to-unified-signal conversion
            raw_signals_count = 0
            try:
                # Raw signals
                row = conn.execute(text("""
                    SELECT COUNT(*), MAX(timestamp)
                    FROM signals
                    WHERE timestamp > NOW() - INTERVAL '12 hours'
                """)).fetchone()
                raw_signals_count = row[0] if row else 0
                raw_signals_latest = row[1].isoformat() if row and row[1] else None

                # Unified signals
                row = conn.execute(text("""
                    SELECT COUNT(*), MAX(created_at)
                    FROM unified_signals
                    WHERE created_at > NOW() - INTERVAL '12 hours'
                """)).fetchone()
                unified_signals_count = row[0] if row else 0
                unified_signals_latest = row[1].isoformat() if row and row[1] else None

                # Unified signal quality
                row = conn.execute(text("""
                    SELECT
                        COUNT(*),
                        AVG(confidence::float),
                        AVG(expected_edge::float),
                        COUNT(DISTINCT market_id)
                    FROM unified_signals
                    WHERE created_at > NOW() - INTERVAL '12 hours'
                """)).fetchone()

                result["signal_conversion"] = {
                    "raw_signals_12h": raw_signals_count,
                    "raw_signals_latest": raw_signals_latest,
                    "unified_signals_12h": unified_signals_count,
                    "unified_signals_latest": unified_signals_latest,
                    "conversion_rate": f"{unified_signals_count / raw_signals_count * 100:.1f}%" if raw_signals_count > 0 else "0%",
                    "avg_confidence": f"{row[1]:.2%}" if row and row[1] else None,
                    "avg_edge": f"{row[2]:.2%}" if row and row[2] else None,
                    "unique_markets": row[3] if row else 0,
                    "note": "unified_signals table is unused when enable_unified_signals=False (default). Raw signals are aggregated in-memory by the trade planner.",
                }
            except Exception as e:
                result["signal_conversion"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 5. Trade planner pipeline funnel, skip counters, and timings
            try:
                from polytrader.signals.polymarket.trade_planner import get_last_cycle_diagnostics
                result["trade_planner_diagnostics"] = get_last_cycle_diagnostics()
            except Exception as e:
                result["trade_planner_diagnostics"] = {"status": "ERROR", "error": str(e)}

            # 6. Factor freshness — are factor scores stale?
            # Uses most recent score per open market (not all historical rows)
            try:
                max_age = getattr(settings, "max_factor_age_minutes", 75.0)
                row = conn.execute(text("""
                    WITH latest_per_market AS (
                        SELECT DISTINCT ON (mfs.market_id)
                            mfs.market_id,
                            mfs.score_date
                        FROM market_factor_scores mfs
                        JOIN markets m ON m.id = mfs.market_id
                        WHERE m.status = 'open'
                          AND m.liquidity >= 100
                          AND mfs.score_date > NOW() - INTERVAL '4 hours'
                        ORDER BY mfs.market_id, mfs.score_date DESC
                    )
                    SELECT
                        COUNT(*) as total,
                        COUNT(*) FILTER (WHERE score_date > NOW() - make_interval(mins => CAST(:max_age AS integer))) as fresh,
                        COUNT(*) FILTER (WHERE score_date <= NOW() - make_interval(mins => CAST(:max_age AS integer))) as stale,
                        MAX(score_date) as newest,
                        MIN(score_date) as oldest
                    FROM latest_per_market
                """), {"max_age": max_age}).fetchone()

                if row:
                    total = row[0] or 0
                    fresh = row[1] or 0
                    result["factor_freshness"] = {
                        "total_markets_with_factors": total,
                        "fresh_count": fresh,
                        "stale_count": row[2] or 0,
                        "fresh_pct": f"{fresh / total * 100:.1f}%" if total > 0 else "0%",
                        "newest": row[3].isoformat() if row[3] else None,
                        "oldest": row[4].isoformat() if row[4] else None,
                        "staleness_threshold_minutes": max_age,
                        "status": "OK" if total > 0 and fresh / total > 0.8 else "STALE",
                    }
                else:
                    result["factor_freshness"] = {"status": "NO_DATA"}
            except Exception as e:
                result["factor_freshness"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 6b. Orderbook freshness — does execution validator have data?
            try:
                row = conn.execute(text("""
                    SELECT
                        COUNT(*) as total,
                        COUNT(DISTINCT market_id) as markets,
                        MAX(timestamp) as newest
                    FROM orderbook_snapshots
                    WHERE timestamp > NOW() - INTERVAL '5 minutes'
                """)).fetchone()

                snapshots = row[0] if row else 0
                result["orderbook_freshness"] = {
                    "snapshots_last_5min": snapshots,
                    "markets_with_orderbooks": row[1] if row else 0,
                    "newest": row[2].isoformat() if row and row[2] else None,
                    "status": "OK" if snapshots > 0 else "NO_DATA",
                }
            except Exception as e:
                result["orderbook_freshness"] = {"status": "ERROR", "error": str(e)}
                conn.rollback()

            # 7. Summary of blockers
            blockers = []
            if result.get("kill_switch", {}).get("is_active"):
                blockers.append("KILL_SWITCH_ACTIVE")
            if result.get("account_balance", {}).get("would_trigger_bankruptcy"):
                blockers.append("BANKRUPTCY_PROTECTION")
            if result.get("recent_orders", {}).get("count", 0) == 0 and raw_signals_count > 0:
                blockers.append("SIGNAL_TO_ORDER_CONVERSION_FAILURE")
            if result.get("factor_freshness", {}).get("status") == "STALE":
                blockers.append("FACTORS_STALE")
            if result.get("trade_planner_diagnostics", {}).get("status") in ("NOT_INITIALIZED", "NO_DATA"):
                blockers.append("TRADE_PLANNER_NO_DIAGNOSTICS")

            result["blockers"] = {
                "count": len(blockers),
                "list": blockers,
                "status": "BLOCKED" if blockers else "NO_BLOCKERS_DETECTED"
            }

        return result

    except Exception as e:
        logger.error("trade_planning_debug_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/rate-limiters")
async def get_rate_limiter_health():
    """Get rate limiter token availability and health status.

    Returns token availability for all active rate limiters.
    Helps detect token starvation before it causes API failures.

    Returns:
        dict: Rate limiter statistics including:
            - name: Rate limiter name (e.g., "clob_api", "gamma_api")
            - available_tokens: Current available tokens
            - rate: Tokens per second refill rate
            - capacity: Maximum token capacity
            - utilization_pct: Current utilization percentage
            - status: Health status ("healthy", "degraded", "critical")
    """
    try:
        rate_limiter_stats = {}

        for name, limiter in _RATE_LIMITER_REGISTRY.items():
            available = limiter.available_tokens
            capacity = limiter.capacity
            utilization_pct = ((capacity - available) / capacity) * 100 if capacity > 0 else 0

            # Determine health status based on available tokens
            if available >= capacity * 0.5:  # >= 50% available
                status = "healthy"
            elif available >= capacity * 0.2:  # 20-50% available
                status = "degraded"
            else:  # < 20% available
                status = "critical"

            rate_limiter_stats[name] = {
                "available_tokens": round(available, 2),
                "rate": limiter.rate,
                "capacity": limiter.capacity,
                "utilization_pct": round(utilization_pct, 1),
                "status": status
            }

        # Overall status
        if not rate_limiter_stats:
            overall_status = "no_limiters"
        elif any(stats["status"] == "critical" for stats in rate_limiter_stats.values()):
            overall_status = "critical"
        elif any(stats["status"] == "degraded" for stats in rate_limiter_stats.values()):
            overall_status = "degraded"
        else:
            overall_status = "healthy"

        return {
            "ok": True,
            "status": overall_status,
            "limiters": rate_limiter_stats,
            "total_limiters": len(rate_limiter_stats)
        }
    except Exception as e:
        logger.error("rate_limiter_health_check_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/latency")
async def get_latency_metrics():
    """Get current latency metrics and budget compliance status.

    Returns comprehensive latency metrics for all tracked operations:
    - E2E paths (arbitrage, batch_signal)
    - Component operations (risk_validation, signal_generation)
    - Database queries (orderbook_get_latest, position_get, ohlcv_get_recent)
    - WebSocket ingestion (message_parse, db_update, callback_invoke)

    Each metric includes:
    - Statistics: count, mean, P50, P95, P99, jitter, min, max
    - Budget: P95 target and compliance status
    - Violations: highlighted when P95 exceeds budget

    Returns:
        dict: Latency metrics with budget compliance status
    """
    try:
        from polytrader.monitoring.latency_budget_monitor import LATENCY_BUDGETS

        LATENCY_TARGETS = LATENCY_BUDGETS

        latency_tracker = get_latency_tracker()
        e2e_tracker = get_e2e_latency_tracker()

        result = {
            "ok": True,
            "targets": LATENCY_TARGETS,
        }

        # E2E paths
        arbitrage_stats = e2e_tracker.get_path_statistics("arbitrage")
        batch_signal_stats = e2e_tracker.get_path_statistics("batch_signal")

        result["e2e_paths"] = {
            "arbitrage": {
                "statistics": arbitrage_stats,
                "budget_p95": LATENCY_TARGETS["arbitrage_p95"],
                "within_budget": arbitrage_stats["p95"] <= LATENCY_TARGETS["arbitrage_p95"] if arbitrage_stats["count"] > 0 else None,
                "violation_pct": round(((arbitrage_stats["p95"] / LATENCY_TARGETS["arbitrage_p95"]) - 1) * 100, 1) if arbitrage_stats["count"] > 0 and arbitrage_stats["p95"] > LATENCY_TARGETS["arbitrage_p95"] else None,
            },
            "batch_signal": {
                "statistics": batch_signal_stats,
                "budget_p95": LATENCY_TARGETS["batch_signal_p95"],
                "within_budget": batch_signal_stats["p95"] <= LATENCY_TARGETS["batch_signal_p95"] if batch_signal_stats["count"] > 0 else None,
                "violation_pct": round(((batch_signal_stats["p95"] / LATENCY_TARGETS["batch_signal_p95"]) - 1) * 100, 1) if batch_signal_stats["count"] > 0 and batch_signal_stats["p95"] > LATENCY_TARGETS["batch_signal_p95"] else None,
            },
        }

        # Component operations
        risk_validation_stats = latency_tracker.get_statistics("risk_validation")
        signal_generation_stats = latency_tracker.get_statistics("signal_generation")

        result["components"] = {
            "risk_validation": {
                "statistics": risk_validation_stats,
                "budget_p95": LATENCY_TARGETS["db_query_p95"],  # Risk validation includes DB queries
                "within_budget": risk_validation_stats["p95"] <= LATENCY_TARGETS["db_query_p95"] if risk_validation_stats["count"] > 0 else None,
            },
            "signal_generation": {
                "statistics": signal_generation_stats,
                "budget_p95": 100,  # 100ms target for signal generation
                "within_budget": signal_generation_stats["p95"] <= 100 if signal_generation_stats["count"] > 0 else None,
            },
        }

        # Database queries
        db_queries = {
            "orderbook_get_latest": latency_tracker.get_statistics("db_orderbook_get_latest"),
            "position_get": latency_tracker.get_statistics("db_position_get"),
            "position_get_all_open": latency_tracker.get_statistics("db_position_get_all_open"),
            "ohlcv_get_recent": latency_tracker.get_statistics("db_ohlcv_get_recent"),
            "market_exposure_query": latency_tracker.get_statistics("db_market_exposure_query"),
            "category_exposure_query": latency_tracker.get_statistics("db_category_exposure_query"),
        }

        result["database_queries"] = {
            name: {
                "statistics": stats,
                "budget_p95": LATENCY_TARGETS["db_query_p95"],
                "within_budget": stats["p95"] <= LATENCY_TARGETS["db_query_p95"] if stats["count"] > 0 else None,
            }
            for name, stats in db_queries.items()
        }

        # WebSocket ingestion components
        websocket_components = {
            "message_parse": latency_tracker.get_statistics("websocket_message_parse"),
            "db_update": latency_tracker.get_statistics("websocket_db_update"),
            "callback_invoke": latency_tracker.get_statistics("websocket_callback_invoke"),
        }

        result["websocket_ingestion"] = {
            name: {
                "statistics": stats,
                "budget_p95": 50,  # 50ms target for WebSocket components
                "within_budget": stats["p95"] <= 50 if stats["count"] > 0 else None,
            }
            for name, stats in websocket_components.items()
        }

        # Overall budget compliance summary
        violations = []

        if arbitrage_stats["count"] > 0 and arbitrage_stats["p95"] > LATENCY_TARGETS["arbitrage_p95"]:
            violations.append({
                "path": "arbitrage",
                "metric": "p95",
                "actual_ms": round(arbitrage_stats["p95"], 2),
                "budget_ms": LATENCY_TARGETS["arbitrage_p95"],
                "violation_pct": round(((arbitrage_stats["p95"] / LATENCY_TARGETS["arbitrage_p95"]) - 1) * 100, 1),
            })

        if batch_signal_stats["count"] > 0 and batch_signal_stats["p95"] > LATENCY_TARGETS["batch_signal_p95"]:
            violations.append({
                "path": "batch_signal",
                "metric": "p95",
                "actual_ms": round(batch_signal_stats["p95"], 2),
                "budget_ms": LATENCY_TARGETS["batch_signal_p95"],
                "violation_pct": round(((batch_signal_stats["p95"] / LATENCY_TARGETS["batch_signal_p95"]) - 1) * 100, 1),
            })

        for name, stats in db_queries.items():
            if stats["count"] > 0 and stats["p95"] > LATENCY_TARGETS["db_query_p95"]:
                violations.append({
                    "operation": name,
                    "metric": "p95",
                    "actual_ms": round(stats["p95"], 2),
                    "budget_ms": LATENCY_TARGETS["db_query_p95"],
                    "violation_pct": round(((stats["p95"] / LATENCY_TARGETS["db_query_p95"]) - 1) * 100, 1),
                })

        result["budget_compliance"] = {
            "status": "compliant" if len(violations) == 0 else "violations_detected",
            "violations": violations,
            "violation_count": len(violations),
        }

        return result

    except Exception as e:
        logger.error("latency_metrics_failed", error=str(e), exc_info=True)
        return {
            "ok": False,
            "error": str(e),
        }


@router.get("/migrations")
async def check_migrations():
    """Check which database migrations have been applied.

    Returns:
        List of applied migrations and table existence checks.
    """
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)

        engine = create_engine(database_url, connect_args={"application_name": "polytrader-health"}, poolclass=NullPool)
        result = {}

        with engine.connect() as conn:
            # Check if _migrations table exists (Railway migration tracking)
            check = conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_name = '_migrations'
                )
            """)).fetchone()

            migrations_table_exists = check[0] if check else False
            result["migrations_table_exists"] = migrations_table_exists

            if migrations_table_exists:
                # Get all migrations with their status
                rows = conn.execute(text("""
                    SELECT filename, applied_at, status
                    FROM _migrations
                    ORDER BY applied_at DESC
                """)).fetchall()
                result["applied_migrations"] = [
                    {"name": r[0], "applied_at": r[1].isoformat() if r[1] else None, "status": r[2]}
                    for r in rows
                ]
                result["migration_count"] = len(rows)
                result["applied_count"] = sum(1 for r in rows if r[2] == 'applied')
                result["skipped_count"] = sum(1 for r in rows if r[2] == 'skipped')
            else:
                result["applied_migrations"] = []
                result["migration_count"] = 0
                result["note"] = "_migrations table does not exist - run run-migrations.py first"

            # Check critical tables that might be missing from skipped migrations
            critical_tables = [
                "opportunity_snapshots",  # 033_opportunity_snapshots.sql
                "indicator_values",        # 038_indicator_storage.sql
                "live_strategy_metrics",   # 039_live_strategy_metrics.sql
                "market_insights",         # 034_market_insights.sql
                "research_notes",          # 034_market_insights.sql
                "factor_validation_runs",  # 035_model_validation.sql
                "factor_validation_results", # 035_model_validation.sql
                "context_snapshots",       # 036_market_context_snapshots.sql
                "orderbook_spread_metrics", # 037_orderbook_metrics.sql
            ]

            table_checks = {}
            for table in critical_tables:
                check = conn.execute(text(f"""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_name = '{table}'
                    )
                """)).fetchone()
                table_checks[table] = check[0] if check else False

            result["critical_tables"] = table_checks
            result["missing_tables"] = [t for t, exists in table_checks.items() if not exists]

            # Check for TimescaleDB extension
            check = conn.execute(text("""
                SELECT EXISTS (
                    SELECT FROM pg_extension WHERE extname = 'timescaledb'
                )
            """)).fetchone()
            result["timescaledb_installed"] = check[0] if check else False

        return {"ok": True, **result}
    except Exception as e:
        logger.error("migration_check_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/retention-stats")
async def get_retention_stats():
    """Get data retention statistics for all tables.

    Shows row counts, stale rows, and retention policy for each managed table.
    Use this to check if cleanup is keeping up with data growth.
    """
    try:
        from polytrader.data.storage.retention_manager import RetentionManager

        database = get_database()
        manager = RetentionManager(database)
        stats = await manager.get_retention_stats()

        # Add health assessment
        for table_name, table_stats in stats.items():
            total = table_stats.get("total_rows", 0)
            old = table_stats.get("old_rows", 0)
            if total > 0 and old / total > 0.9:
                table_stats["status"] = "NEEDS_CLEANUP"
            elif total > 0 and old / total > 0.5:
                table_stats["status"] = "AGING"
            else:
                table_stats["status"] = "OK"

        return {"ok": True, "tables": stats}

    except Exception as e:
        logger.error("retention_stats_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.post("/retention-cleanup")
async def trigger_retention_cleanup(table: Optional[str] = None):
    """Trigger data retention cleanup.

    Can target a specific table or run cleanup on all tables.
    This is the manual fallback when the scheduled cleanup in the
    trading loop isn't running.

    Query params:
        table: Optional table name (e.g., 'market_factor_scores').
               If omitted, cleans all tables.
    """
    import time

    try:
        from polytrader.data.storage.retention_manager import RetentionManager

        database = get_database()
        manager = RetentionManager(database)

        start = time.perf_counter()

        valid_tables = {
            "market_factor_scores": manager.cleanup_market_factor_scores,
            "orderbook_snapshots": manager.cleanup_orderbook_snapshots,
            "ohlcv_bars": manager.cleanup_ohlcv_bars,
            "trades": manager.cleanup_trades,
            "strategy_results": manager.cleanup_strategy_results,
            "market_flow_metrics": manager.cleanup_market_flow_metrics,
        }

        if table:
            if table not in valid_tables:
                return {"ok": False, "error": f"Unknown table: {table}. Valid: {list(valid_tables.keys())}"}
            result = await valid_tables[table]()
            results = {table: result}
        else:
            results = await manager.cleanup_all()

        duration = round(time.perf_counter() - start, 2)
        total_deleted = sum(r["deleted"] for r in results.values())

        logger.warning(
            "manual_retention_cleanup_completed",
            table=table or "all",
            total_deleted=total_deleted,
            duration_seconds=duration,
        )

        return {
            "ok": True,
            "total_deleted": total_deleted,
            "duration_seconds": duration,
            "tables": results,
        }

    except Exception as e:
        logger.error("retention_cleanup_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}
