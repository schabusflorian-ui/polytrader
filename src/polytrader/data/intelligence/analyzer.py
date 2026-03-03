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
from polytrader.data.storage import Database, MarketRepository, OHLCVBarRepository, OrderbookSnapshotRepository, get_database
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
            # Get all open market IDs in thread to avoid blocking event loop
            import asyncio

            market_ids = await asyncio.to_thread(self._list_open_market_ids)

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
            # Phase 1: Sync DB reads in thread to avoid blocking event loop.
            # All ORM access must happen inside _load_market_data; we extract
            # plain Python values so the session can close before async work.
            import asyncio

            market_data = await asyncio.to_thread(
                self._load_market_data, market_id
            )
            if market_data is None:
                return None

            (
                outcome_id, liquidity, volume_24h, volatility,
                spread, efficiency_score, latest_price,
                price_trend, price_change,
                liquidity_score, volume_score, volatility_score,
                spread_score, quality_score,
                category, status, days_to_close,
            ) = market_data

            # Phase 2: Async operations (use async sessions independently)
            insider_risk = None
            if self.settings.insider_detection_enabled:
                insider_risk = await self._assess_insider_risk(market_id)

            resolution_risk = None
            if hasattr(self.settings, 'uma_risk_detection_enabled') and self.settings.uma_risk_detection_enabled:
                resolution_risk = await self._assess_resolution_risk_by_id(market_id)

            whale_activity = None
            if self.settings.whale_tracking_enabled:
                whale_activity = await self._get_whale_activity(market_id)

            # Phase 3: Assemble intelligence (pure computation, no DB)
            intelligence = MarketIntelligence(
                market_id=market_id,
                quality_score=quality_score,
                liquidity_score=liquidity_score,
                efficiency_score=efficiency_score,
                volatility=volatility,
                spread=spread,
                volume_24h=volume_24h,
                liquidity=liquidity,
                price_trend=price_trend,
                last_updated=datetime.now(timezone.utc),
                structural_features={
                    "category": category,
                    "status": status,
                    "days_to_close": days_to_close,
                },
                whale_activity=whale_activity,
                insider_risk=insider_risk,
                metadata={
                    "outcome_id": outcome_id,
                    "latest_price": latest_price,
                    "price_change": price_change,
                    "resolution_risk": {
                        "dispute_probability": resolution_risk.dispute_probability,
                        "ambiguity_score": resolution_risk.ambiguity_score,
                        "controversy_level": resolution_risk.controversy_level,
                        "risk_factors": resolution_risk.risk_factors,
                    } if resolution_risk else None,
                },
            )

            return intelligence

        except Exception as e:
            logger.warning("market_analysis_failed", market_id=market_id, error=str(e))
            return None

    def _load_market_data(self, market_id: str) -> Optional[tuple]:
        """Load all market data from sync DB session.

        Runs in a thread via asyncio.to_thread() to avoid blocking
        the event loop. Extracts all values from ORM objects before
        the session closes (avoids DetachedInstanceError M-043).

        Args:
            market_id: Market ID.

        Returns:
            Tuple of extracted values, or None if market not found.
        """
        import statistics as stats_module

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            market = market_repo.get(market_id)
            if not market:
                return None

            # Get primary outcome ID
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
                    limit=168,
                    since=since_date,
                )

            # Extract scalar metrics from ORM
            liquidity = float(market.liquidity) if market.liquidity else 0.0
            volume_24h = float(market.volume_24h) if market.volume_24h else 0.0
            category = market.category
            status = market.status
            days_to_close = (
                (market.end_date - datetime.now(timezone.utc)).days
                if market.end_date
                else None
            )

            # Calculate volatility from OHLCV closes
            volatility = 0.0
            closes = [float(bar.close) for bar in bars] if bars else []
            if len(closes) > 1:
                returns = [
                    (closes[i] - closes[i - 1]) / closes[i - 1]
                    for i in range(1, len(closes))
                    if closes[i - 1] != 0
                ]
                if len(returns) > 1:
                    volatility = stats_module.stdev(returns)

            # Calculate spread from orderbook data (fallback to 2% estimate)
            spread = 0.02
            efficiency_score = 0.5
            latest_price = None

            if outcome_id:
                ob_repo = OrderbookSnapshotRepository(session)
                latest_ob = ob_repo.get_latest(
                    market_id=market_id, outcome_id=outcome_id
                )
                if latest_ob:
                    bid = float(latest_ob.best_bid_price) if latest_ob.best_bid_price else 0
                    ask = float(latest_ob.best_ask_price) if latest_ob.best_ask_price else 0
                    if bid > 0 and ask > bid:
                        mid = (bid + ask) / 2
                        spread = (ask - bid) / mid
                        latest_price = mid

                    imbalance = getattr(latest_ob, "imbalance_ratio", None)
                    if imbalance is not None:
                        efficiency_score = max(0.0, 1.0 - abs(1.0 - float(imbalance)))

            # Get latest price from OHLCV if orderbook didn't provide one
            if latest_price is None and closes:
                latest_price = closes[-1]

            # Determine price trend
            price_trend = PriceTrend.NEUTRAL
            price_change = 0.0
            if len(closes) >= 10:
                recent_close = closes[-1]
                older_close = closes[-10]
                price_change = (recent_close - older_close) / older_close if older_close != 0 else 0
                if price_change > 0.05:
                    price_trend = PriceTrend.BULLISH
                elif price_change < -0.05:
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

            return (
                outcome_id, liquidity, volume_24h, volatility,
                spread, efficiency_score, latest_price,
                price_trend, price_change,
                liquidity_score, volume_score, volatility_score,
                spread_score, quality_score,
                category, status, days_to_close,
            )

    def _list_open_market_ids(self) -> list[str]:
        """Load open market IDs from DB (sync, runs in thread).

        Returns:
            List of market ID strings.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            markets = market_repo.list_open(limit=1000)
            return [market.id for market in markets]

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
        now = datetime.now(timezone.utc)

        # Extract context from intelligence metadata
        outcome_id = intelligence.metadata.get("outcome_id") or ""
        latest_price = intelligence.metadata.get("latest_price")
        price_change = intelligence.metadata.get("price_change", 0.0)

        # Detect liquidity opportunities (high liquidity markets)
        if intelligence.liquidity > 50000:
            # Edge from half-spread (maker captures half the bid-ask spread)
            edge = intelligence.spread / 2 if intelligence.spread > 0 else 0.01
            opportunities.append(
                TradingOpportunity(
                    opportunity_id=f"{market_id}_liquidity_{int(now.timestamp())}",
                    type=OpportunityType.LIQUIDITY,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    confidence=min(intelligence.liquidity_score, 0.9),
                    expected_edge=edge,
                    recommended_side="buy" if intelligence.price_trend == PriceTrend.BULLISH else "sell",
                    current_price=latest_price,
                    reasons=["High liquidity market", f"Liquidity: ${intelligence.liquidity:,.0f}"],
                    detected_at=now,
                )
            )

        # Detect momentum opportunities
        if intelligence.price_trend != PriceTrend.NEUTRAL and intelligence.quality_score > 0.5:
            # Edge from price change magnitude (capped at 10%)
            edge = min(abs(price_change), 0.10) if price_change else 0.01
            opportunities.append(
                TradingOpportunity(
                    opportunity_id=f"{market_id}_momentum_{int(now.timestamp())}",
                    type=OpportunityType.MOMENTUM,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    confidence=intelligence.quality_score * 0.7,
                    expected_edge=edge,
                    recommended_side="buy" if intelligence.price_trend == PriceTrend.BULLISH else "sell",
                    current_price=latest_price,
                    reasons=[
                        f"Price trend: {intelligence.price_trend.value}",
                        f"Quality score: {intelligence.quality_score:.2f}",
                    ],
                    detected_at=now,
                )
            )

        # Detect whale-following opportunities (if enabled)
        if self.settings.whale_tracking_enabled:
            whale_opps = await self._detect_whale_opportunities(market_id)
            opportunities.extend(whale_opps)

        return opportunities

    async def _get_whale_activity(self, market_id: str) -> Optional[WhaleActivity]:
        """Get whale activity for a specific market.

        Delegates to shared whale query helper to keep logic DRY
        with the collector.

        Args:
            market_id: Market ID.

        Returns:
            WhaleActivity or None if no whale positions found.
        """
        try:
            from polytrader.data.intelligence.whale_queries import get_whale_activity_for_market

            async with self.database.async_session() as session:
                return await get_whale_activity_for_market(session, market_id)
        except Exception as e:
            logger.debug(
                "whale_activity_query_failed",
                market_id=market_id,
                error=str(e),
            )
            return None

    async def _assess_insider_risk(self, market_id: str) -> Optional[InsiderRisk]:
        """Assess insider trading risk for a market.
        
        Args:
            market_id: Market ID
            
        Returns:
            InsiderRisk assessment or None
        """
        try:
            from sqlalchemy import text
            
            # Query insider scores for traders flagged in this specific market.
            # insider_scores has no market_id column (trader-level scores),
            # so we join through insider_alerts which links traders to markets.
            # Use 7-day window instead of CURRENT_DATE to avoid gaps between
            # daily insider-detection runs.
            query = text("""
                SELECT COUNT(DISTINCT ins.trader_id) as suspicious_traders
                FROM insider_scores ins
                JOIN insider_alerts ia ON ins.trader_id = ia.trader_id
                WHERE ins.insider_score > :threshold
                  AND ins.flagged_for_review = TRUE
                  AND ins.calculated_date >= CURRENT_DATE - INTERVAL '7 days'
                  AND ia.market_id = :market_id
            """)

            async with self.database.async_session() as session:
                result = await session.execute(query, {
                    "threshold": self.settings.insider_score_threshold,
                    "market_id": market_id,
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

                # Check for recent pre-news positioning in this market
                prenews_query = text("""
                    SELECT COUNT(DISTINCT ins.trader_id) as prenews_count
                    FROM insider_scores ins
                    JOIN insider_alerts ia ON ins.trader_id = ia.trader_id
                    WHERE ins.prenews_positioning_score > 0.6
                      AND ins.calculated_date >= CURRENT_DATE - INTERVAL '7 days'
                      AND ia.market_id = :market_id
                """)

                prenews_result = await session.execute(
                    prenews_query, {"market_id": market_id}
                )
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
        """Detect opportunities based on whale positions.

        Queries whale_position_snapshots (active table) for markets where
        high-performing whales hold positions. A single whale with strong
        win rate is sufficient; multi-whale consensus increases confidence.

        Args:
            market_id: Market ID

        Returns:
            List of whale-following opportunities
        """
        opportunities = []

        try:
            from sqlalchemy import text

            # Find whale positions: >= 1 whale with win_rate > 55%
            # positioned on the same outcome in this market within 24h.
            # whale_position_snapshots.market_id stores condition_id (hex),
            # so JOIN through markets table to translate to numeric market_id.
            query = text("""
                SELECT
                    wps.outcome_id,
                    COUNT(DISTINCT wps.whale_address) as whale_count,
                    AVG(tp.win_rate) as avg_win_rate,
                    AVG(tcs.composite_score) as avg_score,
                    SUM(wps.position_value_usd) as total_position_usd
                FROM whale_position_snapshots wps
                JOIN markets m ON m.condition_id = wps.market_id
                JOIN trader_profiles tp ON tp.trader_id = wps.whale_address
                LEFT JOIN trader_composite_scores tcs ON tp.trader_id = tcs.trader_id
                WHERE m.id = :market_id
                  AND wps.snapshot_timestamp > NOW() - INTERVAL '24 hours'
                  AND tp.trader_tier = 'whale'
                  AND tp.win_rate > 0.55
                  AND wps.position_value_usd > 5000
                GROUP BY wps.outcome_id
                HAVING COUNT(DISTINCT wps.whale_address) >= 1
                ORDER BY COUNT(DISTINCT wps.whale_address) DESC
                LIMIT 3
            """)

            async with self.database.async_session() as session:
                result = await session.execute(query, {"market_id": market_id})
                rows = result.fetchall()

                now = datetime.now(timezone.utc)
                for row in rows:
                    avg_wr = float(row.avg_win_rate or 0.5)
                    avg_score = float(row.avg_score or 0) if row.avg_score else None
                    whale_count = int(row.whale_count)

                    # Confidence: base on win rate, bonus for multi-whale consensus
                    confidence = min(avg_wr * (1 + 0.1 * max(whale_count - 1, 0)), 0.95)
                    # Edge from win rate above breakeven
                    expected_edge = max(avg_wr - 0.5, 0.01)

                    opportunities.append(TradingOpportunity(
                        opportunity_id=f"{market_id}_whale_{row.outcome_id}_{int(now.timestamp())}",
                        type=OpportunityType.WHALE_FOLLOWING,
                        market_id=market_id,
                        outcome_id=row.outcome_id,
                        confidence=confidence,
                        expected_edge=expected_edge,
                        recommended_side="buy",
                        current_price=None,
                        reasons=[
                            f"{whale_count} whale{'s' if whale_count != 1 else ''} positioned (avg WR {avg_wr:.0%})",
                            f"Total position: ${float(row.total_position_usd):,.0f}",
                            f"Avg composite score: {avg_score:.2f}" if avg_score else "No composite scores",
                        ],
                        detected_at=now,
                        metadata={
                            "whale_count": whale_count,
                            "avg_win_rate": avg_wr,
                            "avg_composite_score": avg_score,
                            "total_position_usd": float(row.total_position_usd),
                        },
                    ))

        except Exception as e:
            logger.debug("whale_opportunity_detection_failed", market_id=market_id, error=str(e))

        return opportunities

    async def _assess_resolution_risk_by_id(self, market_id: str) -> Optional[Any]:
        """Assess UMA resolution risk for a market by ID.

        Loads the market from DB in a thread, then runs the risk detector.

        Args:
            market_id: Market ID.

        Returns:
            ResolutionRiskAssessment or None if assessment fails.
        """
        try:
            import asyncio

            from polytrader.data.uma.resolution_risk_detector import ResolutionRiskDetector
            from polytrader.data.storage import ResolutionRiskRepository

            # Load market and disputes in thread (sync DB access)
            domain_market, dispute_monitor = await asyncio.to_thread(
                self._load_resolution_data, market_id
            )
            if domain_market is None:
                return None

            risk_detector = ResolutionRiskDetector(dispute_monitor)

            # Check for active dispute
            disputes = dispute_monitor.get_disputes_for_market(market_id)
            active_dispute = None
            for dispute in disputes:
                if dispute.is_active():
                    active_dispute = dispute
                    break

            # Assess resolution risk (CPU-bound, no DB)
            assessment = risk_detector.assess_resolution_risk(domain_market, active_dispute)

            # Save assessment in thread (sync DB write)
            await asyncio.to_thread(self._save_resolution_assessment, assessment)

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

    def _load_resolution_data(self, market_id: str) -> tuple:
        """Load market and UMA dispute data for resolution risk (sync, runs in thread).

        Args:
            market_id: Market ID.

        Returns:
            Tuple of (DomainMarket, DisputeMonitor).
        """
        # Build domain market
        domain_market = None
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            market = market_repo.get(market_id)
            if market:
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

        # Load disputes
        if self.uma_monitoring_service:
            dispute_monitor = self.uma_monitoring_service.get_dispute_monitor()
        else:
            from polytrader.data.uma.dispute_monitor import DisputeMonitor
            from polytrader.data.storage import UMADisputeRepository

            dispute_monitor = DisputeMonitor()
            with self.database.session() as session:
                dispute_repo = UMADisputeRepository(session)
                db_disputes = dispute_repo.get_by_market(market_id)
                for db_dispute in db_disputes:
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

        return domain_market, dispute_monitor

    def _save_resolution_assessment(self, assessment: Any) -> None:
        """Persist resolution risk assessment (sync, runs in thread).

        Args:
            assessment: ResolutionRiskAssessment to save.
        """
        from polytrader.data.storage import ResolutionRiskRepository

        with self.database.session() as session:
            risk_repo = ResolutionRiskRepository(session)
            risk_repo.create(assessment)
            session.commit()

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
        import asyncio

        try:
            await asyncio.to_thread(
                self._persist_sync, intelligence, opportunities
            )
        except Exception as e:
            # Log but don't fail - cache is primary, DB is backup
            logger.warning(
                "intelligence_db_persist_failed",
                market_id=intelligence.market_id,
                error=str(e),
            )

    def _persist_sync(
        self,
        intelligence: MarketIntelligence,
        opportunities: list[TradingOpportunity],
    ) -> None:
        """Sync persistence helper (runs in thread).

        Args:
            intelligence: Market intelligence to persist.
            opportunities: Trading opportunities to persist.
        """
        from polytrader.data.storage.repositories import (
            IntelligenceRepository,
            TradingOpportunityRepository,
        )

        with self.database.session() as session:
            intel_repo = IntelligenceRepository(session)
            intel_repo.upsert_intelligence(intelligence)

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

    def get_stats(self) -> dict:
        """Get analyzer statistics.

        Returns:
            Dictionary with statistics.
        """
        return self._stats.copy()
