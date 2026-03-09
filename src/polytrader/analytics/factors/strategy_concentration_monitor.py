"""
Strategy Concentration Monitor — Track strategy distribution and detect crowding.

Monitors per-market strategy distribution over time and generates alerts when:
1. CROWDING_HIGH: Any single archetype > 60% of market volume
2. NEW_STRATEGY_ENTERING: An archetype not present 24h ago now > 10% of volume
3. STRATEGY_EXODUS: An archetype that was > 20% of volume now < 5%

Integration points:
- Feed crowding alerts into StrategySelector as market-level filter
- Feed HHI into ExploitabilityScorer.crowding_risk
- Store concentration snapshots for trend analysis

Uses StrategyFingerprinter for per-wallet classification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.strategy_fingerprinter import (
    StrategyArchetype,
    StrategyFingerprinter,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StrategyConcentration:
    """Strategy distribution for a market at a point in time."""

    market_id: str
    timestamp: datetime

    # Distribution (sums to ~1.0)
    distribution: dict[StrategyArchetype, float]

    # Derived metrics
    dominant_archetype: StrategyArchetype
    dominant_share: float  # % of volume from dominant
    hhi: float  # Herfindahl-Hirschman concentration index (0-1)
    is_crowded: bool  # dominant_share > CROWDING_THRESHOLD

    # Changes vs 24h ago
    new_archetypes: list[StrategyArchetype] = field(default_factory=list)
    exiting_archetypes: list[StrategyArchetype] = field(default_factory=list)
    concentration_change_24h: float = 0.0  # HHI delta


@dataclass
class CrowdingAlert:
    """Alert when strategy concentration exceeds thresholds."""

    market_id: str
    alert_type: str  # "crowding_high", "new_strategy_entering", "strategy_exodus"
    dominant_archetype: StrategyArchetype
    dominant_share: float
    recommendation: str  # "avoid", "fade_dominant", "monitor", "investigate"
    confidence: float
    timestamp: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


class StrategyConcentrationMonitor:
    """
    Monitors per-market strategy distribution and generates alerts.

    Alert conditions:
    1. CROWDING_HIGH: Any single archetype > 60% of market volume
       - Recommendation: "avoid" (default)
       - Recommendation: "fade_dominant" (if regime contradicts the strategy)

    2. NEW_STRATEGY_ENTERING: An archetype not present 24h ago now > 10%
       - Recommendation: "monitor"

    3. STRATEGY_EXODUS: An archetype that was > 20% of volume now < 5%
       - Recommendation: "investigate"
    """

    CROWDING_THRESHOLD = 0.60
    NEW_ENTRY_THRESHOLD = 0.10
    EXIT_THRESHOLD = 0.05
    EXIT_PREVIOUS_THRESHOLD = 0.20

    # Cache for historical snapshots (market_id -> list of snapshots)
    SNAPSHOT_HISTORY_HOURS = 48

    def __init__(
        self,
        session: AsyncSession,
        fingerprinter: Optional[StrategyFingerprinter] = None,
    ):
        """Initialize the StrategyConcentrationMonitor.

        Args:
            session: Async database session.
            fingerprinter: Optional pre-configured fingerprinter.
                Created automatically if not provided.
        """
        self.session = session
        self.fingerprinter = fingerprinter or StrategyFingerprinter(session)

        # In-memory history for change detection
        # market_id -> list of (timestamp, distribution)
        self._history: dict[
            str, list[tuple[datetime, dict[StrategyArchetype, float]]]
        ] = {}

    async def calculate_concentration(
        self, market_id: str
    ) -> StrategyConcentration:
        """Calculate current strategy distribution for a market.

        Args:
            market_id: Market to analyze.

        Returns:
            StrategyConcentration with distribution and derived metrics.
        """
        # Get current distribution from fingerprinter
        distribution = (
            await self.fingerprinter.get_market_strategy_distribution(
                market_id
            )
        )

        # Calculate HHI (sum of squared market shares)
        hhi = sum(share**2 for share in distribution.values())

        # Find dominant archetype
        dominant_archetype = max(distribution, key=distribution.get)  # type: ignore[arg-type]
        dominant_share = distribution[dominant_archetype]

        # Check crowding
        is_crowded = dominant_share > self.CROWDING_THRESHOLD

        # Get historical distribution for change detection
        previous_dist = self._get_previous_distribution(market_id, hours=24)
        new_archetypes, exiting_archetypes, hhi_change = (
            self._detect_changes(distribution, previous_dist)
        )

        # Store current snapshot in history
        self._store_snapshot(market_id, distribution)

        concentration = StrategyConcentration(
            market_id=market_id,
            timestamp=datetime.now(timezone.utc),
            distribution=distribution,
            dominant_archetype=dominant_archetype,
            dominant_share=dominant_share,
            hhi=round(hhi, 4),
            is_crowded=is_crowded,
            new_archetypes=new_archetypes,
            exiting_archetypes=exiting_archetypes,
            concentration_change_24h=round(hhi_change, 4),
        )

        logger.debug(
            "concentration_calculated",
            market_id=market_id[:10],
            dominant=dominant_archetype.value,
            dominant_share=f"{dominant_share:.2f}",
            hhi=f"{hhi:.3f}",
            is_crowded=is_crowded,
        )

        return concentration

    async def check_for_alerts(
        self, market_id: str
    ) -> list[CrowdingAlert]:
        """Check if concentration exceeds alert thresholds.

        Args:
            market_id: Market to check.

        Returns:
            List of CrowdingAlert for any triggered conditions.
        """
        concentration = await self.calculate_concentration(market_id)
        alerts: list[CrowdingAlert] = []

        # Alert 1: CROWDING_HIGH
        if concentration.is_crowded:
            alerts.append(
                CrowdingAlert(
                    market_id=market_id,
                    alert_type="crowding_high",
                    dominant_archetype=concentration.dominant_archetype,
                    dominant_share=concentration.dominant_share,
                    recommendation="avoid",
                    confidence=min(
                        concentration.dominant_share / self.CROWDING_THRESHOLD,
                        1.0,
                    ),
                )
            )

            logger.info(
                "crowding_alert_high",
                market_id=market_id[:10],
                dominant=concentration.dominant_archetype.value,
                share=f"{concentration.dominant_share:.2f}",
            )

        # Alert 2: NEW_STRATEGY_ENTERING
        for archetype in concentration.new_archetypes:
            share = concentration.distribution.get(archetype, 0.0)
            if share >= self.NEW_ENTRY_THRESHOLD:
                alerts.append(
                    CrowdingAlert(
                        market_id=market_id,
                        alert_type="new_strategy_entering",
                        dominant_archetype=archetype,
                        dominant_share=share,
                        recommendation="monitor",
                        confidence=min(share / self.NEW_ENTRY_THRESHOLD, 1.0),
                    )
                )

                logger.info(
                    "crowding_alert_new_entry",
                    market_id=market_id[:10],
                    archetype=archetype.value,
                    share=f"{share:.2f}",
                )

        # Alert 3: STRATEGY_EXODUS
        for archetype in concentration.exiting_archetypes:
            current_share = concentration.distribution.get(archetype, 0.0)
            alerts.append(
                CrowdingAlert(
                    market_id=market_id,
                    alert_type="strategy_exodus",
                    dominant_archetype=archetype,
                    dominant_share=current_share,
                    recommendation="investigate",
                    confidence=0.6,
                )
            )

            logger.info(
                "crowding_alert_exodus",
                market_id=market_id[:10],
                archetype=archetype.value,
                current_share=f"{current_share:.2f}",
            )

        return alerts

    async def scan_all_active_markets(
        self, min_trades_per_week: int = 20, limit: int = 50
    ) -> list[CrowdingAlert]:
        """Run concentration check across all active markets with recent trades.

        Args:
            min_trades_per_week: Minimum trades in last 7 days for a market
                to be considered active enough for analysis.
            limit: Maximum number of markets to scan.

        Returns:
            List of all CrowdingAlerts across scanned markets.
        """
        # Get active markets with sufficient trade volume
        query = text("""
            SELECT market_id, COUNT(*) as trade_count
            FROM wallet_trades
            WHERE timestamp > NOW() - INTERVAL '7 days'
            GROUP BY market_id
            HAVING COUNT(*) >= :min_trades
            ORDER BY COUNT(*) DESC
            LIMIT :limit
        """)

        try:
            result = await self.session.execute(
                query,
                {"min_trades": min_trades_per_week, "limit": limit},
            )
            markets = [row.market_id for row in result.fetchall()]
        except Exception as e:
            logger.error(
                "active_markets_scan_failed",
                error=str(e),
            )
            return []

        all_alerts: list[CrowdingAlert] = []

        for market_id in markets:
            try:
                alerts = await self.check_for_alerts(market_id)
                all_alerts.extend(alerts)
            except Exception as e:
                logger.warning(
                    "market_concentration_check_failed",
                    market_id=market_id[:10],
                    error=str(e),
                )

        logger.info(
            "market_scan_complete",
            markets_scanned=len(markets),
            total_alerts=len(all_alerts),
            crowding_alerts=sum(
                1 for a in all_alerts if a.alert_type == "crowding_high"
            ),
        )

        return all_alerts

    def get_hhi(self, market_id: str) -> Optional[float]:
        """Get the most recent HHI for a market from cache.

        Args:
            market_id: Market to look up.

        Returns:
            HHI value (0-1) or None if no data available.
        """
        if market_id not in self._history or not self._history[market_id]:
            return None

        _, distribution = self._history[market_id][-1]
        return sum(share**2 for share in distribution.values())

    def _get_previous_distribution(
        self, market_id: str, hours: int = 24
    ) -> Optional[dict[StrategyArchetype, float]]:
        """Get historical distribution from N hours ago.

        Args:
            market_id: Market to look up.
            hours: How far back to look.

        Returns:
            Distribution dict or None if no historical data.
        """
        if market_id not in self._history:
            return None

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        history = self._history[market_id]

        # Find closest snapshot at or before the cutoff
        closest: Optional[dict[StrategyArchetype, float]] = None
        for ts, dist in history:
            if ts <= cutoff:
                closest = dist

        return closest

    def _store_snapshot(
        self,
        market_id: str,
        distribution: dict[StrategyArchetype, float],
    ) -> None:
        """Store a distribution snapshot for change detection.

        Args:
            market_id: Market ID.
            distribution: Current distribution.
        """
        now = datetime.now(timezone.utc)

        if market_id not in self._history:
            self._history[market_id] = []

        self._history[market_id].append((now, distribution))

        # Prune old snapshots (keep last SNAPSHOT_HISTORY_HOURS)
        cutoff = now - timedelta(hours=self.SNAPSHOT_HISTORY_HOURS)
        self._history[market_id] = [
            (ts, dist)
            for ts, dist in self._history[market_id]
            if ts > cutoff
        ]

    def _detect_changes(
        self,
        current: dict[StrategyArchetype, float],
        previous: Optional[dict[StrategyArchetype, float]],
    ) -> tuple[
        list[StrategyArchetype], list[StrategyArchetype], float
    ]:
        """Detect new/exiting archetypes and HHI change.

        Args:
            current: Current distribution.
            previous: Previous distribution (24h ago), or None.

        Returns:
            Tuple of (new_archetypes, exiting_archetypes, hhi_change).
        """
        if previous is None:
            return [], [], 0.0

        current_hhi = sum(s**2 for s in current.values())
        previous_hhi = sum(s**2 for s in previous.values())
        hhi_change = current_hhi - previous_hhi

        # New archetypes: not in previous (or < 1%), now >= NEW_ENTRY_THRESHOLD
        new_archetypes = []
        for archetype, share in current.items():
            prev_share = previous.get(archetype, 0.0)
            if prev_share < 0.01 and share >= self.NEW_ENTRY_THRESHOLD:
                new_archetypes.append(archetype)

        # Exiting archetypes: was >= EXIT_PREVIOUS_THRESHOLD, now < EXIT_THRESHOLD
        exiting_archetypes = []
        for archetype, prev_share in previous.items():
            current_share = current.get(archetype, 0.0)
            if (
                prev_share >= self.EXIT_PREVIOUS_THRESHOLD
                and current_share < self.EXIT_THRESHOLD
            ):
                exiting_archetypes.append(archetype)

        return new_archetypes, exiting_archetypes, hhi_change

    def clear_history(self) -> None:
        """Clear all historical snapshots (useful for testing)."""
        self._history.clear()
        logger.debug("concentration_history_cleared")
