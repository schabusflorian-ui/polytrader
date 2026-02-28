"""
Intelligence Analyzer - Analyzes market data and generates intelligence.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.exploration.market_structure import MarketStructureAnalyzer
from polytrader.data.exploration.pattern_detector import PatternDetector
from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer
from polytrader.data.intelligence.cache import IntelligenceCache
from polytrader.data.intelligence.models import (
    InsiderRisk,
    MarketIntelligence,
    MarketQualityScore,
    OpportunityType,
    PriceTrend,
    TradingOpportunity,
    WhaleActivity,
)
from polytrader.core.models_polymarket import Market as DomainMarket, MarketStatus as DomainMarketStatus, MarketType as DomainMarketType
from polytrader.data.storage import Database, MarketRepository, OHLCVBarRepository, get_database
from polytrader.orchestration.events import Event, EventBus, EventType

logger = get_logger(__name__)


class IntelligenceAnalyzer:
    """Analyzes market data to generate actionable intelligence."""

    def __init__(
        self,
        database: Optional[Database] = None,
        cache: Optional[IntelligenceCache] = None,
        event_bus: Optional[EventBus] = None,
        uma_monitoring_service: Optional[Any] = None,
    ):
        """Initialize intelligence analyzer.

        Args:
            database: Database instance (uses global if None).
            cache: Intelligence cache instance.
            event_bus: Event bus for publishing events.
            uma_monitoring_service: UMA monitoring service for shared dispute monitor.
        """
        self.settings = get_settings()
        self.database = database or get_database()
        self.cache = cache
        self.event_bus = event_bus
        self.uma_monitoring_service = uma_monitoring_service

        # Initialize analyzers
        self.structure_analyzer = MarketStructureAnalyzer(database=self.database)
        self.statistical_analyzer = StatisticalAnalyzer(database=self.database)
        self.pattern_detector = PatternDetector(database=self.database)

        # Track statistics
        self._stats = {
            "markets_analyzed": 0,
            "opportunities_detected": 0,
            "alerts_generated": 0,
            "last_analysis": None,
        }

        logger.info("intelligence_analyzer_initialized")

    async def analyze_all_markets(self) -> dict[str, Any]:
        """Analyze all markets and generate intelligence.

        Returns:
            Dictionary with analysis statistics.
        """
        logger.info("analyzing_all_markets")

        stats = {
            "markets_analyzed": 0,
            "opportunities_detected": 0,
            "alerts_generated": 0,
        }

        try:
            # Get all open market IDs (extract inside session to avoid DetachedInstanceError)
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                markets = market_repo.list_open(limit=1000)
                market_ids = [market.id for market in markets]

            # Analyze each market by ID
            for market_id in market_ids:
                try:
                    # Generate market intelligence
                    intelligence = await self._analyze_market(market_id)

                    if intelligence:
                        # Cache intelligence
                        if self.cache:
                            self.cache.set_intelligence(market_id, intelligence)

                        # Generate quality score
                        quality_score = self._calculate_quality_score(intelligence)
                        if self.cache:
                            self.cache.set_quality_score(market_id, quality_score)

                        # Detect opportunities
                        opportunities = await self._detect_opportunities(
                            market_id, intelligence
                        )
                        if self.cache:
                            self.cache.set_opportunities(market_id, opportunities)

                        # Persist to database for durability and backtesting
                        await self._persist_to_database(
                            intelligence, quality_score, opportunities
                        )

                        stats["opportunities_detected"] += len(opportunities)

                        # Publish intelligence updated event
                        if self.event_bus:
                            await self.event_bus.publish(
                                EventType.INTELLIGENCE_UPDATED,
                                data={
                                    "market_id": market_id,
                                    "quality_score": quality_score.quality_score,
                                    "opportunities": len(opportunities),
                                },
                                source="intelligence_analyzer",
                            )

                        # Publish opportunity events
                        for opp in opportunities:
                            if opp.confidence > 0.7:
                                if self.event_bus:
                                    await self.event_bus.publish(
                                        EventType.OPPORTUNITY_DETECTED,
                                        data={
                                            "market_id": market_id,
                                            "opportunity_type": opp.type.value,
                                            "confidence": opp.confidence,
                                            "expected_edge": opp.expected_edge,
                                        },
                                        source="intelligence_analyzer",
                                    )
                                stats["alerts_generated"] += 1

                        stats["markets_analyzed"] += 1

                except Exception as e:
                    logger.warning(
                        "market_analysis_failed", market_id=market_id, error=str(e)
                    )
                    continue

            self._stats["markets_analyzed"] += stats["markets_analyzed"]
            self._stats["opportunities_detected"] += stats["opportunities_detected"]
            self._stats["alerts_generated"] += stats["alerts_generated"]
            self._stats["last_analysis"] = datetime.now(timezone.utc)

            logger.info(
                "analysis_completed",
                markets=stats["markets_analyzed"],
                opportunities=stats["opportunities_detected"],
            )

        except Exception as e:
            logger.error("analysis_failed", error=str(e), exc_info=True)

        return stats

    async def _analyze_market(self, market_id: str) -> Optional[MarketIntelligence]:
        """Analyze a specific market.

        Args:
            market_id: Market ID to analyze.

        Returns:
            MarketIntelligence or None if analysis failed.
        """
        try:
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                ohlcv_repo = OHLCVBarRepository(session)

                market = market_repo.get(market_id)
                if not market:
                    return None

                # Get primary outcome ID for the market
                outcome_id = None
                if market.outcomes and len(market.outcomes) > 0:
                    outcome_id = market.outcomes[0].id

                # Get recent OHLCV data (last 7 days)
                since_date = datetime.now(timezone.utc) - timedelta(days=7)
                bars = []
                if outcome_id:
                    bars = ohlcv_repo.get_recent(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timeframe=Timeframe.HOUR_1,
                        limit=168,  # 7 days * 24 hours
                        since=since_date,
                    )

                # Calculate basic metrics
                liquidity = float(market.liquidity) if market.liquidity else 0.0
                volume_24h = float(market.volume_24h) if market.volume_24h else 0.0

                # Calculate volatility
                volatility = 0.0
                if bars and len(bars) > 1:
                    closes = [float(bar.close) for bar in bars]
                    returns = [
                        (closes[i] - closes[i - 1]) / closes[i - 1]
                        for i in range(1, len(closes))
                        if closes[i - 1] != 0
                    ]
                    if returns:
                        import statistics

                        volatility = statistics.stdev(returns) if len(returns) > 1 else 0.0

                # Calculate spread (simplified)
                spread = 0.02  # Default 2%

                # Determine price trend
                price_trend = PriceTrend.NEUTRAL
                if bars and len(bars) >= 10:
                    recent_close = float(bars[-1].close)
                    older_close = float(bars[-10].close)
                    change = (recent_close - older_close) / older_close if older_close != 0 else 0

                    if change > 0.05:
                        price_trend = PriceTrend.BULLISH
                    elif change < -0.05:
                        price_trend = PriceTrend.BEARISH

                # Calculate scores
                liquidity_score = min(liquidity / 100000.0, 1.0)
                volume_score = min(volume_24h / 50000.0, 1.0)
                volatility_score = min(max(1.0 - volatility * 10, 0.0), 1.0)
                spread_score = max(1.0 - spread / 0.05, 0.0)

                quality_score = (
                    liquidity_score * 0.4
                    + volume_score * 0.3
                    + volatility_score * 0.2
                    + spread_score * 0.1
                )
                
                # Assess insider risk (if enabled)
                insider_risk = None
                if self.settings.insider_detection_enabled:
                    insider_risk = await self._assess_insider_risk(market_id)
                
                # Assess UMA resolution risk (if enabled)
                # Build domain market from ORM inside session to avoid DetachedInstance (M-043)
                resolution_risk = None
                if hasattr(self.settings, 'uma_risk_detection_enabled') and self.settings.uma_risk_detection_enabled:
                    try:
                        status_val = getattr(market, "status", None)
                        domain_status = DomainMarketStatus(status_val) if status_val else DomainMarketStatus.OPEN
                    except (ValueError, TypeError):
                        domain_status = DomainMarketStatus.OPEN
                    domain_market = DomainMarket(
                        id=str(market.id),
                        question=market.question or "",
                        description=getattr(market, "description", None) or "",
                        category=getattr(market, "category", None),
                        status=domain_status,
                        market_type=DomainMarketType.BINARY,
                        end_date=getattr(market, "end_date", None),
                    )
                    resolution_risk = await self._assess_resolution_risk(market_id, domain_market)
                
                # Collect whale activity (from cache if available)
                whale_activity = None
                if self.cache and self.settings.whale_tracking_enabled:
                    # Get from collector cache - this would be populated by collector
                    pass  # Whale activity will be added by collector

                # Create intelligence
                intelligence = MarketIntelligence(
                    market_id=market_id,
                    quality_score=quality_score,
                    liquidity_score=liquidity_score,
                    efficiency_score=0.5,  # Placeholder
                    volatility=volatility,
                    spread=spread,
                    volume_24h=volume_24h,
                    liquidity=liquidity,
                    price_trend=price_trend,
                    last_updated=datetime.now(timezone.utc),
                    structural_features={
                        "category": market.category,
                        "status": market.status,
                        "days_to_close": (market.end_date - datetime.now(timezone.utc)).days
                        if market.end_date
                        else None,
                    },
                    whale_activity=whale_activity,
                    insider_risk=insider_risk,
                    metadata={
                        "resolution_risk": {
                            "dispute_probability": resolution_risk.dispute_probability,
                            "ambiguity_score": resolution_risk.ambiguity_score,
                            "controversy_level": resolution_risk.controversy_level,
                            "risk_factors": resolution_risk.risk_factors,
                        } if resolution_risk else None
                    },
                )

                return intelligence

        except Exception as e:
            logger.warning("market_analysis_failed", market_id=market_id, error=str(e))
            return None

    def _calculate_quality_score(
        self, intelligence: MarketIntelligence
    ) -> MarketQualityScore:
        """Calculate detailed quality score.

        Args:
            intelligence: Market intelligence.

        Returns:
            MarketQualityScore.
        """
        return MarketQualityScore(
            market_id=intelligence.market_id,
            quality_score=intelligence.quality_score,
            liquidity_score=intelligence.liquidity_score,
            efficiency_score=intelligence.efficiency_score,
            volatility_score=max(1.0 - intelligence.volatility * 10, 0.0),
            spread_score=max(1.0 - intelligence.spread / 0.05, 0.0),
            volume_score=min(intelligence.volume_24h / 50000.0, 1.0),
            timestamp=datetime.now(timezone.utc),
            components={
                "liquidity": intelligence.liquidity_score,
                "efficiency": intelligence.efficiency_score,
                "volatility": max(1.0 - intelligence.volatility * 10, 0.0),
                "spread": max(1.0 - intelligence.spread / 0.05, 0.0),
                "volume": min(intelligence.volume_24h / 50000.0, 1.0),
            },
        )

    async def _detect_opportunities(
        self, market_id: str, intelligence: MarketIntelligence
    ) -> list[TradingOpportunity]:
        """Detect trading opportunities.

        Args:
            market_id: Market ID.
            intelligence: Market intelligence.

        Returns:
            List of trading opportunities.
        """
        opportunities = []

        # Detect liquidity opportunities (high liquidity markets)
        if intelligence.liquidity > 50000:
            opportunities.append(
                TradingOpportunity(
                    opportunity_id=f"{market_id}_liquidity_{int(datetime.now(timezone.utc).timestamp())}",
                    type=OpportunityType.LIQUIDITY,
                    market_id=market_id,
                    outcome_id="",  # Would need actual outcome ID
                    confidence=min(intelligence.liquidity_score, 0.9),
                    expected_edge=0.02,
                    recommended_side="buy" if intelligence.price_trend == PriceTrend.BULLISH else "sell",
                    current_price=0.5,  # Placeholder
                    reasons=["High liquidity market", f"Liquidity: ${intelligence.liquidity:,.0f}"],
                    detected_at=datetime.now(timezone.utc),
                )
            )

        # Detect momentum opportunities
        if intelligence.price_trend != PriceTrend.NEUTRAL and intelligence.quality_score > 0.5:
            opportunities.append(
                TradingOpportunity(
                    opportunity_id=f"{market_id}_momentum_{int(datetime.now(timezone.utc).timestamp())}",
                    type=OpportunityType.MOMENTUM,
                    market_id=market_id,
                    outcome_id="",
                    confidence=intelligence.quality_score * 0.7,
                    expected_edge=0.03,
                    recommended_side="buy" if intelligence.price_trend == PriceTrend.BULLISH else "sell",
                    current_price=0.5,
                    reasons=[
                        f"Price trend: {intelligence.price_trend.value}",
                        f"Quality score: {intelligence.quality_score:.2f}",
                    ],
                    detected_at=datetime.now(timezone.utc),
                )
            )

        # Detect whale-following opportunities (if enabled)
        if self.settings.whale_tracking_enabled:
            whale_opps = await self._detect_whale_opportunities(market_id)
            opportunities.extend(whale_opps)

        return opportunities
    
    async def _assess_insider_risk(self, market_id: str) -> Optional[InsiderRisk]:
        """Assess insider trading risk for a market.
        
        Args:
            market_id: Market ID
            
        Returns:
            InsiderRisk assessment or None
        """
        try:
            from sqlalchemy import text
            
            # Query insider scores for traders active in this market
            query = text("""
                SELECT COUNT(*) as suspicious_traders
                FROM insider_scores ins
                WHERE ins.insider_score > :threshold
                  AND ins.flagged_for_review = TRUE
                  AND ins.calculated_date = CURRENT_DATE
            """)
            
            async with self.database.async_session() as session:
                result = await session.execute(query, {
                    "threshold": self.settings.insider_score_threshold
                })
                row = result.fetchone()

                suspicious_count = int(row.suspicious_traders or 0)

                # Determine risk level
                risk_level = "low"
                confidence = 0.5

                if suspicious_count >= 5:
                    risk_level = "critical"
                    confidence = 0.9
                elif suspicious_count >= 3:
                    risk_level = "high"
                    confidence = 0.8
                elif suspicious_count >= 1:
                    risk_level = "medium"
                    confidence = 0.7

                # Check for recent pre-news positioning
                prenews_query = text("""
                    SELECT COUNT(*) as prenews_count
                    FROM insider_scores
                    WHERE prenews_positioning_score > 0.6
                      AND calculated_date >= CURRENT_DATE - INTERVAL '2 days'
                """)

                prenews_result = await session.execute(prenews_query)
                prenews_row = prenews_result.fetchone()
                recent_prenews = (prenews_row.prenews_count or 0) > 0

                return InsiderRisk(
                    risk_level=risk_level,
                    suspicious_trader_count=suspicious_count,
                    recent_prenews_positioning=recent_prenews,
                    confidence=confidence,
                    details={
                        "market_id": market_id,
                        "threshold": self.settings.insider_score_threshold,
                    },
                    timestamp=datetime.now(timezone.utc)
                )
                
        except Exception as e:
            logger.debug("insider_risk_assessment_failed", market_id=market_id, error=str(e))
            return None
    
    async def _detect_whale_opportunities(self, market_id: str) -> list[TradingOpportunity]:
        """Detect opportunities based on whale activity.
        
        Args:
            market_id: Market ID
            
        Returns:
            List of whale-following opportunities
        """
        opportunities = []
        
        try:
            from sqlalchemy import text
            
            # Get active copy-trading signals for this market
            query = text("""
                SELECT 
                    cs.market_id,
                    cs.outcome_id,
                    cs.direction,
                    cs.source_trader_id,
                    cs.source_trader_score,
                    cs.source_trader_win_rate,
                    cs.position_size_suggestion,
                    cs.confidence,
                    cs.generated_at,
                    tp.trader_tier,
                    m.question as market_title,
                    o.name as outcome_name
                FROM copytrading_signals cs
                JOIN trader_profiles tp ON cs.source_trader_id = tp.trader_id
                JOIN markets m ON cs.market_id = m.id
                JOIN outcomes o ON cs.outcome_id = o.id
                WHERE cs.market_id = :market_id
                  AND cs.executed = FALSE
                  AND cs.confidence >= 0.7
                  AND (cs.expires_at IS NULL OR cs.expires_at > NOW())
                ORDER BY cs.confidence DESC
                LIMIT 5
            """)
            
            async with self.database.async_session() as session:
                result = await session.execute(query, {"market_id": market_id})
                rows = result.fetchall()

                for row in rows:
                    opportunities.append(TradingOpportunity(
                        opportunity_id=f"{market_id}_whale_{int(datetime.now(timezone.utc).timestamp())}",
                        type=OpportunityType.WHALE_FOLLOWING,
                        market_id=market_id,
                        outcome_id=row.outcome_id,
                        confidence=float(row.confidence),
                        expected_edge=float(row.source_trader_win_rate) - 0.5,  # Win rate above 50%
                        recommended_side=row.direction.lower(),
                        current_price=0.5,  # Would need to fetch actual price
                        reasons=[
                            f"Whale {row.trader_tier} ({row.source_trader_win_rate:.1%} WR)",
                            f"{row.direction}ing position",
                            f"Confidence: {row.confidence:.1%}",
                        ],
                        detected_at=datetime.now(timezone.utc),
                        metadata={
                            "whale_address": row.source_trader_id[:10],
                            "whale_score": float(row.source_trader_score),
                            "position_size": float(row.position_size_suggestion),
                        }
                    ))
                    
        except Exception as e:
            logger.debug("whale_opportunity_detection_failed", market_id=market_id, error=str(e))
        
        return opportunities

    async def _assess_resolution_risk(
        self,
        market_id: str,
        market: Any,
    ) -> Optional[Any]:
        """Assess UMA resolution risk for a market.

        Args:
            market_id: Market ID.
            market: Market object.

        Returns:
            ResolutionRiskAssessment or None if assessment fails.
        """
        try:
            from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector
            from polytrader.data.storage import ResolutionRiskRepository

            # Use shared dispute monitor from monitoring service if available
            if self.uma_monitoring_service:
                dispute_monitor = self.uma_monitoring_service.get_dispute_monitor()
            else:
                # Fallback: Load from database
                from polytrader.data.uma.dispute_monitor import DisputeMonitor
                from polytrader.data.storage import UMADisputeRepository

                dispute_monitor = DisputeMonitor()
                # Load disputes for this market from database
                with self.database.session() as session:
                    dispute_repo = UMADisputeRepository(session)
                    db_disputes = dispute_repo.get_by_market(market_id)
                    for db_dispute in db_disputes:
                        # Convert to domain model and add to monitor
                        from polytrader.data.uma.models import UMADispute
                        dispute = UMADispute(
                            dispute_id=db_dispute.dispute_id,
                            market_id=db_dispute.market_id,
                            disputed_at=db_dispute.disputed_at,
                            disputer_address=db_dispute.disputer_address or "",
                            original_outcome=db_dispute.original_outcome or "",
                            disputed_outcome=db_dispute.disputed_outcome or "",
                            bond_amount=db_dispute.bond_amount or 0,
                            status=db_dispute.status,
                            voting_ends_at=db_dispute.voting_ends_at,
                            resolved_at=db_dispute.resolved_at,
                            final_outcome=db_dispute.final_outcome,
                            total_votes_for=db_dispute.total_votes_for or 0,
                            total_votes_against=db_dispute.total_votes_against or 0,
                            votes_revealed=db_dispute.votes_revealed or 0,
                            votes_unrevealed=db_dispute.votes_unrevealed or 0,
                            metadata=db_dispute.metadata or {},
                        )
                        dispute_monitor.add_dispute(dispute)

            risk_detector = ResolutionRiskDetector(dispute_monitor)

            # Check for active dispute
            disputes = dispute_monitor.get_disputes_for_market(market_id)
            active_dispute = None
            for dispute in disputes:
                if dispute.is_active():
                    active_dispute = dispute
                    break

            # Assess resolution risk
            assessment = risk_detector.assess_resolution_risk(market, active_dispute)

            # Save assessment to database
            with self.database.session() as session:
                risk_repo = ResolutionRiskRepository(session)
                risk_repo.create(assessment)
                session.commit()

            logger.debug(
                "resolution_risk_assessed",
                market_id=market_id,
                dispute_probability=assessment.dispute_probability,
                controversy=assessment.controversy_level,
            )

            return assessment

        except Exception as e:
            logger.warning(
                "resolution_risk_assessment_failed",
                market_id=market_id,
                error=str(e),
                exc_info=True,
            )
            return None

    async def _persist_to_database(
        self,
        intelligence: MarketIntelligence,
        quality_score: MarketQualityScore,
        opportunities: list[TradingOpportunity],
    ) -> None:
        """Persist intelligence data to PostgreSQL for durability.

        This enables:
        - Data survival across service restarts
        - Historical intelligence for backtesting
        - DB fallback when cache misses

        Args:
            intelligence: Market intelligence to persist.
            quality_score: Quality score to persist.
            opportunities: Trading opportunities to persist.
        """
        try:
            from polytrader.data.storage.repositories import (
                IntelligenceRepository,
                TradingOpportunityRepository,
            )

            with self.database.session() as session:
                # Persist intelligence (upsert by market_id)
                intel_repo = IntelligenceRepository(session)
                intel_repo.upsert_intelligence(intelligence)

                # Persist opportunities (upsert by opportunity_id)
                opp_repo = TradingOpportunityRepository(session)
                for opp in opportunities:
                    opp_repo.upsert(opp)

                session.commit()

                logger.debug(
                    "intelligence_persisted_to_db",
                    market_id=intelligence.market_id,
                    quality_score=intelligence.quality_score,
                    opportunities_count=len(opportunities),
                )

        except Exception as e:
            # Log but don't fail - cache is primary, DB is backup
            logger.warning(
                "intelligence_db_persist_failed",
                market_id=intelligence.market_id,
                error=str(e),
            )

    def get_stats(self) -> dict:
        """Get analyzer statistics.

        Returns:
            Dictionary with statistics.
        """
        return self._stats.copy()
