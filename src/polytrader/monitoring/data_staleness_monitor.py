"""
Data Staleness Monitor - Detects and prevents trading on stale market data.

Checks market data timestamps every 30 seconds.
Pauses trading on markets with data >5 minutes old.
Triggers kill switch if >5 markets have stale data (systemic issue).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.data.storage.database import get_engine
from polytrader.orchestration.kill_switch import KillSwitchTrigger, get_kill_switch

logger = get_logger(__name__)


@dataclass
class StaleDataReport:
    """Report on stale market data."""

    check_time: datetime
    total_markets_checked: int
    stale_markets_count: int
    stale_market_ids: list[str]
    max_staleness_minutes: float
    is_systemic: bool  # True if >5 markets are stale


class DataStalenessMonitor:
    """Monitors market data freshness and halts trading on stale data."""

    def __init__(
        self,
        staleness_threshold_seconds: int = 300,  # 5 minutes
        systemic_threshold: int = 5,  # >5 stale markets = systemic issue
    ):
        """Initialize staleness monitor.

        Args:
            staleness_threshold_seconds: Data older than this is considered stale.
            systemic_threshold: Number of stale markets to trigger kill switch.
        """
        self.engine = get_engine()
        self.staleness_threshold_seconds = staleness_threshold_seconds
        self.systemic_threshold = systemic_threshold
        self._stale_markets: set[str] = set()
        self._last_check_time: Optional[datetime] = None

    def check_market_data_staleness(self) -> StaleDataReport:
        """Check all markets for stale data.

        Returns:
            StaleDataReport with findings.
        """
        check_time = datetime.utcnow()
        staleness_cutoff = check_time - timedelta(
            seconds=self.staleness_threshold_seconds
        )

        try:
            with self.engine.connect() as conn:
                # Check markets table (last updated_at)
                result = conn.execute(
                    text("""
                        SELECT
                            COUNT(*) as total_markets,
                            COUNT(CASE WHEN updated_at < :cutoff THEN 1 END) as stale_count,
                            ARRAY_AGG(
                                CASE WHEN updated_at < :cutoff THEN id END
                            ) FILTER (WHERE updated_at < :cutoff) as stale_market_ids,
                            MAX(
                                EXTRACT(EPOCH FROM (:check_time - updated_at)) / 60
                            ) as max_staleness_minutes
                        FROM markets
                        WHERE status = 'open'
                    """),
                    {
                        "cutoff": staleness_cutoff,
                        "check_time": check_time,
                    },
                )

                row = result.fetchone()

                total_markets = row[0] or 0
                stale_count = row[1] or 0
                stale_market_ids = row[2] or []
                max_staleness_minutes = row[3] or 0.0

                # Filter out None values from stale_market_ids
                stale_market_ids = [mid for mid in stale_market_ids if mid is not None]

                is_systemic = stale_count > self.systemic_threshold

                self._last_check_time = check_time
                self._stale_markets = set(stale_market_ids)

                return StaleDataReport(
                    check_time=check_time,
                    total_markets_checked=total_markets,
                    stale_markets_count=stale_count,
                    stale_market_ids=stale_market_ids,
                    max_staleness_minutes=max_staleness_minutes,
                    is_systemic=is_systemic,
                )

        except Exception as e:
            logger.error(
                "staleness_check_failed",
                error=str(e),
                exc_info=True,
            )

            # Return fail-safe report (assume systemic issue)
            return StaleDataReport(
                check_time=check_time,
                total_markets_checked=0,
                stale_markets_count=999,  # Large number to trigger alerts
                stale_market_ids=[],
                max_staleness_minutes=999.0,
                is_systemic=True,
            )

    def is_market_stale(self, market_id: str) -> bool:
        """Fast check if a specific market has stale data.

        Args:
            market_id: Market to check.

        Returns:
            True if market data is stale.
        """
        return market_id in self._stale_markets

    def get_stale_markets(self) -> set[str]:
        """Get set of markets with stale data.

        Returns:
            Set of stale market IDs.
        """
        return self._stale_markets.copy()


# Global singleton instance
_staleness_monitor: Optional[DataStalenessMonitor] = None


def get_staleness_monitor() -> DataStalenessMonitor:
    """Get global staleness monitor instance.

    Returns:
        DataStalenessMonitor singleton.
    """
    global _staleness_monitor
    if _staleness_monitor is None:
        _staleness_monitor = DataStalenessMonitor()
    return _staleness_monitor


async def staleness_monitor_loop(check_interval: int = 30) -> None:
    """Background task to monitor data staleness.

    Args:
        check_interval: Seconds between checks (default: 30).
    """
    monitor = get_staleness_monitor()
    kill_switch = get_kill_switch()

    logger.info(
        "staleness_monitor_started",
        check_interval=check_interval,
        staleness_threshold_seconds=monitor.staleness_threshold_seconds,
        systemic_threshold=monitor.systemic_threshold,
    )

    consecutive_systemic_failures = 0

    while True:
        try:
            report = monitor.check_market_data_staleness()

            if report.stale_markets_count > 0:
                logger.warning(
                    "stale_data_detected",
                    stale_count=report.stale_markets_count,
                    total_markets=report.total_markets_checked,
                    max_staleness_minutes=report.max_staleness_minutes,
                    is_systemic=report.is_systemic,
                    stale_market_sample=report.stale_market_ids[:5],
                )

                # Check if systemic issue
                if report.is_systemic:
                    consecutive_systemic_failures += 1

                    if consecutive_systemic_failures >= 2:
                        # Systemic staleness detected for 2 consecutive checks → trigger kill switch
                        logger.critical(
                            "systemic_staleness_detected",
                            stale_count=report.stale_markets_count,
                            consecutive_failures=consecutive_systemic_failures,
                        )

                        kill_switch.activate(
                            reason=f"Systemic data staleness: {report.stale_markets_count} markets with data >{report.max_staleness_minutes:.1f} min old",
                            triggered_by=KillSwitchTrigger.STALENESS,
                        )
                else:
                    consecutive_systemic_failures = 0

            else:
                # All data fresh
                consecutive_systemic_failures = 0

                if report.total_markets_checked > 0:
                    logger.debug(
                        "data_freshness_ok",
                        total_markets=report.total_markets_checked,
                    )

            await asyncio.sleep(check_interval)

        except Exception as e:
            logger.error(
                "staleness_monitor_error",
                error=str(e),
                exc_info=True,
            )
            await asyncio.sleep(check_interval)


def should_allow_trading(market_id: str) -> bool:
    """Check if trading should be allowed on a market.

    This is the fast-path check called by trading loop for each market.

    Args:
        market_id: Market to check.

    Returns:
        True if trading is allowed (data is fresh), False if data is stale.
    """
    monitor = get_staleness_monitor()

    # Fast check: is this market in the stale set?
    if monitor.is_market_stale(market_id):
        logger.debug(
            "trading_blocked_stale_data",
            market_id=market_id,
        )
        return False

    return True
