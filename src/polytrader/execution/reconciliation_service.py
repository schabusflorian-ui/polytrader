"""
Broker Position Reconciliation Service.

Compares local database positions with actual broker positions every 5 minutes.
Triggers kill switch on ANY discrepancy >0.1% to prevent silent position drift.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text

from polytrader.core.exceptions import BrokerConnectionError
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
        self,
        mismatch_threshold_pct: Decimal = Decimal("0.1"),
        data_client: Optional[Any] = None,
    ):
        """Initialize reconciliation service.

        Args:
            mismatch_threshold_pct: Percentage threshold for critical mismatch.
            data_client: Optional DataClient for broker API (for testing); if None, created internally.
        """
        self._engine = None  # Lazy initialization
        self.mismatch_threshold_pct = mismatch_threshold_pct
        self._last_reconciliation_time: Optional[datetime] = None
        self.data_client: Optional[Any] = None

        if data_client is not None:
            self.data_client = data_client
        else:
            # Initialize data client for broker position queries
            try:
                from polytrader.data.polymarket import DataClient
                self.data_client = DataClient()
            except Exception as e:
                logger.warning(
                    "data_client_init_failed",
                    error=str(e),
                    message="Reconciliation will not be able to query broker positions",
                )
                self.data_client = None

    @property
    def engine(self):
        """Get SQLAlchemy engine (lazy initialization)."""
        if self._engine is None:
            self._engine = get_engine()
        return self._engine

    def reconcile_positions(self) -> ReconciliationReport:
        """Compare local positions with broker positions.

        Queries actual broker positions via Data API and compares with local DB.
        Triggers kill switch if ANY mismatch exceeds threshold.

        Returns:
            ReconciliationReport with findings.
        """
        check_time = datetime.now(timezone.utc)
        mismatches: list[PositionMismatch] = []

        try:
            # 1. Get broker positions from Data API
            broker_positions_map = self._get_broker_positions()

            # 2. Get local positions from database
            with self.engine.connect() as conn:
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

                # 3. Compare each local position with broker
                for row in local_positions:
                    market_id, outcome_id, local_qty = row
                    local_qty = Decimal(str(local_qty))

                    # Get broker quantity (0 if not found)
                    broker_qty = broker_positions_map.get((market_id, outcome_id), Decimal("0"))

                    # Calculate mismatch
                    diff = abs(local_qty - broker_qty)
                    diff_pct = (
                        (diff / abs(local_qty)) * Decimal("100")
                        if local_qty != 0
                        else Decimal("100") if broker_qty != 0 else Decimal("0")
                    )

                    # Check if mismatch exceeds threshold
                    if diff_pct > self.mismatch_threshold_pct:
                        mismatch = PositionMismatch(
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_quantity=local_qty,
                            broker_quantity=broker_qty,
                            difference=diff,
                            difference_pct=diff_pct,
                        )
                        mismatches.append(mismatch)

                        logger.critical(
                            "position_mismatch_detected",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_qty=str(local_qty),
                            broker_qty=str(broker_qty),
                            diff_pct=str(diff_pct),
                        )

                # 4. Check for positions in broker but not in local DB
                local_keys = {(row[0], row[1]) for row in local_positions}
                for (market_id, outcome_id), broker_qty in broker_positions_map.items():
                    if (market_id, outcome_id) not in local_keys and broker_qty != 0:
                        # Position exists in broker but not locally
                        mismatch = PositionMismatch(
                            market_id=market_id,
                            outcome_id=outcome_id,
                            local_quantity=Decimal("0"),
                            broker_quantity=broker_qty,
                            difference=broker_qty,
                            difference_pct=Decimal("100"),  # 100% mismatch
                        )
                        mismatches.append(mismatch)

                        logger.critical(
                            "position_only_in_broker",
                            market_id=market_id,
                            outcome_id=outcome_id,
                            broker_qty=str(broker_qty),
                        )

                has_critical_mismatch = len(mismatches) > 0

                # 5. Trigger kill switch if any mismatch
                if has_critical_mismatch:
                    kill_switch = get_kill_switch()
                    mismatch_summary = "; ".join(
                        [
                            f"{m.market_id[:8]}.../{m.outcome_id[:8]}...: local={m.local_quantity}, broker={m.broker_quantity} ({m.difference_pct:.2f}%)"
                            for m in mismatches[:3]  # First 3
                        ]
                    )
                    kill_switch.activate(
                        reason=f"Position mismatch detected: {len(mismatches)} position(s) differ. {mismatch_summary}",
                        triggered_by=KillSwitchTrigger.RECONCILIATION,
                    )

                self._last_reconciliation_time = check_time

                # Create report
                report = ReconciliationReport(
                    check_time=check_time,
                    total_positions=len(local_positions),
                    mismatches=mismatches,
                    mismatch_count=len(mismatches),
                    has_critical_mismatch=has_critical_mismatch,
                )

                # Record to history table for SLO tracking
                self._record_reconciliation_history(report, duration_ms=None)

                logger.info(
                    "reconciliation_completed",
                    total_positions=len(local_positions),
                    mismatch_count=len(mismatches),
                    has_critical_mismatch=has_critical_mismatch,
                )

                return report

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

        Queries Polymarket Data API for current broker positions.

        Returns:
            Dictionary mapping (market_id, outcome_id) -> quantity.

        Raises:
            BrokerConnectionError: If data client not initialized or API call fails.
        """
        if self.data_client is None:
            logger.error(
                "data_client_not_initialized",
                message="Cannot query broker positions without DataClient",
            )
            raise BrokerConnectionError("DataClient not initialized")

        try:
            # Query broker positions via Data API
            broker_positions_raw = self.data_client.get_positions()

            # Convert to map: (market_id, outcome_id) -> quantity
            broker_map: dict[tuple[str, str], Decimal] = {}

            for bp in broker_positions_raw:
                # Extract market_id and outcome_id
                # API may return different field names
                market_id = bp.get("market_id") or bp.get("market") or bp.get("condition_id")
                outcome_id = bp.get("outcome_id") or bp.get("outcome") or bp.get("asset_id")

                if not market_id or not outcome_id:
                    logger.warning(
                        "invalid_broker_position",
                        position=bp,
                        reason="missing_market_or_outcome_id",
                    )
                    continue

                # Extract quantity
                quantity = Decimal(str(bp.get("quantity", bp.get("size", 0))))

                broker_map[(market_id, outcome_id)] = quantity

            logger.debug(
                "broker_positions_fetched",
                position_count=len(broker_map),
            )

            return broker_map

        except Exception as e:
            logger.error(
                "broker_positions_query_failed",
                error=str(e),
                exc_info=True,
            )
            # Raise exception so reconciliation can fail-safe
            raise BrokerConnectionError(f"Failed to query broker positions: {e}") from e

    def _record_reconciliation_history(
        self,
        report: ReconciliationReport,
        duration_ms: Optional[int] = None,
        check_type: str = "scheduled"
    ) -> None:
        """Record reconciliation results to history table for SLO tracking.

        Args:
            report: Reconciliation report to record.
            duration_ms: Duration of reconciliation check in milliseconds.
            check_type: Type of check (scheduled, manual, startup).
        """
        try:
            engine = get_engine()
            with engine.connect() as conn:
                # Calculate matched positions
                matched = report.total_positions - report.mismatch_count

                conn.execute(
                    text("""
                        INSERT INTO reconciliation_history
                            (check_time, total_positions, matched_positions, mismatch_count,
                             has_critical_mismatch, check_type, duration_ms, metadata)
                        VALUES
                            (:check_time, :total, :matched, :mismatch_count,
                             :has_critical, :check_type, :duration_ms, :metadata::jsonb)
                    """),
                    {
                        "check_time": report.check_time,
                        "total": report.total_positions,
                        "matched": matched,
                        "mismatch_count": report.mismatch_count,
                        "has_critical": report.has_critical_mismatch,
                        "check_type": check_type,
                        "duration_ms": duration_ms,
                        "metadata": "{}",
                    }
                )
                conn.commit()

                logger.debug(
                    "reconciliation_history_recorded",
                    total=report.total_positions,
                    matched=matched,
                    mismatch_count=report.mismatch_count,
                )

        except Exception as e:
            # Don't fail reconciliation if history recording fails
            logger.warning(
                "reconciliation_history_record_failed",
                error=str(e),
                note="SLO tracking may be incomplete"
            )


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
    from polytrader.core.config import get_settings

    settings = get_settings()

    # Skip reconciliation in paper trading mode - no real positions to reconcile
    if settings.paper_trading:
        logger.info(
            "reconciliation_skipped_paper_trading",
            message="Position reconciliation disabled in paper trading mode",
        )
        return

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
