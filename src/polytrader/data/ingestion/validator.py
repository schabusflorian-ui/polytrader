"""
Data quality validator for ingested market data.

Validates data integrity, structure, and quality for markets, outcomes, and price data.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
    get_database,
)

logger = get_logger(__name__)


class DataValidator:
    """Service for validating data quality."""

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize data validator.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def validate_market(self, market_id: str) -> dict[str, Any]:
        """Validate a single market and its outcomes.

        Args:
            market_id: Market ID to validate.

        Returns:
            Validation result dictionary with issues and status.
        """
        issues: list[str] = []

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Check market exists
            market = market_repo.get(market_id)
            if not market:
                issues.append(f"Market {market_id} not found")
                return {"valid": False, "issues": issues, "market_id": market_id}

            # Validate market structure
            if not market.question:
                issues.append("Market missing question/title")
            if not market.status:
                issues.append("Market missing status")

            # Check outcomes
            outcomes = outcome_repo.get_by_market(market_id)
            if not outcomes:
                issues.append("Market has no outcomes")
            else:
                # Validate each outcome
                for outcome in outcomes:
                    if not outcome.name:
                        issues.append(f"Outcome {outcome.id} missing name")
                    if outcome.price < Decimal("0") or outcome.price > Decimal("1"):
                        issues.append(
                            f"Outcome {outcome.id} has invalid price: {outcome.price} (must be 0-1)"
                        )

                # Check for duplicate outcome names
                outcome_names = [o.name for o in outcomes]
                if len(outcome_names) != len(set(outcome_names)):
                    issues.append("Market has duplicate outcome names")

            return {
                "valid": len(issues) == 0,
                "issues": issues,
                "market_id": market_id,
                "outcome_count": len(outcomes) if outcomes else 0,
            }

    def validate_price_data(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
        timeframe: Optional[Timeframe] = None,
        min_bars: int = 1,
    ) -> dict[str, Any]:
        """Validate price data for a market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (optional, validates all outcomes if None).
            timeframe: Timeframe filter (optional).
            min_bars: Minimum number of bars expected.

        Returns:
            Validation result dictionary.
        """
        issues: list[str] = []
        stats: dict[str, any] = {}

        with self.database.session() as session:
            bar_repo = OHLCVBarRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Determine outcomes to validate
            if outcome_id:
                outcomes = [outcome_repo.get(outcome_id)] if outcome_repo.get(outcome_id) else []
            else:
                outcomes = outcome_repo.get_by_market(market_id)

            if not outcomes:
                issues.append(f"No outcomes found for market {market_id}")
                return {"valid": False, "issues": issues, "market_id": market_id}

            # Validate each outcome
            for outcome in outcomes:
                if not outcome:
                    continue

                clob_token_id = outcome.clob_token_id
                if not clob_token_id:
                    issues.append(f"Outcome {outcome.id} missing CLOB token ID")
                    continue

                # Get bars
                bars = bar_repo.get_recent(
                    market_id=market_id,
                    outcome_id=clob_token_id,
                    timeframe=timeframe or Timeframe.HOUR_1,
                    limit=10000,
                )

                stats[outcome.id] = {
                    "bar_count": len(bars),
                    "outcome_name": outcome.name,
                }

                # Check minimum bars
                if len(bars) < min_bars:
                    issues.append(
                        f"Outcome {outcome.id} ({outcome.name}) has only {len(bars)} bars, expected at least {min_bars}"
                    )

                # Validate bar structure and values
                for bar in bars:
                    # Check price range (0-1 for Polymarket)
                    if bar.open < Decimal("0") or bar.open > Decimal("1"):
                        issues.append(
                            f"Bar {bar.timestamp} has invalid open price: {bar.open} (must be 0-1)"
                        )
                    if bar.close < Decimal("0") or bar.close > Decimal("1"):
                        issues.append(
                            f"Bar {bar.timestamp} has invalid close price: {bar.close} (must be 0-1)"
                    )
                    if bar.high < Decimal("0") or bar.high > Decimal("1"):
                        issues.append(
                            f"Bar {bar.timestamp} has invalid high price: {bar.high} (must be 0-1)"
                    )
                    if bar.low < Decimal("0") or bar.low > Decimal("1"):
                        issues.append(
                            f"Bar {bar.timestamp} has invalid low price: {bar.low} (must be 0-1)"
                    )

                    # Check OHLC consistency
                    if bar.high < bar.low:
                        issues.append(
                            f"Bar {bar.timestamp} has high < low: {bar.high} < {bar.low}"
                        )
                    if bar.open > bar.high or bar.open < bar.low:
                        issues.append(
                            f"Bar {bar.timestamp} has open outside [low, high] range"
                        )
                    if bar.close > bar.high or bar.close < bar.low:
                        issues.append(
                            f"Bar {bar.timestamp} has close outside [low, high] range"
                        )

                # Check for gaps (simplified - just check if bars are reasonably spaced)
                if len(bars) > 1:
                    sorted_bars = sorted(bars, key=lambda b: b.timestamp)
                    expected_interval = self._get_expected_interval(timeframe or Timeframe.HOUR_1)
                    for i in range(1, len(sorted_bars)):
                        gap = sorted_bars[i].timestamp - sorted_bars[i - 1].timestamp
                        if gap > expected_interval * 10:  # Allow 10x gap as reasonable
                            issues.append(
                                f"Large gap detected between bars: {gap} (expected ~{expected_interval})"
                            )

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "market_id": market_id,
            "stats": stats,
        }

    def validate_all_markets(self) -> dict[str, Any]:
        """Validate all markets in database.

        Returns:
            Validation summary with counts and issues.
        """
        logger.info("validating_all_markets")

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=10000)

        total_markets = len(markets)
        valid_markets = 0
        invalid_markets = 0
        all_issues: list[dict[str, any]] = []

        for market in markets:
            result = self.validate_market(market.id)
            if result["valid"]:
                valid_markets += 1
            else:
                invalid_markets += 1
                all_issues.append(result)

        return {
            "total_markets": total_markets,
            "valid_markets": valid_markets,
            "invalid_markets": invalid_markets,
            "validation_rate": valid_markets / total_markets if total_markets > 0 else 0,
            "issues": all_issues,
        }

    def validate_data_freshness(self, max_age_hours: int = 24) -> dict[str, Any]:
        """Validate that data is fresh (recently updated).

        Args:
            max_age_hours: Maximum age in hours for data to be considered fresh.

        Returns:
            Freshness validation results.
        """
        logger.info("validating_data_freshness", max_age_hours=max_age_hours)

        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            bar_repo = OHLCVBarRepository(session)

            markets = market_repo.list_open(limit=10000)

        stale_markets: list[str] = []
        fresh_markets: list[str] = []

        for market in markets:
            # Check most recent bar
            outcomes = []
            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                outcomes = outcome_repo.get_by_market(market.id)

            has_recent_data = False
            for outcome in outcomes:
                if outcome.clob_token_id:
                    bars = bar_repo.get_recent(
                        market_id=market.id,
                        outcome_id=outcome.clob_token_id,
                        timeframe=Timeframe.HOUR_1,
                        limit=1,
                    )
                    if bars and bars[0].timestamp >= cutoff_time:
                        has_recent_data = True
                        break

            if has_recent_data:
                fresh_markets.append(market.id)
            else:
                stale_markets.append(market.id)

        return {
            "fresh_markets": len(fresh_markets),
            "stale_markets": len(stale_markets),
            "stale_market_ids": stale_markets,
        }

    def validate_cross_sectional_diversity(self) -> dict[str, Any]:
        """Validate cross-sectional diversity of markets.

        Checks distribution of:
        - Market types (binary, multi, scalar)
        - Categories
        - Statuses (open, closed, resolved)
        - Outcome counts

        Returns:
            Cross-sectional validation results.
        """
        logger.info("validating_cross_sectional_diversity")

        issues: list[str] = []
        stats: dict[str, Any] = {
            "by_type": defaultdict(int),
            "by_category": defaultdict(int),
            "by_status": defaultdict(int),
            "outcome_counts": defaultdict(int),
            "total_markets": 0,
            "total_outcomes": 0,
        }

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            markets = market_repo.list_open(limit=10000)
            stats["total_markets"] = len(markets)

            for market in markets:
                # Type distribution
                market_type = market.market_type or "unknown"
                stats["by_type"][market_type] += 1

                # Category distribution
                category = market.category or "uncategorized"
                stats["by_category"][category] += 1

                # Status distribution
                status = market.status or "unknown"
                stats["by_status"][status] += 1

                # Outcome counts
                outcomes = outcome_repo.get_by_market(market.id)
                outcome_count = len(outcomes)
                stats["outcome_counts"][outcome_count] += 1
                stats["total_outcomes"] += outcome_count

        # Validation checks
        if stats["total_markets"] < 50:
            issues.append(f"Too few markets: {stats['total_markets']} (target: 50+)")

        if stats["total_outcomes"] < 100:
            issues.append(f"Too few outcomes: {stats['total_outcomes']} (target: 100+)")

        # Check for diversity in types
        type_counts = dict(stats["by_type"])
        if len(type_counts) < 2:
            issues.append(f"Insufficient market type diversity: only {len(type_counts)} types")

        # Check for diversity in categories
        category_counts = dict(stats["by_category"])
        if len(category_counts) < 5:
            issues.append(f"Insufficient category diversity: only {len(category_counts)} categories")

        # Check for diversity in statuses
        status_counts = dict(stats["by_status"])
        if len(status_counts) < 2:
            issues.append(f"Insufficient status diversity: only {len(status_counts)} statuses")

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "stats": stats,
        }

    def validate_temporal_coverage(
        self,
        timeframe: Timeframe,
        min_markets_with_data: int = 10,
        max_gap_hours: int = 24,
    ) -> dict[str, Any]:
        """Validate temporal coverage of price data.

        Checks:
        - Number of markets with price data for the timeframe
        - Gaps in price data (markets should have data during active periods)
        - Coverage during market active periods

        Args:
            timeframe: Timeframe to validate.
            min_markets_with_data: Minimum number of markets expected to have data.
            max_gap_hours: Maximum acceptable gap in hours.

        Returns:
            Temporal coverage validation results.
        """
        logger.info("validating_temporal_coverage", timeframe=timeframe.value)

        issues: list[str] = []
        stats: dict[str, Any] = {
            "markets_with_data": 0,
            "markets_without_data": 0,
            "total_bars": 0,
            "markets_with_gaps": 0,
            "gaps": [],
        }

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            bar_repo = OHLCVBarRepository(session)

            markets = market_repo.list_open(limit=10000)

            for market in markets:
                outcomes = outcome_repo.get_by_market(market.id)
                has_data = False
                market_bars = 0

                for outcome in outcomes:
                    if outcome.clob_token_id:
                        bars = bar_repo.get_recent(
                            market_id=market.id,
                            outcome_id=outcome.clob_token_id,
                            timeframe=timeframe,
                            limit=10000,
                        )

                        if bars:
                            has_data = True
                            market_bars += len(bars)
                            stats["total_bars"] += len(bars)

                            # Check for gaps
                            if len(bars) > 1:
                                sorted_bars = sorted(bars, key=lambda b: b.timestamp)
                                expected_interval = self._get_expected_interval(timeframe)
                                max_gap = timedelta(hours=max_gap_hours)

                                for i in range(1, len(sorted_bars)):
                                    gap = sorted_bars[i].timestamp - sorted_bars[i - 1].timestamp
                                    if gap > max_gap:
                                        stats["markets_with_gaps"] += 1
                                        stats["gaps"].append({
                                            "market_id": market.id,
                                            "outcome_id": outcome.id,
                                            "gap": str(gap),
                                            "timestamp": sorted_bars[i - 1].timestamp.isoformat(),
                                        })
                                        issues.append(
                                            f"Large gap in {market.id}/{outcome.id}: {gap} (max: {max_gap})"
                                        )
                                        break  # Only report first gap per outcome

                if has_data:
                    stats["markets_with_data"] += 1
                else:
                    stats["markets_without_data"] += 1
                    # Only issue warning if market is open and should have recent data
                    if market.status == "open":
                        issues.append(
                            f"Open market {market.id} has no {timeframe.value} data (expected recent data)"
                        )

        # Validation checks
        if stats["markets_with_data"] < min_markets_with_data:
            issues.append(
                f"Too few markets with {timeframe.value} data: {stats['markets_with_data']} (target: {min_markets_with_data}+)"
            )

        if stats["total_bars"] < 1000:
            issues.append(f"Too few {timeframe.value} bars: {stats['total_bars']} (target: 1000+)")

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "stats": stats,
            "timeframe": timeframe.value,
        }

    def validate_all_timeframes(self) -> dict[str, Any]:
        """Validate temporal coverage across all timeframes.

        Returns:
            Validation results for all timeframes.
        """
        logger.info("validating_all_timeframes")

        timeframes = [Timeframe.DAY_1, Timeframe.HOUR_1, Timeframe.MINUTE_5, Timeframe.MINUTE_1]
        results: dict[str, Any] = {}

        for timeframe in timeframes:
            result = self.validate_temporal_coverage(
                timeframe=timeframe,
                min_markets_with_data=5,  # Lower threshold for fine timeframes
            )
            results[timeframe.value] = result

        # Overall validation
        all_valid = all(r["valid"] for r in results.values())
        all_issues = [issue for r in results.values() for issue in r["issues"]]

        return {
            "valid": all_valid,
            "issues": all_issues,
            "by_timeframe": results,
        }

    @staticmethod
    def _get_expected_interval(timeframe: Timeframe) -> timedelta:
        """Get expected time interval for a timeframe.

        Args:
            timeframe: Timeframe enum.

        Returns:
            Expected timedelta between bars.
        """
        interval_map = {
            Timeframe.MINUTE_1: timedelta(minutes=1),
            Timeframe.MINUTE_5: timedelta(minutes=5),
            Timeframe.MINUTE_15: timedelta(minutes=15),
            Timeframe.MINUTE_30: timedelta(minutes=30),
            Timeframe.HOUR_1: timedelta(hours=1),
            Timeframe.HOUR_4: timedelta(hours=4),
            Timeframe.DAY_1: timedelta(days=1),
        }
        return interval_map.get(timeframe, timedelta(hours=1))
