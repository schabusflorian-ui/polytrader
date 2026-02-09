"""Data quality validation for backtesting.

Validates market data before running backtests to catch issues like:
- Inactive markets (zero trading volume)
- Insufficient data coverage
- Multi-outcome markets without proper tracking
- Gap-filled data without real trades
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from sqlalchemy import text

logger = get_logger(__name__)


@dataclass
class MarketDataQuality:
    """Data quality metrics for a single market."""

    market_id: str
    total_bars: int
    bars_with_volume: int
    volume_ratio: float  # bars_with_volume / total_bars
    min_price: Decimal
    max_price: Decimal
    price_range: Decimal
    has_multiple_outcomes: bool
    outcome_count: int
    first_bar: datetime
    last_bar: datetime
    data_quality: str  # "excellent", "good", "poor", "unusable"
    issues: list[str]

    @property
    def is_usable(self) -> bool:
        """Check if market data is suitable for backtesting."""
        return self.data_quality in ("excellent", "good")

    @property
    def is_active(self) -> bool:
        """Check if market has real trading activity."""
        return self.bars_with_volume >= 10 and self.volume_ratio >= 0.5


@dataclass
class DataQualityReport:
    """Aggregate data quality report for backtest universe."""

    total_markets: int
    usable_markets: int
    active_markets: int
    inactive_markets: int
    multi_outcome_markets: int
    issues_by_type: dict[str, int]
    market_quality: dict[str, MarketDataQuality]

    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            "=" * 80,
            "DATA QUALITY REPORT",
            "=" * 80,
            f"Total markets analyzed: {self.total_markets}",
            f"Usable for backtesting: {self.usable_markets} ({self.usable_markets/self.total_markets*100:.1f}%)",
            f"Active (volume > 0): {self.active_markets}",
            f"Inactive (volume = 0): {self.inactive_markets}",
            f"Multi-outcome markets: {self.multi_outcome_markets}",
            "",
            "Issues found:",
        ]
        for issue_type, count in sorted(self.issues_by_type.items(), key=lambda x: -x[1]):
            lines.append(f"  - {issue_type}: {count} markets")
        lines.append("=" * 80)
        return "\n".join(lines)


class DataValidator:
    """Validates market data quality for backtesting."""

    def __init__(self, database: Database):
        self.database = database

    def validate_market(
        self,
        market_id: str,
        start_date: datetime,
        end_date: datetime,
        timeframe: str = "1h",
    ) -> MarketDataQuality:
        """Validate data quality for a single market.

        Args:
            market_id: Market identifier.
            start_date: Start of backtest period.
            end_date: End of backtest period.
            timeframe: OHLCV timeframe.

        Returns:
            MarketDataQuality object with validation results.
        """
        with self.database.session() as session:
            # Query OHLCV bars
            query = text("""
                SELECT
                    COUNT(*) as total_bars,
                    SUM(CASE WHEN volume > 0 THEN 1 ELSE 0 END) as bars_with_volume,
                    MIN(close) as min_price,
                    MAX(close) as max_price,
                    MIN(timestamp) as first_bar,
                    MAX(timestamp) as last_bar,
                    COUNT(DISTINCT outcome_id) as outcome_count
                FROM ohlcv_bars
                WHERE market_id = :market_id
                    AND timeframe = :timeframe
                    AND timestamp >= :start_date
                    AND timestamp <= :end_date
            """)

            result = session.execute(query, {
                "market_id": market_id,
                "timeframe": timeframe,
                "start_date": start_date,
                "end_date": end_date,
            }).fetchone()

            if not result or result[0] == 0:
                return MarketDataQuality(
                    market_id=market_id,
                    total_bars=0,
                    bars_with_volume=0,
                    volume_ratio=0.0,
                    min_price=Decimal("0"),
                    max_price=Decimal("0"),
                    price_range=Decimal("0"),
                    has_multiple_outcomes=False,
                    outcome_count=0,
                    first_bar=start_date,
                    last_bar=start_date,
                    data_quality="unusable",
                    issues=["no_data"],
                )

            total_bars = result[0] or 0
            bars_with_volume = result[1] or 0
            min_price = Decimal(str(result[2])) if result[2] else Decimal("0")
            max_price = Decimal(str(result[3])) if result[3] else Decimal("0")
            first_bar = result[4] or start_date
            last_bar = result[5] or start_date
            outcome_count = result[6] or 0

            volume_ratio = bars_with_volume / total_bars if total_bars > 0 else 0.0
            price_range = max_price - min_price
            has_multiple_outcomes = outcome_count > 1

            # Identify issues
            issues = []
            if total_bars == 0:
                issues.append("no_data")
            elif total_bars < 10:
                issues.append("insufficient_bars")

            if bars_with_volume == 0:
                issues.append("zero_trading_volume")
            elif volume_ratio < 0.3:
                issues.append("mostly_gap_filled")

            if price_range < Decimal("0.01"):
                issues.append("no_price_movement")

            if has_multiple_outcomes:
                issues.append("multi_outcome_requires_careful_tracking")

            # Determine quality rating
            if bars_with_volume == 0:
                quality = "unusable"
            elif volume_ratio < 0.3 or total_bars < 10:
                quality = "poor"
            elif volume_ratio < 0.7 or price_range < Decimal("0.05"):
                quality = "good"
            else:
                quality = "excellent"

            return MarketDataQuality(
                market_id=market_id,
                total_bars=total_bars,
                bars_with_volume=bars_with_volume,
                volume_ratio=volume_ratio,
                min_price=min_price,
                max_price=max_price,
                price_range=price_range,
                has_multiple_outcomes=has_multiple_outcomes,
                outcome_count=outcome_count,
                first_bar=first_bar,
                last_bar=last_bar,
                data_quality=quality,
                issues=issues,
            )

    def validate_backtest_universe(
        self,
        market_ids: list[str],
        start_date: datetime,
        end_date: datetime,
        timeframe: str = "1h",
        min_volume_ratio: float = 0.5,
        min_bars: int = 10,
    ) -> DataQualityReport:
        """Validate entire backtest universe.

        Args:
            market_ids: List of market IDs to validate.
            start_date: Start of backtest period.
            end_date: End of backtest period.
            timeframe: OHLCV timeframe.
            min_volume_ratio: Minimum ratio of bars with volume (0-1).
            min_bars: Minimum number of OHLCV bars required.

        Returns:
            DataQualityReport with aggregate statistics.
        """
        logger.info(
            "validating_backtest_universe",
            total_markets=len(market_ids),
            start_date=start_date,
            end_date=end_date,
        )

        market_quality = {}
        issues_by_type = {}
        usable_count = 0
        active_count = 0
        inactive_count = 0
        multi_outcome_count = 0

        for market_id in market_ids:
            quality = self.validate_market(market_id, start_date, end_date, timeframe)
            market_quality[market_id] = quality

            # Count issues
            for issue in quality.issues:
                issues_by_type[issue] = issues_by_type.get(issue, 0) + 1

            # Count categories
            if quality.is_usable:
                usable_count += 1
            if quality.is_active:
                active_count += 1
            else:
                inactive_count += 1
            if quality.has_multiple_outcomes:
                multi_outcome_count += 1

        report = DataQualityReport(
            total_markets=len(market_ids),
            usable_markets=usable_count,
            active_markets=active_count,
            inactive_markets=inactive_count,
            multi_outcome_markets=multi_outcome_count,
            issues_by_type=issues_by_type,
            market_quality=market_quality,
        )

        logger.info(
            "backtest_universe_validated",
            total_markets=report.total_markets,
            usable_markets=report.usable_markets,
            active_markets=report.active_markets,
            inactive_markets=report.inactive_markets,
        )

        return report

    def filter_usable_markets(
        self,
        market_ids: list[str],
        start_date: datetime,
        end_date: datetime,
        timeframe: str = "1h",
        min_volume_ratio: float = 0.5,
        min_bars: int = 10,
    ) -> tuple[list[str], DataQualityReport]:
        """Filter market list to only usable markets.

        Args:
            market_ids: List of market IDs to filter.
            start_date: Start of backtest period.
            end_date: End of backtest period.
            timeframe: OHLCV timeframe.
            min_volume_ratio: Minimum ratio of bars with volume.
            min_bars: Minimum number of bars.

        Returns:
            Tuple of (filtered_market_ids, quality_report).
        """
        report = self.validate_backtest_universe(
            market_ids, start_date, end_date, timeframe, min_volume_ratio, min_bars
        )

        # Filter to usable markets
        usable_markets = [
            market_id for market_id, quality in report.market_quality.items()
            if quality.is_usable and quality.is_active
        ]

        logger.info(
            "markets_filtered",
            original_count=len(market_ids),
            filtered_count=len(usable_markets),
            removed_count=len(market_ids) - len(usable_markets),
        )

        return usable_markets, report
