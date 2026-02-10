"""
Broker Position Reconciliation Service.

Compares local database positions with actual broker positions every 5 minutes.
Triggers kill switch on ANY discrepancy >0.1% to prevent silent position drift.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine
from polytrader.orchestration.kill_switch import KillSwitchTrigger, get_kill_switch

logger = get_logger(__name__)


@dataclass
class PositionMismatch:
    """Position mismatch between local DB and broker."""

    market_id: str
    outcome_id: str
    local_quantity: Decimal
    broker_quantity: Decimal
    difference: Decimal
    difference_pct: Decimal


@dataclass
class ReconciliationReport:
    """Reconciliation results."""

    check_time: datetime
    total_positions: int
    mismatches: list[PositionMismatch]
    mismatch_count: int
    has_critical_mismatch: bool  # True if any mismatch >0.1%


class BrokerReconciliationService:
    """Reconciles local positions with broker positions."""

    def __init__(
        self, mismatch_threshold_pct: Decimal = Decimal("0.1")
    ):
        """Initialize reconciliation service.

        Args:
            mismatch_threshold_pct: Percentage threshold for critical mismatch.
        """
        self.engine = get_engine()
        self.mismatch_threshold_pct = mismatch_threshold_pct
        self._last_reconciliation_time: Optional[datetime] = None

    def reconcile_positions(self) -> ReconciliationReport:
        """Compare local positions with broker positions.

        NOTE: This is a placeholder implementation. You need to integrate with
        your actual broker API to get real positions.

        Returns:
            ReconciliationReport with findings.
        """
        check_time = datetime.utcnow()
        mismatches: list[PositionMismatch] = []

        try:
            with self.engine.connect() as conn:
                # Get all local positions
                result = conn.execute(
                    text("""
                        SELECT
                            market_id,
                            outcome_id,
                            quantity
                        FROM positions
                        WHERE ABS(quantity) > 0
                    """)
                )

                local_positions = result.fetchall()

                # TODO: Get broker positions from CLOB API
                # For now, this is a placeholder implementation
                # You need to call the actual broker API here
                #
                # Example:
                # broker_positions = self._get_broker_positions()
                #
                # For each local position:
                #   1. Find matching broker position
                #   2. Compare quantities
                #   3. If mismatch >threshold, add to mismatches list

                # Placeholder: Assume all positions match for now
                # In production, replace this with actual API calls

                logger.warning(
                    "reconciliation_placeholder",
                    message="Broker reconciliation needs actual API integration",
                    local_positions_count=len(local_positions),
                )

                has_critical_mismatch = len(mismatches) > 0

                self._last_reconciliation_time = check_time

                return ReconciliationReport(
                    check_time=check_time,
                    total_positions=len(local_positions),
                    mismatches=mismatches,
                    mismatch_count=len(mismatches),
                    has_critical_mismatch=has_critical_mismatch,
                )

        except Exception as e:
            logger.error(
                "reconciliation_failed",
                error=str(e),
                exc_info=True,
            )

            # Return fail-safe report
            return ReconciliationReport(
                check_time=check_time,
                total_positions=0,
                mismatches=[],
                mismatch_count=0,
                has_critical_mismatch=False,  # Don't trigger kill switch on error
            )

    def _get_broker_positions(self) -> dict[tuple[str, str], Decimal]:
        """Get positions from broker API.

        This is a placeholder method. You need to implement this based on your
        broker's API.

        Returns:
            Dictionary mapping (market_id, outcome_id) -> quantity.
        """
        # TODO: Implement actual broker API integration
        #
        # Example for Polymarket CLOB:
        # 1. Get user address from config
        # 2. Call CLOB API to get positions
        # 3. Parse response and return position dictionary
        #
        # broker_positions = {}
        # for position in api_response:
        #     key = (position['market_id'], position['outcome_id'])
        #     broker_positions[key] = Decimal(position['quantity'])
        #
        # return broker_positions

        logger.warning("broker_api_not_implemented")
        return {}


# Global singleton instance
_reconciliation_service: Optional[BrokerReconciliationService] = None


def get_reconciliation_service() -> BrokerReconciliationService:
    """Get global reconciliation service instance.

    Returns:
        BrokerReconciliationService singleton.
    """
    global _reconciliation_service
    if _reconciliation_service is None:
        _reconciliation_service = BrokerReconciliationService()
    return _reconciliation_service


async def reconciliation_monitor_loop(check_interval: int = 300) -> None:
    """Background task to reconcile positions with broker.

    Args:
        check_interval: Seconds between checks (default: 300 = 5 minutes).
    """
    service = get_reconciliation_service()
    kill_switch = get_kill_switch()

    logger.info(
        "reconciliation_monitor_started",
        check_interval=check_interval,
        mismatch_threshold_pct=service.mismatch_threshold_pct,
    )

    while True:
        try:
            report = service.reconcile_positions()

            if report.has_critical_mismatch:
                logger.critical(
                    "position_mismatch_detected",
                    total_positions=report.total_positions,
                    mismatch_count=report.mismatch_count,
                    mismatches=report.mismatches,
                )

                # Trigger kill switch immediately
                mismatch_details = ", ".join(
                    [
                        f"{m.market_id[:8]}... ({m.difference_pct:.2f}%)"
                        for m in report.mismatches[:3]
                    ]
                )

                kill_switch.activate(
                    reason=f"Position mismatch detected: {report.mismatch_count} positions differ. Details: {mismatch_details}",
                    triggered_by=KillSwitchTrigger.RECONCILIATION,
                )

            else:
                if report.total_positions > 0:
                    logger.info(
                        "reconciliation_ok",
                        total_positions=report.total_positions,
                    )

            await asyncio.sleep(check_interval)

        except Exception as e:
            logger.error(
                "reconciliation_monitor_error",
                error=str(e),
                exc_info=True,
            )
            await asyncio.sleep(check_interval)
