#!/usr/bin/env python3
"""
Data validation for agent backtesting.

Validates that historical data is available and complete for each agent's
backtesting needs.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage import get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DataValidationReport:
    """Data validation report for an agent."""
    
    agent_id: int
    agent_name: str
    ohlcv_bars_available: int
    markets_covered: int
    date_range_start: Optional[datetime]
    date_range_end: Optional[datetime]
    resolutions_available: int
    whale_data_available: bool
    orderbook_data_available: bool
    data_quality_score: float
    blockers: list[str]
    warnings: list[str]
    ready_for_backtest: bool


class BacktestDataValidator:
    """Validates historical data for agent backtesting."""

    def __init__(self):
        """Initialize validator."""
        self.database = get_database()

    def validate_for_agent(self, agent_id: int) -> DataValidationReport:
        """Validate data availability for a specific agent.

        Args:
            agent_id: Agent ID (1-6).

        Returns:
            DataValidationReport with data quality metrics.
        """
        agent_names = {
            1: "Value Hunter",
            2: "Sentiment Trader",
            3: "Arbitrage Specialist",
            4: "Information Edge",
            5: "Timing Master",
            6: "Market Maker",
        }

        agent_name = agent_names.get(agent_id, f"Agent {agent_id}")
        blockers = []
        warnings = []

        # Check OHLCV data
        ohlcv_count, markets_count, date_start, date_end = self._check_ohlcv_data()
        
        if ohlcv_count == 0:
            blockers.append("No OHLCV data available")
        elif ohlcv_count < 1000:
            warnings.append(f"Limited OHLCV data ({ohlcv_count} bars)")

        # Check market resolutions
        resolutions_count = self._check_resolutions()
        
        if resolutions_count == 0:
            warnings.append("No market resolutions found - P&L calculation may be limited")

        # Check agent-specific data
        whale_data = False
        orderbook_data = False

        if agent_id in [2, 4]:  # Agents that need whale data
            whale_data = self._check_whale_data()
            if not whale_data:
                warnings.append("Whale data not available - some strategies may not work")

        if agent_id in [4, 6]:  # Agents that need orderbook data
            orderbook_data = self._check_orderbook_data()
            if not orderbook_data:
                warnings.append("Orderbook data not available - will use mid-price proxy")

        # Calculate data quality score
        quality_score = self._calculate_quality_score(
            ohlcv_count, resolutions_count, whale_data, orderbook_data
        )

        # Determine if ready
        ready = len(blockers) == 0 and ohlcv_count >= 100

        return DataValidationReport(
            agent_id=agent_id,
            agent_name=agent_name,
            ohlcv_bars_available=ohlcv_count,
            markets_covered=markets_count,
            date_range_start=date_start,
            date_range_end=date_end,
            resolutions_available=resolutions_count,
            whale_data_available=whale_data,
            orderbook_data_available=orderbook_data,
            data_quality_score=quality_score,
            blockers=blockers,
            warnings=warnings,
            ready_for_backtest=ready,
        )

    def _check_ohlcv_data(self) -> tuple[int, int, Optional[datetime], Optional[datetime]]:
        """Check OHLCV data availability.

        Returns:
            Tuple of (bar_count, market_count, earliest_date, latest_date).
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import OHLCVBarModel
            from sqlalchemy import func

            # Count total bars
            bar_count = session.query(func.count(OHLCVBarModel.id)).scalar() or 0

            # Count unique markets
            market_count = session.query(
                func.count(func.distinct(OHLCVBarModel.market_id))
            ).scalar() or 0

            # Get date range
            if bar_count > 0:
                date_start = session.query(func.min(OHLCVBarModel.timestamp)).scalar()
                date_end = session.query(func.max(OHLCVBarModel.timestamp)).scalar()
            else:
                date_start = None
                date_end = None

            return (bar_count, market_count, date_start, date_end)

    def _check_resolutions(self) -> int:
        """Check market resolution data.

        Returns:
            Number of resolved markets.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel
            from sqlalchemy import func

            count = session.query(func.count(MarketModel.id)).filter(
                MarketModel.resolved_outcome_id.isnot(None)
            ).scalar() or 0

            return count

    def _check_whale_data(self) -> bool:
        """Check if whale trader data is available.

        Returns:
            True if whale data exists.
        """
        try:
            with self.database.session() as session:
                from polytrader.data.storage.models import WhaleTraderModel
                from sqlalchemy import func

                count = session.query(func.count(WhaleTraderModel.trader_id)).scalar() or 0
                return count > 0
        except Exception:
            return False

    def _check_orderbook_data(self) -> bool:
        """Check if orderbook snapshot data is available.

        Returns:
            True if orderbook data exists.
        """
        with self.database.session() as session:
            from polytrader.data.storage.models import OrderbookSnapshotModel
            from sqlalchemy import func

            count = session.query(func.count(OrderbookSnapshotModel.id)).scalar() or 0
            return count > 0

    def _calculate_quality_score(
        self,
        ohlcv_count: int,
        resolutions_count: int,
        whale_data: bool,
        orderbook_data: bool,
    ) -> float:
        """Calculate overall data quality score.

        Args:
            ohlcv_count: Number of OHLCV bars.
            resolutions_count: Number of resolutions.
            whale_data: Whale data available.
            orderbook_data: Orderbook data available.

        Returns:
            Quality score (0.0 - 1.0).
        """
        score = 0.0

        # OHLCV data (50% weight)
        if ohlcv_count >= 100000:
            score += 0.5
        elif ohlcv_count >= 10000:
            score += 0.3
        elif ohlcv_count >= 1000:
            score += 0.1

        # Resolution data (30% weight)
        if resolutions_count >= 1000:
            score += 0.3
        elif resolutions_count >= 100:
            score += 0.2
        elif resolutions_count >= 10:
            score += 0.1

        # Whale data (10% weight)
        if whale_data:
            score += 0.1

        # Orderbook data (10% weight)
        if orderbook_data:
            score += 0.1

        return score

    def generate_report(self, report: DataValidationReport) -> str:
        """Generate text report.

        Args:
            report: DataValidationReport.

        Returns:
            Formatted text report.
        """
        lines = []
        lines.append("=" * 80)
        lines.append(f"DATA VALIDATION REPORT: {report.agent_name} (Agent {report.agent_id})")
        lines.append("=" * 80)
        lines.append("")

        # Status
        status = "✅ READY" if report.ready_for_backtest else "❌ NOT READY"
        lines.append(f"Status: {status}")
        lines.append(f"Data Quality Score: {report.data_quality_score:.2f}/1.0")
        lines.append("")

        # Data availability
        lines.append("DATA AVAILABILITY")
        lines.append("-" * 80)
        lines.append(f"OHLCV Bars: {report.ohlcv_bars_available:,}")
        lines.append(f"Markets Covered: {report.markets_covered:,}")
        if report.date_range_start and report.date_range_end:
            lines.append(f"Date Range: {report.date_range_start.date()} to {report.date_range_end.date()}")
        lines.append(f"Market Resolutions: {report.resolutions_available:,}")
        lines.append(f"Whale Data: {'✅' if report.whale_data_available else '❌'}")
        lines.append(f"Orderbook Data: {'✅' if report.orderbook_data_available else '❌'}")
        lines.append("")

        # Blockers
        if report.blockers:
            lines.append("BLOCKERS")
            lines.append("-" * 80)
            for blocker in report.blockers:
                lines.append(f"❌ {blocker}")
            lines.append("")

        # Warnings
        if report.warnings:
            lines.append("WARNINGS")
            lines.append("-" * 80)
            for warning in report.warnings:
                lines.append(f"⚠️  {warning}")
            lines.append("")

        lines.append("=" * 80)

        return "\n".join(lines)


def main():
    """Main function."""
    import argparse

    parser = argparse.ArgumentParser(description="Validate backtest data for agents")
    parser.add_argument(
        "--agent-id",
        type=int,
        choices=[1, 2, 3, 4, 5, 6],
        help="Agent ID to validate (1-6)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Validate data for all agents",
    )

    args = parser.parse_args()

    validator = BacktestDataValidator()

    if args.all or not args.agent_id:
        # Validate all agents
        print("\nValidating data for all agents...\n")
        for agent_id in range(1, 7):
            report = validator.validate_for_agent(agent_id)
            print(validator.generate_report(report))
            print()
    else:
        # Validate specific agent
        report = validator.validate_for_agent(args.agent_id)
        print(validator.generate_report(report))


if __name__ == "__main__":
    main()
