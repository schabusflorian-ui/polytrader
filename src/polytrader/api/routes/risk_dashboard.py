"""
Real-time Risk Dashboard WebSocket API.

Provides real-time risk metrics via WebSocket for professional traders.
"""

import asyncio
import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from polytrader.core.account_service import AccountService
from polytrader.data.storage import get_database
from polytrader.risk.polymarket.risk_attribution import RiskAttribution
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager
from polytrader.risk.polymarket.risk_monitor import RiskMonitor

router = APIRouter()

# Global instances
_risk_monitor: Optional[RiskMonitor] = None
_risk_attribution: Optional[RiskAttribution] = None
_risk_budget_manager: Optional[RiskBudgetManager] = None
_active_connections: set[WebSocket] = set()


def get_risk_monitor() -> RiskMonitor:
    """Get or create risk monitor."""
    global _risk_monitor
    if _risk_monitor is None:
        from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector
        from polytrader.risk.polymarket.risk_monitor import RiskMonitor

        database = get_database()
        account_service = AccountService(database=database)
        # API is read-only — no execution service needed for monitoring.
        drawdown_protector = MaximumDrawdownProtector(
            database=database, require_execution_service=False
        )
        _risk_monitor = RiskMonitor(
            drawdown_protector=drawdown_protector,
            account_service=account_service,
            database=database,
        )
    return _risk_monitor


def get_risk_attribution() -> RiskAttribution:
    """Get or create risk attribution."""
    global _risk_attribution
    if _risk_attribution is None:
        from polytrader.risk.polymarket.risk_attribution import RiskAttribution

        database = get_database()
        _risk_attribution = RiskAttribution(database=database)
    return _risk_attribution


def get_risk_budget_manager() -> RiskBudgetManager:
    """Get or create risk budget manager."""
    global _risk_budget_manager
    if _risk_budget_manager is None:
        from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager

        database = get_database()
        _risk_budget_manager = RiskBudgetManager(database=database)
    return _risk_budget_manager


async def broadcast_risk_update():
    """Broadcast risk updates to all connected clients."""
    if not _active_connections:
        return

    try:
        monitor = get_risk_monitor()
        attribution = get_risk_attribution()
        budget_manager = get_risk_budget_manager()

        # Get current metrics
        metrics, alerts = monitor.monitor()

        # Get attribution
        attribution_report = attribution.calculate_attribution()

        # Get budgets
        budgets = budget_manager.get_all_budgets()

        # Prepare update message
        update = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metrics": {
                "portfolio_exposure": str(metrics.portfolio_exposure),
                "portfolio_exposure_pct": metrics.portfolio_exposure_pct,
                "current_drawdown": metrics.current_drawdown,
                "drawdown_status": metrics.drawdown_status,
                "account_equity": str(metrics.account_equity),
                "position_count": metrics.position_count,
                "category_exposures": {
                    category: str(exposure)
                    for category, exposure in metrics.category_exposures.items()
                },
                "risk_limit_utilization": metrics.risk_limit_utilization,
            },
            "alerts": alerts,
            "attribution": {
                "strategy_attributions": {
                    name: {
                        "realized_pnl": str(attr.realized_pnl),
                        "unrealized_pnl": str(attr.unrealized_pnl),
                        "total_pnl": str(attr.total_pnl),
                        "exposure": str(attr.exposure),
                        "risk_contribution": attr.risk_contribution,
                        "position_count": attr.position_count,
                        "trade_count": attr.trade_count,
                    }
                    for name, attr in attribution_report.strategy_attributions.items()
                },
                "category_attributions": {
                    name: {
                        "total_pnl": str(attr.total_pnl),
                        "exposure": str(attr.exposure),
                        "position_count": attr.position_count,
                    }
                    for name, attr in attribution_report.category_attributions.items()
                },
                "concentration_metrics": attribution_report.concentration_metrics,
            },
            "budgets": {
                name: {
                    "max_exposure": str(budget.max_exposure),
                    "current_exposure": str(budget.current_exposure),
                    "current_utilization": budget.current_utilization,
                    "max_drawdown": budget.max_drawdown,
                    "performance_score": budget.performance_score,
                }
                for name, budget in budgets.items()
            },
        }

        # Broadcast to all connections
        disconnected = set()
        for connection in _active_connections:
            try:
                await connection.send_json(update)
            except (ConnectionError, RuntimeError) as e:
                from polytrader.core.logging import get_logger
                logger = get_logger(__name__)
                logger.debug("risk_dashboard_ws_send_failed", error=str(e))
                disconnected.add(connection)

        # Remove disconnected connections
        _active_connections -= disconnected

    except Exception as e:
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)
        logger.error("risk_dashboard_broadcast_error", error=str(e))


@router.websocket("/ws/risk")
async def risk_dashboard_websocket(websocket: WebSocket):
    """WebSocket endpoint for real-time risk updates.

    Clients receive updates every second with:
    - Current risk metrics
    - Attribution breakdown
    - Budget utilization
    - Alerts
    """
    await websocket.accept()
    _active_connections.add(websocket)

    try:
        # Send initial update
        await broadcast_risk_update()

        # Send updates every second
        while True:
            await asyncio.sleep(1)
            await broadcast_risk_update()

    except WebSocketDisconnect:
        _active_connections.discard(websocket)
    except Exception as e:
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)
        logger.error("risk_dashboard_websocket_error", error=str(e))
        _active_connections.discard(websocket)


@router.get("/risk/heatmap")
async def get_risk_heatmap(
    dimension: str = "strategy",  # strategy, category, time_to_resolution
):
    """Get risk heatmap data.

    Args:
        dimension: Heatmap dimension (strategy, category, time_to_resolution).

    Returns:
        Heatmap data for visualization.
    """
    try:
        monitor = get_risk_monitor()
        attribution = get_risk_attribution()

        metrics = monitor.get_current_metrics()
        attribution_report = attribution.calculate_attribution()

        if dimension == "strategy":
            heatmap_data = {
                "dimension": "strategy",
                "data": [
                    {
                        "strategy": name,
                        "exposure": str(attr.exposure),
                        "pnl": str(attr.total_pnl),
                        "risk_contribution": attr.risk_contribution,
                    }
                    for name, attr in attribution_report.strategy_attributions.items()
                ],
            }
        elif dimension == "category":
            heatmap_data = {
                "dimension": "category",
                "data": [
                    {
                        "category": name,
                        "exposure": str(attr.exposure),
                        "pnl": str(attr.total_pnl),
                        "position_count": attr.position_count,
                    }
                    for name, attr in attribution_report.category_attributions.items()
                ],
            }
        else:
            heatmap_data = {"dimension": dimension, "data": []}

        return heatmap_data

    except Exception as e:
        from fastapi import HTTPException
        from polytrader.core.logging import get_logger

        logger = get_logger(__name__)
        logger.error("risk_heatmap_error", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get risk heatmap: {str(e)}")

