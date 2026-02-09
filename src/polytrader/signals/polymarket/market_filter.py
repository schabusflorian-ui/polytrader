"""
Market filtering service.

Filters markets based on criteria for trading opportunities.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.liquidity_tiers import LiquidityTier, get_liquidity_tier
from polytrader.core.threshold_config import get_threshold_config
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.signals.polymarket.market_efficiency_scorer import (
    MarketEfficiencyScorer,
    MarketRegime,
)
from polytrader.signals.polymarket.anti_arbitrage_filter import AntiArbitrageFilter

logger = get_logger(__name__)


class MarketFilter:
    """Service for filtering markets based on trading criteria."""

    def __init__(
        self,
        database: Optional[Database] = None,
        use_efficiency_filter: bool = True,
        use_config_thresholds: bool = True,
    ) -> None:
        """Initialize market filter.

        Args:
            database: Database instance (uses global if None).
            use_efficiency_filter: Enable market efficiency filtering.
            use_config_thresholds: Use thresholds from config file (default: True).
        """
        self.database = database or get_database()
        self.use_efficiency_filter = use_efficiency_filter
        self.use_config_thresholds = use_config_thresholds
        self.threshold_config = get_threshold_config() if use_config_thresholds else None
        
        # Initialize efficiency components
        if use_efficiency_filter:
            self.efficiency_scorer = MarketEfficiencyScorer()
            self.arbitrage_filter = AntiArbitrageFilter()
        else:
            self.efficiency_scorer = None
            self.arbitrage_filter = None

    def filter_markets(
        self,
        status: MarketStatus = MarketStatus.OPEN,
        category: Optional[str] = None,
        min_volume_24h: Optional[Decimal] = None,
        min_liquidity: Optional[Decimal] = None,
        max_time_to_close_hours: Optional[float] = None,
        min_time_to_close_hours: Optional[float] = None,
        min_price_spread: Optional[Decimal] = None,
        min_liquidity_tier: Optional[LiquidityTier] = None,
        filter_illiquid: bool = True,
        limit: int = 100,
        # Efficiency filtering parameters
        max_efficiency_score: Optional[float] = None,
        max_bot_activity: Optional[float] = None,
        allowed_regimes: Optional[list[MarketRegime]] = None,
        min_priority: Optional[float] = None,
        filter_arbitrage_markets: bool = True,
    ) -> list[Market]:
        """Filter markets based on criteria.

        Args:
            status: Market status filter.
            category: Category filter (optional).
            min_volume_24h: Minimum 24-hour volume.
            min_liquidity: Minimum liquidity.
            max_time_to_close_hours: Maximum hours until market closes.
            min_time_to_close_hours: Minimum hours until market closes.
            min_price_spread: Minimum price spread between outcomes (for arbitrage).
            min_liquidity_tier: Minimum liquidity tier (e.g., LiquidityTier.MEDIUM).
            filter_illiquid: If True, filter out FILTER tier markets (default: True).
            limit: Maximum number of results.
            max_efficiency_score: Skip markets with efficiency > this (0.7 = efficient).
            max_bot_activity: Skip markets with bot activity > this (0.6 = bot-dominated).
            allowed_regimes: Only include markets in these regimes (e.g., [INEFFICIENT, SEMI_EFFICIENT]).
            min_priority: Minimum priority score for inclusion (0.0-1.0).
            filter_arbitrage_markets: Auto-skip arbitrage-dominated markets.

        Returns:
            List of filtered markets.
        """
        logger.info(
            "market_filter_started",
            status=status.value,
            category=category,
            min_volume_24h=str(min_volume_24h) if min_volume_24h else None,
            min_liquidity_tier=min_liquidity_tier.value if min_liquidity_tier else None,
            filter_illiquid=filter_illiquid,
        )

        # Use config defaults if parameters not provided
        if self.threshold_config:
            if min_liquidity is None:
                min_liquidity = self.threshold_config.get_market_filter("min_liquidity")
            if min_volume_24h is None:
                min_volume_24h = self.threshold_config.get_market_filter("min_volume_24h")
            if max_time_to_close_hours is None:
                max_time_to_close_hours = self.threshold_config.get_market_filter("max_time_to_close_hours")
            if min_time_to_close_hours is None:
                min_time_to_close_hours = self.threshold_config.get_market_filter("min_time_to_close_hours")

        with self.database.session() as session:
            repo = MarketRepository(session)
            db_markets = repo.list_open(category=category, limit=limit * 2)  # Fetch more for filtering

            logger.info(
                "markets_from_database",
                count=len(db_markets),
                category=category,
                limit_requested=limit * 2
            )

            filtered_markets = []
            efficiency_scores = {}  # Track efficiency scores for logging

            for db_market in db_markets:
                # Convert to domain model
                market = self._db_to_domain(db_market)

                # Apply basic filters first
                passes = self._passes_filters(
                    market,
                    min_volume_24h=min_volume_24h,
                    min_liquidity=min_liquidity,
                    max_time_to_close_hours=max_time_to_close_hours,
                    min_time_to_close_hours=min_time_to_close_hours,
                    min_price_spread=min_price_spread,
                    min_liquidity_tier=min_liquidity_tier,
                    filter_illiquid=filter_illiquid,
                )

                if not passes:
                    # Detailed logging to diagnose which filter rejected the market
                    time_to_close_hours = market.time_until_close() / 3600 if market.time_until_close() else None
                    logger.warning(
                        "market_filtered_out_detailed",
                        market_id=market.id[:16],
                        liquidity=float(market.liquidity) if market.liquidity else 0,
                        status=market.status.value if market.status else None,
                        time_to_close_hours=time_to_close_hours,
                        # Log filter parameters for debugging
                        max_time_to_close=max_time_to_close_hours,
                        min_time_to_close=min_time_to_close_hours,
                        min_liquidity=float(min_liquidity) if min_liquidity else None,
                        filter_illiquid=filter_illiquid,
                    )
                    continue

                # Apply efficiency filters if enabled
                if self.use_efficiency_filter:
                    # Quick arbitrage filter first (fast rejection)
                    if filter_arbitrage_markets and self.arbitrage_filter:
                        if self.arbitrage_filter.is_arbitrage_dominated(market):
                            logger.debug(
                                "market_filtered_arbitrage",
                                market_id=market.id[:16],
                                reason="arbitrage_dominated",
                            )
                            continue

                    # Full efficiency scoring (if needed)
                    if (
                        max_efficiency_score is not None
                        or max_bot_activity is not None
                        or allowed_regimes is not None
                        or min_priority is not None
                    ):
                        efficiency_score = self.efficiency_scorer.calculate_efficiency_score(
                            market
                        )
                        efficiency_scores[market.id] = efficiency_score

                        # Check efficiency threshold
                        if (
                            max_efficiency_score is not None
                            and efficiency_score.efficiency_score > max_efficiency_score
                        ):
                            logger.debug(
                                "market_filtered_efficient",
                                market_id=market.id[:16],
                                efficiency=efficiency_score.efficiency_score,
                                threshold=max_efficiency_score,
                            )
                            continue

                        # Check bot activity threshold
                        if (
                            max_bot_activity is not None
                            and efficiency_score.bot_activity_score > max_bot_activity
                        ):
                            logger.debug(
                                "market_filtered_bots",
                                market_id=market.id[:16],
                                bot_score=efficiency_score.bot_activity_score,
                                threshold=max_bot_activity,
                            )
                            continue

                        # Check regime filter
                        if allowed_regimes is not None:
                            if efficiency_score.regime not in allowed_regimes:
                                logger.debug(
                                    "market_filtered_regime",
                                    market_id=market.id[:16],
                                    regime=efficiency_score.regime.value,
                                    allowed=[ r.value for r in allowed_regimes],
                                )
                                continue

                        # Check priority threshold
                        if min_priority is not None and efficiency_score.priority < min_priority:
                            logger.debug(
                                "market_filtered_priority",
                                market_id=market.id[:16],
                                priority=efficiency_score.priority,
                                threshold=min_priority,
                            )
                            continue

                filtered_markets.append(market)

                if len(filtered_markets) >= limit:
                    break

            # Log efficiency statistics if available
            if efficiency_scores:
                avg_efficiency = sum(s.efficiency_score for s in efficiency_scores.values()) / len(
                    efficiency_scores
                )
                avg_priority = sum(s.priority for s in efficiency_scores.values()) / len(
                    efficiency_scores
                )
                logger.info(
                    "efficiency_filtering_stats",
                    markets_scored=len(efficiency_scores),
                    markets_passed=len(filtered_markets),
                    avg_efficiency=round(avg_efficiency, 2),
                    avg_priority=round(avg_priority, 2),
                )

            logger.info("market_filter_completed", filtered_count=len(filtered_markets))
            return filtered_markets

    def _passes_filters(
        self,
        market: Market,
        min_volume_24h: Optional[Decimal] = None,
        min_liquidity: Optional[Decimal] = None,
        max_time_to_close_hours: Optional[float] = None,
        min_time_to_close_hours: Optional[float] = None,
        min_price_spread: Optional[Decimal] = None,
        min_liquidity_tier: Optional[LiquidityTier] = None,
        filter_illiquid: bool = True,
    ) -> bool:
        """Check if market passes all filters.

        Args:
            market: Market to check.
            min_volume_24h: Minimum 24-hour volume.
            min_liquidity: Minimum liquidity.
            max_time_to_close_hours: Maximum hours until close.
            min_time_to_close_hours: Minimum hours until close.
            min_price_spread: Minimum price spread.
            min_liquidity_tier: Minimum liquidity tier.
            filter_illiquid: If True, filter out FILTER tier markets.

        Returns:
            True if market passes all filters.
        """
        # Liquidity tier filters
        tier = get_liquidity_tier(market)
        
        # Filter out illiquid markets if requested
        if filter_illiquid and tier == LiquidityTier.FILTER:
            return False
        
        # Check minimum tier requirement
        if min_liquidity_tier:
            # Define tier ordering (higher = more liquid)
            tier_order = {
                LiquidityTier.FILTER: 0,
                LiquidityTier.LOW: 1,
                LiquidityTier.MEDIUM: 2,
                LiquidityTier.HIGH: 3,
            }
            if tier_order.get(tier, 0) < tier_order.get(min_liquidity_tier, 0):
                return False
        
        # Volume filter
        if min_volume_24h and market.volume_24h < min_volume_24h:
            return False

        # Liquidity filter
        if min_liquidity and market.liquidity < min_liquidity:
            return False

        # Time to close filters
        time_to_close = market.time_until_close()
        if time_to_close is not None:
            hours_to_close = time_to_close / 3600

            if max_time_to_close_hours and hours_to_close > max_time_to_close_hours:
                return False

            # TEMPORARILY REMOVED: Allow negative time_to_close (recently closed markets awaiting resolution)
            # Markets marked "open" in database but past end_date can still be valid trading opportunities
            # if min_time_to_close_hours and hours_to_close < min_time_to_close_hours:
            #     return False

        # Price spread filter (requires outcome data)
        if min_price_spread is not None:
            if not self._check_price_spread(market, min_price_spread):
                return False

        return True

    def _check_price_spread(self, market: Market, min_spread: Decimal) -> bool:
        """Check if market has sufficient price spread between outcomes.

        Args:
            market: Market to check.
            min_spread: Minimum required spread.

        Returns:
            True if spread is sufficient.
        """
        with self.database.session() as session:
            from polytrader.data.storage import OutcomeRepository

            repo = OutcomeRepository(session)
            outcomes = repo.get_by_market(market.id)

            if len(outcomes) < 2:
                return False

            # For binary markets, check YES vs NO spread
            prices = [float(outcome.price) for outcome in outcomes if outcome.price]
            if len(prices) < 2:
                return False

            max_price = Decimal(str(max(prices)))
            min_price = Decimal(str(min(prices)))
            spread = max_price - min_price

            return spread >= min_spread

    def _db_to_domain(self, db_market) -> Market:
        """Convert database model to domain model.

        Args:
            db_market: Database market model.

        Returns:
            Domain market model.
        """
        from polytrader.core.models_polymarket import MarketType

        return Market(
            id=db_market.id,
            slug=db_market.slug,
            question=db_market.question,
            description=db_market.description,
            category=db_market.category,
            status=MarketStatus(db_market.status),
            market_type=MarketType(db_market.market_type) if db_market.market_type else MarketType.BINARY,
            start_date=db_market.start_date,
            end_date=db_market.end_date,
            resolution_date=db_market.resolution_date,
            resolved_outcome_id=db_market.resolved_outcome_id,
            volume_total=db_market.volume_total,
            volume_24h=db_market.volume_24h,
            liquidity=db_market.liquidity,
        )

    def find_arbitrage_opportunities(
        self,
        min_spread: Decimal = Decimal("0.05"),  # 5% spread
        limit: int = 50,
    ) -> list[tuple[Market, Decimal]]:
        """Find markets with arbitrage opportunities (price discrepancies).

        Args:
            min_spread: Minimum price spread to consider arbitrage.
            limit: Maximum number of opportunities to return.

        Returns:
            List of (market, spread) tuples sorted by spread (highest first).
        """
        logger.info("arbitrage_scan_started", min_spread=str(min_spread))

        opportunities = []

        with self.database.session() as session:
            from polytrader.data.storage import MarketRepository, OutcomeRepository

            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            db_markets = market_repo.list_open(limit=limit * 2)

            for db_market in db_markets:
                market = self._db_to_domain(db_market)
                outcomes = outcome_repo.get_by_market(market.id)

                if len(outcomes) < 2:
                    continue

                prices = [float(outcome.price) for outcome in outcomes if outcome.price]
                if len(prices) < 2:
                    continue

                max_price = Decimal(str(max(prices)))
                min_price = Decimal(str(min(prices)))
                spread = max_price - min_price

                if spread >= min_spread:
                    opportunities.append((market, spread))

        # Sort by spread (highest first)
        opportunities.sort(key=lambda x: x[1], reverse=True)

        logger.info("arbitrage_scan_completed", opportunities_found=len(opportunities))
        return opportunities[:limit]
    
    async def filter_by_factors(
        self,
        markets: list[Market],
        factor_calculator,  # FactorCalculator instance
        min_smart_money: float = 0.5,
        max_crowding: float = 0.7,
        require_positive_divergence: bool = False,
        min_tier_performance: float = 0.3,
        min_whale_momentum: Optional[float] = None
    ) -> list[Market]:
        """
        Filter markets using whale/leaderboard factors.
        
        Professional quant approach: Skip markets where even whales lose,
        avoid crowded trades, look for sentiment divergence.
        
        Args:
            markets: List of markets to filter
            factor_calculator: FactorCalculator instance
            min_smart_money: Minimum smart money factor (0-1)
            max_crowding: Maximum crowding risk (0-1)
            require_positive_divergence: If True, require positive sentiment divergence
            min_tier_performance: Minimum tier performance factor (0-1)
            min_whale_momentum: Minimum whale momentum (optional)
            
        Returns:
            Filtered list of markets
        """
        from polytrader.data.storage.models import MarketModel
        
        logger.info(
            "factor_based_filtering_started",
            market_count=len(markets),
            min_smart_money=min_smart_money,
            max_crowding=max_crowding
        )
        
        filtered_markets = []
        
        # We need database session for factor calculation
        with self.database.session() as session:
            from polytrader.data.storage import MarketRepository
            market_repo = MarketRepository(session)
            
            for market in markets:
                try:
                    # Get market model from database
                    db_market = market_repo.get_by_condition_id(market.condition_id)
                    if not db_market:
                        continue
                    
                    # Calculate factors (using first outcome)
                    if not market.outcomes or len(market.outcomes) == 0:
                        continue
                    
                    outcome_id = market.outcomes[0].id
                    
                    # Calculate factors asynchronously
                    factors = await factor_calculator.calculate_factors(
                        market=db_market,
                        outcome_id=outcome_id,
                        include_phase2_factors=True
                    )
                    
                    # Apply factor filters
                    
                    # Filter 1: Smart money factor
                    if factors.smart_money_factor is not None:
                        if factors.smart_money_factor < min_smart_money:
                            logger.debug(
                                "market_filtered_smart_money",
                                market_id=market.id,
                                smart_money=factors.smart_money_factor,
                                threshold=min_smart_money
                            )
                            continue
                    
                    # Filter 2: Crowding risk (CRITICAL for risk management)
                    if factors.crowding_risk_factor is not None:
                        if factors.crowding_risk_factor > max_crowding:
                            logger.warning(
                                "market_filtered_crowding",
                                market_id=market.id,
                                crowding=factors.crowding_risk_factor,
                                threshold=max_crowding
                            )
                            continue
                    
                    # Filter 3: Sentiment divergence (if required)
                    if require_positive_divergence:
                        if factors.sentiment_divergence_factor is not None:
                            if factors.sentiment_divergence_factor <= 0:
                                logger.debug(
                                    "market_filtered_divergence",
                                    market_id=market.id,
                                    divergence=factors.sentiment_divergence_factor
                                )
                                continue
                    
                    # Filter 4: Tier performance (avoid markets where whales lose)
                    if factors.tier_performance_factor is not None:
                        if factors.tier_performance_factor < min_tier_performance:
                            logger.debug(
                                "market_filtered_tier_performance",
                                market_id=market.id,
                                tier_performance=factors.tier_performance_factor,
                                threshold=min_tier_performance
                            )
                            continue
                    
                    # Filter 5: Whale momentum (if specified)
                    if min_whale_momentum is not None:
                        if factors.smart_money_momentum_factor is not None:
                            if factors.smart_money_momentum_factor < min_whale_momentum:
                                logger.debug(
                                    "market_filtered_whale_momentum",
                                    market_id=market.id,
                                    momentum=factors.smart_money_momentum_factor,
                                    threshold=min_whale_momentum
                                )
                                continue
                    
                    # Market passed all filters
                    filtered_markets.append(market)
                    
                    logger.debug(
                        "market_passed_factor_filters",
                        market_id=market.id,
                        smart_money=factors.smart_money_factor,
                        crowding=factors.crowding_risk_factor,
                        divergence=factors.sentiment_divergence_factor
                    )
                    
                except Exception as e:
                    logger.warning(
                        "factor_filtering_failed",
                        market_id=market.id,
                        error=str(e)
                    )
                    continue
        
        logger.info(
            "factor_based_filtering_completed",
            original_count=len(markets),
            filtered_count=len(filtered_markets),
            removed=len(markets) - len(filtered_markets)
        )
        
        return filtered_markets
    def filter_by_factor_score(
        self,
        markets: list["Market"],
        min_score: float = 50.0,
        top_n: Optional[int] = None,
    ) -> list[tuple["Market", float]]:
        """
        Filter and rank markets by composite factor score.

        Args:
            markets: Markets to filter
            min_score: Minimum composite score threshold (0-100)
            top_n: If set, return only top N markets by score

        Returns:
            List of (market, score) tuples, sorted by score (highest first)
        """
        from polytrader.analytics.factor_service import FactorService
        from polytrader.analytics.factors import FactorCalculator

        logger.info(
            "factor_score_filtering_started",
            market_count=len(markets),
            min_score=min_score,
            top_n=top_n
        )

        market_scores = []

        # Create FactorService (handles async->sync conversion, caching, errors)
        factor_service = FactorService(
            database=self.database,
            enable_caching=True,  # Cache factor calculations
            cache_ttl_minutes=60,  # 1 hour cache
            include_phase2_factors=False,  # Basic factors only (faster: ~6 queries vs 20+)
            # Phase 2 factors (smart money, whale activity, etc.) are too slow for filtering
            # They require 15+ DB queries per market → 750+ queries for 50 markets
            # Basic factors (liquidity, volume, momentum, volatility) sufficient for filtering
        )

        # Step 1: Load outcomes for all markets (in a session)
        from polytrader.data.storage.repositories import OutcomeRepository
        market_outcomes = {}  # Map market_id -> first_outcome_id

        with self.database.session() as session:
            outcome_repo = OutcomeRepository(session)

            for market in markets:
                # Load outcomes if not available (domain model doesn't include them by default)
                try:
                    has_outcomes = hasattr(market, 'outcomes') and market.outcomes and len(market.outcomes) > 0
                except AttributeError:
                    has_outcomes = False

                if not has_outcomes:
                    # Load outcomes from database
                    db_outcomes = outcome_repo.get_by_market(market.id)
                    if db_outcomes and len(db_outcomes) > 0:
                        market_outcomes[market.id] = db_outcomes[0].id
                else:
                    # Use first outcome from loaded relationship
                    market_outcomes[market.id] = market.outcomes[0].id

        # Step 2: Calculate factors for each market (OUTSIDE session to avoid conflicts)
        for market in markets:
            try:
                # Check if we found outcomes for this market
                if market.id not in market_outcomes:
                    logger.debug(
                        "market_skipped_no_outcomes",
                        market_id=market.id,
                    )
                    market_scores.append((market, 50.0))  # Neutral score
                    continue

                outcome_id = market_outcomes[market.id]

                # Calculate factors using FactorService (handles async, caching, errors)
                # This creates its own async session - no conflict now
                factors = factor_service.get_factors_sync(
                    market=market,
                    outcome_id=outcome_id,
                    reference_date=None,  # Use current time
                )

                # Handle factor calculation failure gracefully
                if factors is None:
                    logger.debug(
                        "market_factor_calculation_failed",
                        market_id=market.id,
                    )
                    market_scores.append((market, 50.0))  # Neutral score on failure
                    continue

                # Calculate composite score (FactorService has no composite method, use FactorCalculator)
                # Need a session for this - create a new one
                with self.database.session() as session:
                    temp_calc = FactorCalculator(session)
                    score = temp_calc.calculate_composite_score(
                        factors,
                        category=market.category
                    )

                market_scores.append((market, score))

                logger.debug(
                    "market_factor_score",
                    market_id=market.id,
                    outcome_id=outcome_id,  # Track which outcome was used
                    category=market.category,
                    score=score
                )

            except Exception as e:
                    logger.warning(
                        "factor_calculation_failed",
                        market_id=market.id,
                        error=str(e)
                    )
                    # Assign neutral score on error
                    market_scores.append((market, 50.0))
        
        # Filter by minimum score
        filtered = [(m, s) for m, s in market_scores if s >= min_score]
        
        # Sort by score (descending)
        filtered.sort(key=lambda x: x[1], reverse=True)
        
        # Take top N if specified
        if top_n and len(filtered) > top_n:
            filtered = filtered[:top_n]
        
        logger.info(
            "factor_score_filtering_completed",
            original_count=len(markets),
            filtered_count=len(filtered),
            avg_score=sum(s for _, s in filtered) / len(filtered) if filtered else 0,
            min_score_used=min_score,
            top_n=top_n
        )
        
        return filtered