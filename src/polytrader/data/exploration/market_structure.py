"""
Market structure analyzer.

Analyzes structural characteristics of the market ecosystem:
- Liquidity distribution
- Market type distribution
- Volume analysis
- Market lifecycle patterns
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.data.storage.models import MarketModel

logger = get_logger(__name__)


class MarketStructureAnalyzer:
    """Analyzes market structure characteristics."""

    def __init__(self, database: Database | None = None) -> None:
        """Initialize analyzer.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()

    def analyze(self) -> dict[str, Any]:
        """Run complete market structure analysis.

        Returns:
            Dictionary with analysis results.
        """
        logger.info("analyzing_market_structure")
        
        with self.database.session() as session:
            # Get all markets
            markets = session.query(MarketModel).all()
            
            if not markets:
                logger.warning("no_markets_found")
                return {
                    "total_markets": 0,
                    "liquidity_analysis": {},
                    "market_type_distribution": {},
                    "volume_analysis": {},
                    "market_lifecycle": {},
                }

            total_markets = len(markets)
            logger.info("markets_loaded", count=total_markets)

            # Run analyses
            liquidity_analysis = self._analyze_liquidity(markets)
            market_type_distribution = self._analyze_market_types(markets)
            volume_analysis = self._analyze_volume(markets)
            market_lifecycle = self._analyze_lifecycle(markets)

            return {
                "total_markets": total_markets,
                "liquidity_analysis": liquidity_analysis,
                "market_type_distribution": market_type_distribution,
                "volume_analysis": volume_analysis,
                "market_lifecycle": market_lifecycle,
            }

    def _analyze_liquidity(self, markets: list[MarketModel]) -> dict[str, Any]:
        """Analyze liquidity distribution.

        Args:
            markets: List of market models.

        Returns:
            Liquidity analysis results.
        """
        # Convert liquidity to float for analysis
        liquidities = [
            float(m.liquidity) if m.liquidity is not None else 0.0
            for m in markets
        ]

        if not liquidities:
            return {}

        # Define liquidity tiers
        high_threshold = 100_000  # $100k+
        medium_threshold = 10_000  # $10k-$100k
        # Low: < $10k

        high_count = sum(1 for liq in liquidities if liq >= high_threshold)
        medium_count = sum(
            1 for liq in liquidities if medium_threshold <= liq < high_threshold
        )
        low_count = sum(1 for liq in liquidities if liq < medium_threshold)

        illiquid_count = low_count  # < $10k is considered illiquid
        illiquid_percentage = (illiquid_count / len(liquidities)) * 100 if liquidities else 0

        # Calculate liquidity concentration (top 10% of markets)
        sorted_liquidities = sorted(liquidities, reverse=True)
        top_10_percent_count = max(1, len(sorted_liquidities) // 10)
        top_10_percent_liquidity = sum(sorted_liquidities[:top_10_percent_count])
        total_liquidity = sum(sorted_liquidities)
        liquidity_concentration = (
            (top_10_percent_liquidity / total_liquidity) * 100
            if total_liquidity > 0
            else 0
        )

        return {
            "total_markets": len(markets),
            "illiquid_markets": illiquid_count,
            "illiquid_percentage": round(illiquid_percentage, 2),
            "liquidity_distribution": {
                "high": high_count,  # > $100k
                "medium": medium_count,  # $10k-$100k
                "low": low_count,  # < $10k
            },
            "liquidity_concentration": round(liquidity_concentration, 2),
            "total_liquidity": round(total_liquidity, 2),
            "average_liquidity": round(sum(liquidities) / len(liquidities), 2) if liquidities else 0,
            "median_liquidity": round(
                sorted_liquidities[len(sorted_liquidities) // 2], 2
            ) if sorted_liquidities else 0,
        }

    def _analyze_market_types(self, markets: list[MarketModel]) -> dict[str, Any]:
        """Analyze market type distribution.

        Args:
            markets: List of market models.

        Returns:
            Market type distribution results.
        """
        type_counter = Counter(m.market_type for m in markets if m.market_type)
        status_counter = Counter(m.status for m in markets if m.status)
        category_counter = Counter(m.category for m in markets if m.category)

        return {
            "market_types": dict(type_counter),
            "status_distribution": dict(status_counter),
            "category_distribution": dict(category_counter),
            "total_categories": len(category_counter),
        }

    def _analyze_volume(self, markets: list[MarketModel]) -> dict[str, Any]:
        """Analyze trading volume patterns.

        Args:
            markets: List of market models.

        Returns:
            Volume analysis results.
        """
        volumes_24h = [
            float(m.volume_24h) if m.volume_24h is not None else 0.0
            for m in markets
        ]
        volumes_total = [
            float(m.volume_total) if m.volume_total is not None else 0.0
            for m in markets
        ]

        if not volumes_24h:
            return {}

        # Volume concentration (top 10%)
        sorted_volumes = sorted(volumes_24h, reverse=True)
        top_10_percent_count = max(1, len(sorted_volumes) // 10)
        top_10_percent_volume = sum(sorted_volumes[:top_10_percent_count])
        total_volume = sum(sorted_volumes)
        volume_concentration = (
            (top_10_percent_volume / total_volume) * 100
            if total_volume > 0
            else 0
        )

        # Calculate skewness and kurtosis (simplified)
        mean_vol = sum(volumes_24h) / len(volumes_24h) if volumes_24h else 0
        variance = (
            sum((v - mean_vol) ** 2 for v in volumes_24h) / len(volumes_24h)
            if volumes_24h
            else 0
        )
        std_dev = variance ** 0.5 if variance > 0 else 0

        # Simplified skewness
        skewness = (
            sum(((v - mean_vol) / std_dev) ** 3 for v in volumes_24h) / len(volumes_24h)
            if std_dev > 0 and volumes_24h
            else 0
        )

        return {
            "volume_24h": {
                "total": round(total_volume, 2),
                "average": round(mean_vol, 2),
                "median": round(
                    sorted_volumes[len(sorted_volumes) // 2], 2
                ) if sorted_volumes else 0,
                "std_dev": round(std_dev, 2),
                "skewness": round(skewness, 2),
            },
            "volume_total": {
                "total": round(sum(volumes_total), 2),
                "average": round(
                    sum(volumes_total) / len(volumes_total), 2
                ) if volumes_total else 0,
            },
            "volume_concentration": round(volume_concentration, 2),
        }

    def _analyze_lifecycle(self, markets: list[MarketModel]) -> dict[str, Any]:
        """Analyze market lifecycle patterns.

        Args:
            markets: List of market models.

        Returns:
            Lifecycle analysis results.
        """
        now = datetime.now(timezone.utc)
        
        # Markets with end dates
        markets_with_end = [m for m in markets if m.end_date is not None]
        markets_with_start = [m for m in markets if m.start_date is not None]
        resolved_markets = [m for m in markets if m.status == "resolved" and m.resolution_date is not None]

        # Calculate durations
        durations = []
        for m in resolved_markets:
            if m.start_date and m.resolution_date:
                duration = (m.resolution_date - m.start_date).total_seconds() / 86400  # days
                durations.append(duration)

        # Markets approaching resolution (within 7 days)
        approaching_resolution = []
        for m in markets:
            if m.end_date and m.status == "open":
                days_until = (m.end_date - now).total_seconds() / 86400
                if 0 <= days_until <= 7:
                    approaching_resolution.append(m.id)

        return {
            "markets_with_end_date": len(markets_with_end),
            "markets_with_start_date": len(markets_with_start),
            "resolved_markets": len(resolved_markets),
            "average_duration_days": round(
                sum(durations) / len(durations), 2
            ) if durations else None,
            "median_duration_days": round(
                sorted(durations)[len(durations) // 2], 2
            ) if durations else None,
            "markets_approaching_resolution_7d": len(approaching_resolution),
            "markets_approaching_resolution_ids": approaching_resolution[:10],  # Limit to 10
        }
