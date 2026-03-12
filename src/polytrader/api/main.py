"""
FastAPI application for Polytrader frontend API.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import traceback

from polytrader.api.routes import (
    accounts,
    alerts,
    analytics,
    backtest,
    bet_results,
    calibration,
    clv,
    correlation,
    cross_platform,
    data,
    health,
    ic_analysis,
    intelligence,
    kelly,
    metrics,
    notifications,
    performance,
    portfolio_monitor,
    prometheus_webhook,
    regime,
    risk,
    risk_controls,
    risk_dashboard,
    safety_controls,
    strategies,
    strategy_analytics,
    strategy_control,
    strategy_state,
    testing,
    trader_detection,
    uma,
    unified_signals,
)
from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging
from polytrader.observability.middleware import ObservabilityMiddleware

# CRITICAL: Initialize logging first, before any loggers are created
# This enables Railway log filtering (drops INFO/DEBUG to prevent rate limiting)
setup_logging()
from polytrader.observability.tracing import (
    instrument_fastapi,
    instrument_httpx,
    instrument_sqlalchemy,
    setup_tracing,
)

logger = get_logger(__name__)
settings = get_settings()

# Initialize strategy registry at module level
_strategy_registry_initialized = False

def init_strategy_registry():
    """Initialize and register all available strategies.

    NOTE: This function is NO LONGER called during API startup (as of Phase 3 optimization).
    Strategies are now lazy-loaded via routes/strategies.py get_registry().
    This function remains for backwards compatibility if explicit initialization is needed.

    See: docs/deployment/RIGHT_SIZING_GUIDE.md Phase 3
    """
    global _strategy_registry_initialized
    if _strategy_registry_initialized:
        return
    
    try:
        from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
        from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
        from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
        from polytrader.api.routes.strategies import get_registry
        
        registry = get_registry()
        
        # Register Agent 1 (Value Hunter) strategies
        registry.register(
            ValueBasedMarketSelection,
            default_config={
                "margin_of_safety": 0.2,
                "min_edge_threshold": 0.05,
                "min_confidence": 0.7,
            },
            description="Value-based market selection - identifies mispriced markets",
            tags=["value", "agent_01", "value_hunter"],
        )
        
        registry.register(
            ClearWinDetection,
            default_config={
                "confidence_threshold": 0.85,
                "max_price_threshold": 0.15,
            },
            description="Clear win detection - identifies near-certain outcomes",
            tags=["clear_win", "agent_01", "value_hunter"],
        )
        
        _strategy_registry_initialized = True
        logger.info("strategies_registered", count=2, strategies=["value_based_market_selection", "clear_win_detection"])
        
    except Exception as e:
        logger.error("strategy_registration_failed", error=str(e))

# Setup OpenTelemetry tracing
try:
    setup_tracing()
    instrument_httpx()
    instrument_sqlalchemy()
    logger.info("opentelemetry_setup_complete")
except Exception as e:
    logger.warning("opentelemetry_setup_failed", error=str(e))

# Lifespan context manager for startup/shutdown events
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle events.

    Startup: Initialize strategies and background services.
    Shutdown: Cleanup resources.
    """
    import asyncio

    # --- STARTUP ---
    # OPTIMIZATION: Strategy registry is lazy-loaded on first use (see routes/strategies.py get_registry())
    # This defers ML library imports until needed, reducing API startup memory from ~3GB → <500MB
    # Strategies are loaded when first API call accesses them
    # See: docs/deployment/RIGHT_SIZING_GUIDE.md Phase 3
    logger.info("api_startup_complete_strategies_will_lazy_load")

    # Background service tasks - started with delay to allow healthcheck to pass first
    correlation_task = None
    alert_delivery_task = None
    reconciliation_task = None
    latency_monitor_task = None

    async def start_background_services_delayed():
        """Start background services after a delay.

        This allows the API healthcheck to pass first, preventing Railway
        from marking the deployment as failed while waiting for database
        connections during startup.
        """
        nonlocal correlation_task, alert_delivery_task, reconciliation_task, latency_monitor_task

        try:
            # Wait for healthcheck to pass (Railway healthcheck timeout is 120s)
            logger.warning("background_services_delay_starting", delay_seconds=10)
            await asyncio.sleep(10)
            logger.warning("starting_background_services_delayed", delay_seconds=10)
        except Exception as e:
            logger.error("background_services_delay_failed", error=str(e), exc_info=True)

        # Start correlation monitor service (Agent 11)
        try:
            logger.warning("starting_correlation_monitor")
            from polytrader.api.routes.risk import get_correlation_monitor
            monitor = get_correlation_monitor()
            correlation_task = asyncio.create_task(monitor.start())
            logger.warning("correlation_monitor_started", update_interval_seconds=monitor.update_interval)
        except Exception as e:
            logger.error("correlation_monitor_startup_failed", error=str(e), exc_info=True)

        # Start alert delivery background task
        try:
            logger.warning("starting_alert_delivery")
            from polytrader.monitoring.alert_delivery import get_alert_delivery_service

            async def alert_delivery_loop():
                """Background task to deliver pending alerts."""
                alert_service = get_alert_delivery_service()
                while True:
                    try:
                        delivered = await alert_service.deliver_pending_alerts()
                        if delivered.get("total", 0) > 0:
                            logger.info("alerts_delivered", count=delivered.get("delivered", 0))
                        await asyncio.sleep(30)  # Check every 30 seconds
                    except asyncio.CancelledError:
                        logger.info("alert_delivery_loop_cancelled")
                        break
                    except Exception as e:
                        logger.error("alert_delivery_failed", error=str(e))
                        await asyncio.sleep(60)  # Back off on error

            alert_delivery_task = asyncio.create_task(alert_delivery_loop())
            logger.warning("alert_delivery_task_started")
        except Exception as e:
            logger.error("alert_delivery_startup_failed", error=str(e), exc_info=True)

        # Start position reconciliation background task
        try:
            logger.warning("starting_reconciliation")
            from polytrader.execution.reconciliation_service import reconciliation_monitor_loop

            reconciliation_task = asyncio.create_task(reconciliation_monitor_loop(check_interval=300))
            logger.warning("reconciliation_task_started", interval_seconds=300)
        except Exception as e:
            logger.error("reconciliation_startup_failed", error=str(e), exc_info=True)

        # Start latency budget monitor
        try:
            logger.warning("starting_latency_budget_monitor")
            from polytrader.monitoring.latency_budget_monitor import LatencyBudgetMonitor

            monitor = LatencyBudgetMonitor(check_interval_seconds=60.0)
            latency_monitor_task = asyncio.create_task(monitor.start())
            logger.warning("latency_budget_monitor_started", check_interval_seconds=60.0)
        except Exception as e:
            logger.error("latency_budget_monitor_startup_failed", error=str(e), exc_info=True)

        logger.warning("background_services_startup_complete")

    # Start background services in a separate task (non-blocking)
    background_starter = asyncio.create_task(start_background_services_delayed())
    logger.warning("background_starter_task_created", task_name="start_background_services_delayed")

    logger.warning("api_startup_complete")

    yield  # Application runs here

    # --- SHUTDOWN ---
    # Runs when the process receives SIGTERM (e.g. Railway deployment replacement) or server exit.
    # Uvicorn stops accepting connections and runs this block; we cancel background tasks so shutdown is predictable.
    logger.info("api_shutdown_starting")

    # Cancel background starter if still running
    if background_starter is not None and not background_starter.done():
        logger.info("cancelling_background_starter")
        background_starter.cancel()
        try:
            await asyncio.wait_for(background_starter, timeout=2.0)
        except (asyncio.CancelledError, asyncio.TimeoutError):
            pass

    # Cancel all background tasks
    for task_name, task in [
        ("correlation_monitor", correlation_task),
        ("alert_delivery", alert_delivery_task),
        ("reconciliation", reconciliation_task),
        ("latency_budget_monitor", latency_monitor_task),
    ]:
        if task is not None and not task.done():
            logger.info("cancelling_background_task", task=task_name)
            task.cancel()
            try:
                await asyncio.wait_for(task, timeout=5.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass

    logger.info("api_shutdown_complete")


# Create FastAPI app with lifespan handler
app = FastAPI(
    title="Polytrader API",
    description="Internal API for validation, data inspection, and feature testing",
    version="0.1.0",
    lifespan=lifespan,
)

# Instrument FastAPI with OpenTelemetry
try:
    instrument_fastapi(app)
except Exception as e:
    logger.warning("fastapi_instrumentation_failed", error=str(e))

# Add observability middleware
app.add_middleware(ObservabilityMiddleware)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for internal use
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add exception handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler for debugging."""
    logger.error(
        "unhandled_exception",
        error=str(exc),
        traceback=traceback.format_exc(),
        path=request.url.path,
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": str(exc),
            "type": type(exc).__name__,
            "traceback": traceback.format_exc() if settings.is_development() else None,
        },
    )


# Register route modules
app.include_router(strategies.router, prefix="/api/strategies", tags=["strategies"])
app.include_router(strategy_analytics.router, prefix="/api/strategy-analytics", tags=["strategy-analytics"])
app.include_router(strategy_control.router, prefix="/api/strategy-control", tags=["strategy-control"])
app.include_router(data.router, prefix="/api/data", tags=["data"])
app.include_router(performance.router, prefix="/api/performance", tags=["performance"])
app.include_router(testing.router, prefix="/api/testing", tags=["testing"])
app.include_router(uma.router, prefix="/api/uma", tags=["uma"])
app.include_router(notifications.router, prefix="/api/notifications", tags=["notifications"])
app.include_router(alerts.router, prefix="/api/alerts", tags=["alerts"])
app.include_router(accounts.router, prefix="/api/accounts", tags=["accounts"])
app.include_router(strategy_state.router, prefix="/api/strategy-state", tags=["strategy-state"])
app.include_router(analytics.router, prefix="/api", tags=["analytics"])
app.include_router(metrics.router, prefix="/api", tags=["metrics"])  # /api/metrics for Prometheus
app.include_router(
    prometheus_webhook.router, prefix="/api/prometheus", tags=["prometheus"]
)  # /api/prometheus/webhook
app.include_router(risk.router, prefix="/api/risk", tags=["risk"])  # /api/risk/* endpoints
app.include_router(risk_controls.router, prefix="/api", tags=["risk-controls"])  # /api/risk-controls/* endpoints
app.include_router(safety_controls.router, prefix="/api/safety", tags=["safety"])  # /api/safety/* endpoints
app.include_router(intelligence.router, prefix="/api", tags=["intelligence"])  # /api/intelligence/* endpoints
app.include_router(risk_dashboard.router, prefix="/api/risk", tags=["risk-dashboard"])  # /api/risk/ws/risk, /api/risk/heatmap
app.include_router(unified_signals.router, prefix="/api", tags=["unified-signals"])  # /api/unified-signals/* endpoints
app.include_router(cross_platform.router, prefix="/api", tags=["cross-platform"])  # /api/cross-platform/* endpoints
app.include_router(correlation.router, prefix="/api", tags=["correlation"])  # /api/analytics/correlation/* endpoints
app.include_router(kelly.router, prefix="/api", tags=["kelly"])  # /api/analytics/kelly/* endpoints
app.include_router(backtest.router, prefix="/api", tags=["backtest"])  # /api/analytics/backtest/* endpoints
app.include_router(regime.router, prefix="/api", tags=["regime"])  # /api/analytics/regime/* endpoints
app.include_router(clv.router, prefix="/api", tags=["clv"])  # /api/analytics/clv/* endpoints
app.include_router(calibration.router, prefix="/api", tags=["calibration"])  # /api/analytics/calibration/* endpoints
app.include_router(bet_results.router, prefix="/api", tags=["bet-results"])  # /api/analytics/bet-results/* endpoints
app.include_router(portfolio_monitor.router, prefix="/api", tags=["portfolio"])  # /api/analytics/portfolio/* endpoints
app.include_router(trader_detection.router, prefix="/api", tags=["trader-detection"])  # /api/traders/* endpoints
app.include_router(ic_analysis.router, prefix="/api", tags=["ic-analysis"])  # /api/analytics/ic/* endpoints
app.include_router(health.router)  # /health/* endpoints


@app.get("/")
async def root():
    """Root endpoint."""
    return {"message": "Polytrader API", "version": "0.1.0"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "polytrader.api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.api_reload,
    )
