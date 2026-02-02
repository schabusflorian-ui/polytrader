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
