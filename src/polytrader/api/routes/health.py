"""
Health check and system status endpoints.

Provides comprehensive health checks for all system components,
including database circuit breaker status.
"""

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from polytrader.core.cache import CacheHealthCheck, is_redis_cache
from polytrader.core.circuit_breaker import get_circuit_breaker
from polytrader.core.database_circuit_breaker import (
    DatabaseHealthCheck,
    get_db_circuit_breaker,
)
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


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
        except Exception:
            # Circuit breaker not initialized yet
            components[api_name] = "unknown"
    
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
    """
    try:
        db = get_database()
        pool_status = db.get_pool_status()
        
        # Check if we have available connections
        if pool_status["utilization"] >= 1.0:
            return {"ready": False, "reason": "Connection pool exhausted"}
        
        return {"ready": True}
    except Exception as e:
        return {"ready": False, "reason": str(e)}


@router.get("/live")
async def liveness_check():
    """Kubernetes-style liveness probe.
    
    Returns 200 if application is alive (even if degraded).
    """
    return {"alive": True}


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
        from polytrader.core.config import get_settings
        settings = get_settings()
        database_url = getattr(settings, "database_url", None) or ""
        if not database_url:
            return {"ok": False, "error": "DATABASE_URL not configured"}
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        engine = create_engine(database_url)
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
                except Exception:
                    pass  # Column may exist with different type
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
            except Exception:
                pass  # Schema may not have bootstrap column names
            conn.commit()
        logger.info("migration_run", table="trader_composite_scores", status="ok")
        return {"ok": True, "message": "trader_composite_scores and trader_profiles columns created or updated"}
    except Exception as e:
        logger.error("migration_failed", error=str(e), exc_info=True)
        return {"ok": False, "error": str(e)}


@router.get("/cache")
async def cache_health():
    """Cache health check with detailed status.
    
    Returns:
        Cache health details including type and stats.
    """
    try:
        cache_health_check = CacheHealthCheck()
        status = cache_health_check.get_status()
        
        return {
            "status": "healthy" if status["healthy"] else "unhealthy",
            "type": status.get("type", "unknown"),
            "is_redis": is_redis_cache(),
            "stats": status.get("stats", {}),
        }
    except Exception as e:
        logger.error("cache_health_check_failed", error=str(e))
        return {
            "status": "unhealthy",
            "error": str(e),
        }
