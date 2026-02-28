"""
Agent Market Selector with Dynamic Learning.

Filters markets based on agent specialization with learned, adaptive criteria.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.storage.database import get_engine
from polytrader.execution.trade_lifecycle import TradeOutcome

logger = get_logger(__name__)


@dataclass
class MarketCriteria:
    """Market selection criteria for an agent."""

    # Liquidity criteria
    min_liquidity: Optional[Decimal] = None
    max_liquidity: Optional[Decimal] = None

    # Spread criteria
    max_spread_bps: Optional[float] = None
    min_spread_bps: Optional[float] = None

    # Volume criteria
    min_volume_24h: Optional[Decimal] = None

    # Mispricing criteria
    min_mispricing_score: Optional[float] = None

    # Orderbook depth
    min_orderbook_depth: Optional[int] = None

    # Market characteristics
    categories: Optional[list[str]] = None
    min_time_to_resolution_hours: Optional[float] = None
    max_time_to_resolution_hours: Optional[float] = None

    # Confidence in criteria (0-1)
    confidence: float = 0.5

    # Learning metadata
    sample_size: int = 0  # Number of trades used to learn this
    last_updated: Optional[datetime] = None


@dataclass
class MarketFeatures:
    """Extracted features from a market for selection."""

    market_id: str
    liquidity: Decimal
    spread_bps: float
    volume_24h: Decimal
    mispricing_score: Optional[float] = None
    orderbook_depth: Optional[int] = None
    category: Optional[str] = None
    time_to_resolution_hours: Optional[float] = None


class AgentMarketSelector:
    """Dynamic market selector with learned criteria.

    Starts with preset baseline criteria and adapts based on performance.

    Example:
        ```python
        selector = AgentMarketSelector()

        # Filter markets for agent_01
        suitable_markets = selector.filter_markets(
            agent_name="agent_01",
            markets=all_markets,
            market_data=market_data_dict,
        )

        # After trades close, learn from outcomes
        for outcome in trade_outcomes:
            selector.learn_from_outcome(outcome, market_features)
        ```
    """

    # Preset baseline criteria (starting point before learning)
    BASELINE_CRITERIA = {
        "agent_01": MarketCriteria(  # Value Hunter
            min_mispricing_score=0.15,
            max_liquidity=Decimal("50000"),
            categories=["politics", "crypto", "sports"],
            min_time_to_resolution_hours=24.0,
            confidence=0.3,  # Low confidence initially
        ),
        "agent_02": MarketCriteria(  # Sentiment Trader
            min_volume_24h=Decimal("5000"),
            categories=["politics", "crypto"],
            min_time_to_resolution_hours=12.0,
            confidence=0.3,
        ),
        "agent_06": MarketCriteria(  # Market Maker
            min_liquidity=Decimal("100000"),
            max_spread_bps=50.0,
            min_volume_24h=Decimal("10000"),
            confidence=0.3,
        ),
        "agent_08": MarketCriteria(  # Tail Risk
            max_liquidity=Decimal("20000"),  # Low liquidity for tail events
            min_time_to_resolution_hours=168.0,  # Long-dated events
            confidence=0.3,
        ),
        "agent_15": MarketCriteria(  # Microstructure
            min_orderbook_depth=5,
            min_liquidity=Decimal("50000"),
            max_spread_bps=100.0,
            confidence=0.3,
        ),
    }

    def __init__(self):
        """Initialize market selector."""
        self.engine = get_engine()
        self._criteria_cache: dict[str, MarketCriteria] = {}
        self._load_learned_criteria()

    def _load_learned_criteria(self) -> None:
        """Load learned criteria from database for all agents."""
        try:
            with self.engine.connect() as conn:
                result = conn.execute(
                    text("""
                        SELECT agent_name, criteria, sample_size, last_updated
                        FROM agent_market_preferences
                        ORDER BY last_updated DESC
                    """)
                )

                for row in result.fetchall():
                    agent_name = row[0]
                    criteria_dict = row[1] if isinstance(row[1], dict) else json.loads(row[1])
                    sample_size = row[2]
                    last_updated = row[3]

                    # Reconstruct MarketCriteria
                    criteria = MarketCriteria(**criteria_dict)
                    criteria.sample_size = sample_size
                    criteria.last_updated = last_updated

                    self._criteria_cache[agent_name] = criteria

                logger.info(
                    "learned_criteria_loaded",
                    agents=len(self._criteria_cache),
                )

        except Exception as e:
            logger.warning(
                "failed_to_load_learned_criteria",
                error=str(e),
                fallback_to_baselines=True,
            )

    def get_criteria(self, agent_name: str) -> MarketCriteria:
        """Get current criteria for an agent.

        Returns learned criteria if available, otherwise baseline.

        Args:
            agent_name: Agent name.

        Returns:
            MarketCriteria for this agent.
        """
        # Check cache first
        if agent_name in self._criteria_cache:
            return self._criteria_cache[agent_name]

        # Fall back to baseline
        if agent_name in self.BASELINE_CRITERIA:
            return self.BASELINE_CRITERIA[agent_name]

        # Default criteria (accept all markets)
        return MarketCriteria(confidence=0.0)

    def filter_markets(
        self,
        agent_name: str,
        markets: list[Market],
        market_data: dict[str, Any],
    ) -> list[Market]:
        """Filter markets based on agent criteria.

        Args:
            agent_name: Agent name.
            markets: List of all available markets.
            market_data: Dict mapping market_id -> market data with:
                - liquidity, spread, volume, etc.

        Returns:
            List of markets that match criteria.
        """
        criteria = self.get_criteria(agent_name)

        filtered = []
        for market in markets:
            if self._meets_criteria(market, market_data.get(market.id, {}), criteria):
                filtered.append(market)

        # Safety: If filtering is too restrictive, relax criteria
        if len(filtered) < 10 and len(markets) > 10:
            logger.warning(
                "market_filter_too_restrictive",
                agent=agent_name,
                matched=len(filtered),
                total=len(markets),
                relaxing_criteria=True,
            )
            # Return top markets by volume instead
            sorted_markets = sorted(
                markets,
                key=lambda m: market_data.get(m.id, {}).get("volume_24h", Decimal("0")),
                reverse=True,
            )
            filtered = sorted_markets[:20]

        logger.info(
            "markets_filtered_for_agent",
            agent=agent_name,
            matched=len(filtered),
            total=len(markets),
            criteria_confidence=criteria.confidence,
        )

        return filtered

    def _meets_criteria(
        self,
        market: Market,
        data: dict[str, Any],
        criteria: MarketCriteria,
    ) -> bool:
        """Check if a market meets criteria.

        Args:
            market: Market object.
            data: Market data dict.
            criteria: Selection criteria.

        Returns:
            True if market matches criteria.
        """
        # Liquidity checks
        liquidity = data.get("liquidity", Decimal("0"))
        if criteria.min_liquidity and liquidity < criteria.min_liquidity:
            return False
        if criteria.max_liquidity and liquidity > criteria.max_liquidity:
            return False

        # Spread checks
        spread_bps = data.get("spread_bps", 0.0)
        if criteria.max_spread_bps and spread_bps > criteria.max_spread_bps:
            return False
        if criteria.min_spread_bps and spread_bps < criteria.min_spread_bps:
            return False

        # Volume checks
        volume_24h = data.get("volume_24h", Decimal("0"))
        if criteria.min_volume_24h and volume_24h < criteria.min_volume_24h:
            return False

        # Mispricing checks
        if criteria.min_mispricing_score:
            mispricing = data.get("mispricing_score", 0.0)
            if mispricing < criteria.min_mispricing_score:
                return False

        # Orderbook depth checks
        if criteria.min_orderbook_depth:
            depth = data.get("orderbook_depth", 0)
            if depth < criteria.min_orderbook_depth:
                return False

        # Category checks
        if criteria.categories:
            category = data.get("category") or getattr(market, "category", None)
            if category not in criteria.categories:
                return False

        # Time to resolution checks
        if criteria.min_time_to_resolution_hours or criteria.max_time_to_resolution_hours:
            time_to_res = data.get("time_to_resolution_hours")
            if time_to_res is not None:
                if criteria.min_time_to_resolution_hours and time_to_res < criteria.min_time_to_resolution_hours:
                    return False
                if criteria.max_time_to_resolution_hours and time_to_res > criteria.max_time_to_resolution_hours:
                    return False

        return True

    def learn_from_outcome(
        self,
        agent_name: str,
        outcome: TradeOutcome,
        market_features: MarketFeatures,
    ) -> None:
        """Learn from trade outcome to update criteria.

        Analyzes which market characteristics correlate with wins vs losses
        and updates criteria accordingly.

        Args:
            agent_name: Agent name.
            outcome: Trade outcome.
            market_features: Market features at trade time.
        """
        try:
            # Get recent outcomes for this agent
            recent_outcomes = self._get_recent_outcomes(agent_name, limit=100)
            recent_outcomes.append((outcome, market_features))

            # Analyze correlations
            updated_criteria = self._compute_optimal_criteria(
                agent_name,
                recent_outcomes,
            )

            # Save to cache and database
            self._criteria_cache[agent_name] = updated_criteria
            self._persist_criteria(agent_name, updated_criteria)

            logger.info(
                "criteria_updated_from_learning",
                agent=agent_name,
                sample_size=updated_criteria.sample_size,
                confidence=updated_criteria.confidence,
            )

        except Exception as e:
            logger.error(
                "learning_from_outcome_failed",
                agent=agent_name,
                error=str(e),
            )

    def _get_recent_outcomes(
        self,
        agent_name: str,
        limit: int = 100,
    ) -> list[tuple[TradeOutcome, MarketFeatures]]:
        """Get recent outcomes with market features.

        Args:
            agent_name: Agent name.
            limit: Maximum outcomes to retrieve.

        Returns:
            List of (outcome, features) tuples.
        """
        # TODO: Query agent_learning_events and reconstruct outcomes
        # For now, return empty list (learning will start from baseline)
        return []

    def _compute_optimal_criteria(
        self,
        agent_name: str,
        outcomes: list[tuple[TradeOutcome, MarketFeatures]],
    ) -> MarketCriteria:
        """Compute optimal criteria from outcomes.

        Analyzes which market characteristics correlate with profitable trades.

        Args:
            agent_name: Agent name.
            outcomes: List of (outcome, features) tuples.

        Returns:
            Updated MarketCriteria.
        """
        if len(outcomes) < 30:
            # Not enough data - return current criteria
            return self.get_criteria(agent_name)

        # Separate wins and losses
        wins = [
            (o, f) for o, f in outcomes
            if o.was_profitable
        ]
        losses = [
            (o, f) for o, f in outcomes
            if not o.was_profitable
        ]

        if not wins or not losses:
            # Need both wins and losses to learn
            return self.get_criteria(agent_name)

        # Calculate median features for wins vs losses
        win_features = [f for _, f in wins]
        loss_features = [f for _, f in losses]

        # Liquidity analysis
        win_liquidity_median = self._median([f.liquidity for f in win_features])
        loss_liquidity_median = self._median([f.liquidity for f in loss_features])

        # Spread analysis
        win_spread_median = self._median([f.spread_bps for f in win_features])
        loss_spread_median = self._median([f.spread_bps for f in loss_features])

        # Volume analysis
        win_volume_median = self._median([f.volume_24h for f in win_features])
        loss_volume_median = self._median([f.volume_24h for f in loss_features])

        # Build updated criteria
        criteria = MarketCriteria()

        # If wins have lower liquidity than losses, set max_liquidity
        if win_liquidity_median < loss_liquidity_median:
            criteria.max_liquidity = win_liquidity_median * Decimal("1.5")
        else:
            criteria.min_liquidity = win_liquidity_median * Decimal("0.7")

        # If wins have tighter spreads, set max_spread
        if win_spread_median < loss_spread_median:
            criteria.max_spread_bps = win_spread_median * 1.3

        # If wins have higher volume, set min_volume
        if win_volume_median > loss_volume_median:
            criteria.min_volume_24h = win_volume_median * Decimal("0.8")

        # Confidence based on sample size and win rate
        win_rate = len(wins) / len(outcomes)
        sample_size = len(outcomes)
        criteria.confidence = min(1.0, (sample_size / 100) * abs(win_rate - 0.5) * 4)

        criteria.sample_size = sample_size
        criteria.last_updated = datetime.now(timezone.utc)

        logger.info(
            "optimal_criteria_computed",
            agent=agent_name,
            sample_size=sample_size,
            win_rate=win_rate,
            confidence=criteria.confidence,
        )

        return criteria

    def _median(self, values: list) -> Any:
        """Calculate median of a list.

        Args:
            values: List of numeric values.

        Returns:
            Median value.
        """
        if not values:
            return 0

        sorted_vals = sorted(values)
        n = len(sorted_vals)

        if n % 2 == 0:
            return (sorted_vals[n // 2 - 1] + sorted_vals[n // 2]) / 2
        else:
            return sorted_vals[n // 2]

    def _persist_criteria(
        self,
        agent_name: str,
        criteria: MarketCriteria,
    ) -> None:
        """Persist learned criteria to database.

        Args:
            agent_name: Agent name.
            criteria: Criteria to save.
        """
        try:
            with self.engine.connect() as conn:
                # Serialize criteria to dict
                criteria_dict = {
                    "min_liquidity": str(criteria.min_liquidity) if criteria.min_liquidity else None,
                    "max_liquidity": str(criteria.max_liquidity) if criteria.max_liquidity else None,
                    "max_spread_bps": criteria.max_spread_bps,
                    "min_spread_bps": criteria.min_spread_bps,
                    "min_volume_24h": str(criteria.min_volume_24h) if criteria.min_volume_24h else None,
                    "min_mispricing_score": criteria.min_mispricing_score,
                    "min_orderbook_depth": criteria.min_orderbook_depth,
                    "categories": criteria.categories,
                    "min_time_to_resolution_hours": criteria.min_time_to_resolution_hours,
                    "max_time_to_resolution_hours": criteria.max_time_to_resolution_hours,
                    "confidence": criteria.confidence,
                }

                criteria_json = json.dumps(criteria_dict)

                # Upsert to agent_market_preferences
                conn.execute(
                    text("""
                        INSERT INTO agent_market_preferences (
                            agent_name, criteria, sample_size, last_updated
                        ) VALUES (
                            :agent_name, CAST(:criteria AS jsonb), :sample_size, :last_updated
                        )
                        ON CONFLICT (agent_name)
                        DO UPDATE SET
                            criteria = CAST(:criteria AS jsonb),
                            sample_size = :sample_size,
                            last_updated = :last_updated
                    """),
                    {
                        "agent_name": agent_name,
                        "criteria": criteria_json,
                        "sample_size": criteria.sample_size,
                        "last_updated": criteria.last_updated or datetime.now(timezone.utc),
                    },
                )
                conn.commit()

                logger.debug(
                    "criteria_persisted",
                    agent=agent_name,
                    confidence=criteria.confidence,
                )

        except Exception as e:
            logger.error(
                "criteria_persistence_failed",
                agent=agent_name,
                error=str(e),
            )


# Global singleton
_market_selector: Optional[AgentMarketSelector] = None


def get_market_selector() -> AgentMarketSelector:
    """Get global market selector singleton.

    Returns:
        AgentMarketSelector instance.
    """
    global _market_selector
    if _market_selector is None:
        _market_selector = AgentMarketSelector()
    return _market_selector
