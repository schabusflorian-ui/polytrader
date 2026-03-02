"""
Intelligence API - Agent-facing API for accessing intelligence data.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.intelligence.cache import IntelligenceCache, get_intelligence_cache
from polytrader.data.intelligence.models import (
    InsiderRisk,
    MarketIntelligence,
    MarketQualityScore,
    MarketQuery,
    PriceTrend,
    TradingOpportunity,
    WhaleActivity,
)
from polytrader.data.storage import Database, MarketRepository, get_database

logger = get_logger(__name__)


class IntelligenceAPI:
    """API for agents to access market intelligence."""

    def __init__(
        self,
        database: Optional[Database] = None,
        cache: Optional[IntelligenceCache] = None,
    ):
        """Initialize intelligence API.

        Args:
            database: Database instance (uses global if None).
            cache: Intelligence cache instance.
        """
        self.database = database or get_database()
        self.cache = cache or get_intelligence_cache()

        logger.info("intelligence_api_initialized")

    def get_market_intelligence(self, market_id: str) -> Optional[MarketIntelligence]:
        """Get market intelligence from cache or database.

        Args:
            market_id: Market ID.

        Returns:
            MarketIntelligence or None if not available.
        """
        # Try cache first (fast path)
        intelligence = self.cache.get_intelligence(market_id)
        if intelligence:
            return intelligence

        # Fallback to database (slower but persistent)
        try:
            from polytrader.data.storage.repositories import IntelligenceRepository

            with self.database.session() as session:
                repo = IntelligenceRepository(session)
                model = repo.get_latest(market_id, max_age_hours=2.0)
                if model:
                    # Convert model to domain object
                    intelligence = self._model_to_intelligence(model)
                    # Warm the cache for next request
                    self.cache.set_intelligence(market_id, intelligence)
                    logger.debug(
                        "intelligence_loaded_from_db",
                        market_id=market_id,
                        quality_score=intelligence.quality_score,
                    )
                    return intelligence
        except Exception as e:
            logger.warning(
                "intelligence_db_fetch_failed",
                market_id=market_id,
                error=str(e),
            )

        logger.debug("intelligence_not_available", market_id=market_id)
        return None

    def get_market_quality_score(self, market_id: str) -> Optional[MarketQualityScore]:
        """Get market quality score.

        Args:
            market_id: Market ID.

        Returns:
            MarketQualityScore or None if not available.
        """
        return self.cache.get_quality_score(market_id)

    def get_market_opportunities(
        self, market_id: str
    ) -> list[TradingOpportunity]:
        """Get trading opportunities for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of trading opportunities (empty if none).
        """
        opportunities = self.cache.get_opportunities(market_id)
        return opportunities if opportunities else []

    def get_top_markets(
        self, criteria: str = "quality", limit: int = 50
    ) -> list[str]:
        """Get top markets by criteria.

        Args:
            criteria: Ranking criteria (quality, liquidity, volume).
            limit: Maximum number of markets to return.

        Returns:
            List of market IDs.
        """
        # Try cache first
        ranking = self.cache.get_market_ranking(criteria)
        if ranking:
            return ranking[:limit]

        # If not cached, query database
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=limit * 2)

            # Sort by criteria
            if criteria == "liquidity":
                markets.sort(
                    key=lambda m: float(m.liquidity) if m.liquidity else 0.0,
                    reverse=True,
                )
            elif criteria == "volume":
                markets.sort(
                    key=lambda m: float(m.volume_24h) if m.volume_24h else 0.0,
                    reverse=True,
                )
            else:  # quality - need to check cache
                # Filter by cached quality scores
                scored_markets = []
                for market in markets:
                    score = self.cache.get_quality_score(market.id)
                    if score:
                        scored_markets.append((market.id, score.quality_score))

                scored_markets.sort(key=lambda x: x[1], reverse=True)
                market_ids = [m[0] for m in scored_markets[:limit]]

                # Cache ranking
                self.cache.set_market_ranking(criteria, market_ids)
                return market_ids

            market_ids = [m.id for m in markets[:limit]]
            self.cache.set_market_ranking(criteria, market_ids)
            return market_ids

    def search_markets(self, query: MarketQuery) -> list[str]:
        """Search markets by query parameters.

        Args:
            query: Market query parameters.

        Returns:
            List of matching market IDs.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            # Get all open markets
            markets = market_repo.list_open(limit=query.limit * 2)

            # Filter by query parameters
            filtered = []

            for market in markets:
                # Category filter
                if query.categories and market.category not in query.categories:
                    continue

                # Get cached intelligence and quality score
                intelligence = self.cache.get_intelligence(market.id)
                quality_score = self.cache.get_quality_score(market.id)

                # Quality score filter
                if query.min_quality_score and quality_score:
                    if quality_score.quality_score < query.min_quality_score:
                        continue

                # Liquidity filter
                if query.min_liquidity:
                    liquidity = float(market.liquidity) if market.liquidity else 0.0
                    if liquidity < query.min_liquidity:
                        continue

                # Volume filter
                if query.min_volume_24h:
                    volume = float(market.volume_24h) if market.volume_24h else 0.0
                    if volume < query.min_volume_24h:
                        continue

                # Spread filter
                if query.max_spread and intelligence:
                    if intelligence.spread > query.max_spread:
                        continue

                # Price trend filter
                if query.price_trend and intelligence:
                    if intelligence.price_trend != query.price_trend:
                        continue

                filtered.append(market.id)

            # Apply limit and offset
            start = query.offset
            end = start + query.limit
            return filtered[start:end]

    def get_all_opportunities(
        self, min_confidence: float = 0.5
    ) -> list[TradingOpportunity]:
        """Get all trading opportunities across all markets.

        Args:
            min_confidence: Minimum confidence threshold.

        Returns:
            List of trading opportunities.
        """
        all_opportunities = []

        # Get all market IDs from database
        market_ids = []
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=1000)
            market_ids = [m.id for m in markets]

        # Get opportunities for each market
        for market_id in market_ids:
            opportunities = self.cache.get_opportunities(market_id)
            if opportunities:
                # Filter by confidence
                filtered = [
                    opp for opp in opportunities if opp.confidence >= min_confidence
                ]
                all_opportunities.extend(filtered)

        # Sort by confidence
        all_opportunities.sort(key=lambda x: x.confidence, reverse=True)

        return all_opportunities

    def get_historical_resolutions(
        self, category: Optional[str] = None, limit: int = 100
    ) -> list[dict]:
        """Get historical resolved markets for calibration.

        Args:
            category: Filter by category (optional).
            limit: Maximum number of resolutions to return.

        Returns:
            List of resolved market data.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            # Query resolved markets
            from polytrader.data.storage.models import MarketModel

            query = (
                session.query(MarketModel)
                .filter(MarketModel.status == "resolved")
                .filter(MarketModel.resolved_outcome_id.isnot(None))
            )

            if category:
                query = query.filter(MarketModel.category == category)

            query = query.order_by(MarketModel.resolution_date.desc()).limit(limit)

            results = []
            for market in query.all():
                results.append({
                    "market_id": market.id,
                    "question": market.question,
                    "category": market.category,
                    "resolved_outcome_id": market.resolved_outcome_id,
                    "resolution_date": market.resolution_date,
                    "volume_total": float(market.volume_total) if market.volume_total else 0.0,
                })

            return results

    async def get_tracked_markets(
        self, min_quality_score: Optional[float] = None, limit: int = 100
    ) -> list[dict]:
        """Get all tracked markets with their intelligence.

        Args:
            min_quality_score: Minimum quality score filter.
            limit: Maximum number of markets to return.

        Returns:
            List of market data with intelligence.
        """
        markets_data = []

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=limit * 2)

            for market in markets:
                quality_score = self.cache.get_quality_score(market.id)

                # Apply quality filter
                if min_quality_score and quality_score:
                    if quality_score.quality_score < min_quality_score:
                        continue

                markets_data.append({
                    "market_id": market.id,
                    "question": market.question,
                    "quality_score": quality_score.quality_score if quality_score else None,
                    "liquidity": float(market.liquidity) if market.liquidity else 0.0,
                    "volume_24h": float(market.volume_24h) if market.volume_24h else 0.0,
                    "status": market.status,
                })

                if len(markets_data) >= limit:
                    break

        return markets_data

    async def get_opportunities(
        self,
        min_confidence: Optional[float] = None,
        opportunity_type: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict]:
        """Get current trading opportunities.

        Args:
            min_confidence: Minimum confidence filter.
            opportunity_type: Filter by opportunity type.
            limit: Maximum number to return.

        Returns:
            List of opportunities.
        """
        all_opportunities = self.get_all_opportunities(
            min_confidence=min_confidence or 0.0
        )

        # Filter by type if specified
        if opportunity_type:
            all_opportunities = [
                opp for opp in all_opportunities if opp.opportunity_type == opportunity_type
            ]

        # Convert to dict format
        opportunities_data = []
        for opp in all_opportunities[:limit]:
            opportunities_data.append({
                "market_id": opp.market_id,
                "opportunity_type": opp.opportunity_type,
                "confidence": opp.confidence,
                "description": opp.description,
                "detected_at": opp.detected_at.isoformat() if opp.detected_at else None,
            })

        return opportunities_data

    async def get_top_quality_markets(self, limit: int = 20) -> list[dict]:
        """Get top quality markets.

        Args:
            limit: Number of markets to return.

        Returns:
            List of top quality markets with scores.
        """
        market_ids = self.get_top_markets(criteria="quality", limit=limit)

        markets_data = []
        with self.database.session() as session:
            market_repo = MarketRepository(session)

            for market_id in market_ids:
                market = market_repo.get(market_id)
                if not market:
                    continue

                quality_score = self.cache.get_quality_score(market_id)

                markets_data.append({
                    "market_id": market.id,
                    "question": market.question,
                    "quality_score": quality_score.quality_score if quality_score else 0.0,
                    "liquidity": float(market.liquidity) if market.liquidity else 0.0,
                    "volume_24h": float(market.volume_24h) if market.volume_24h else 0.0,
                    "status": market.status,
                })

        return markets_data

    async def get_recent_anomalies(self, limit: int = 50) -> list[dict]:
        """Get recently detected anomalies.

        Args:
            limit: Maximum number to return.

        Returns:
            List of anomalies.
        """
        # For now, return empty list as anomalies are stored in intelligence
        # In a full implementation, this would query a dedicated anomalies table
        anomalies = []

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=200)

            for market in markets:
                intelligence = self.cache.get_intelligence(market.id)
                if intelligence and hasattr(intelligence, 'anomalies'):
                    for anomaly in intelligence.anomalies:
                        anomalies.append({
                            "market_id": market.id,
                            "anomaly_type": anomaly.get("type", "unknown"),
                            "description": anomaly.get("description", ""),
                            "detected_at": anomaly.get("detected_at"),
                        })

                if len(anomalies) >= limit:
                    break

        return anomalies[:limit]

    async def get_service_stats(self) -> dict:
        """Get overall intelligence service statistics.

        Returns:
            Service statistics.
        """
        stats = self.cache.get_stats()

        # Get additional stats from database
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            total_markets = len(market_repo.list_open(limit=10000))

            # Count high quality markets
            high_quality_count = 0
            for market in market_repo.list_open(limit=1000):
                quality_score = self.cache.get_quality_score(market.id)
                if quality_score and quality_score.quality_score >= 0.7:
                    high_quality_count += 1

        return {
            "total_markets": total_markets,
            "cached_markets": stats.get("intelligence_entries", 0),
            "high_quality_markets": high_quality_count,
            "cache_stats": stats,
        }

    def _model_to_intelligence(self, model) -> MarketIntelligence:
        """Convert SQLAlchemy model to domain object.

        Reconstructs whale_activity and insider_risk from the
        structural_features JSONB (packed by IntelligenceRepository.upsert).

        Args:
            model: MarketIntelligenceModel from database.

        Returns:
            MarketIntelligence domain object.
        """
        from datetime import datetime
        from decimal import Decimal

        # Handle price_trend conversion
        try:
            price_trend = PriceTrend(model.price_trend)
        except (ValueError, KeyError):
            price_trend = PriceTrend.NEUTRAL

        sf = model.structural_features or {}

        # Reconstruct whale_activity from structural_features
        whale_activity = None
        wa_data = sf.get("whale_activity")
        if wa_data:
            whale_activity = WhaleActivity(
                active_whale_count=wa_data["active_whale_count"],
                total_whale_volume=Decimal(wa_data["total_whale_volume"]),
                net_whale_flow_24h=Decimal(wa_data["net_whale_flow_24h"]),
                whale_direction=wa_data.get("whale_direction"),
                top_whale_conviction=wa_data.get("top_whale_conviction"),
                timestamp=datetime.fromisoformat(wa_data["timestamp"]),
            )

        # Reconstruct insider_risk from structural_features
        insider_risk = None
        ir_data = sf.get("insider_risk")
        if ir_data:
            insider_risk = InsiderRisk(
                risk_level=ir_data["risk_level"],
                suspicious_trader_count=ir_data["suspicious_trader_count"],
                recent_prenews_positioning=ir_data["recent_prenews_positioning"],
                confidence=ir_data["confidence"],
                details=ir_data.get("details", {}),
                timestamp=datetime.fromisoformat(ir_data["timestamp"]),
            )

        return MarketIntelligence(
            market_id=model.market_id,
            quality_score=model.quality_score,
            liquidity_score=model.liquidity_score,
            efficiency_score=model.efficiency_score,
            volatility=model.volatility,
            spread=model.spread,
            volume_24h=model.volume_24h,
            liquidity=model.liquidity,
            price_trend=price_trend,
            last_updated=model.last_updated,
            structural_features=sf,
            whale_activity=whale_activity,
            insider_risk=insider_risk,
        )


# Global API instance
_api: Optional[IntelligenceAPI] = None


def get_intelligence_api() -> IntelligenceAPI:
    """Get or create global intelligence API.

    Returns:
        Global IntelligenceAPI instance.
    """
    global _api
    if _api is None:
        _api = IntelligenceAPI()
    return _api
