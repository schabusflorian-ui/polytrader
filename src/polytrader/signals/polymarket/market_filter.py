"""
Market filtering service.

Filters markets based on criteria for trading opportunities.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import text

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.core.liquidity_tiers import LiquidityTier, get_liquidity_tier
from polytrader.core.threshold_config import get_threshold_config
from polytrader.data.storage import Database, MarketRepository, get_database
from polytrader.observability import record_market_filter_rejection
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
        logger.debug(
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

            logger.debug(
                "markets_from_database",
                count=len(db_markets),
                category=category,
                limit_requested=limit * 2
            )

            filtered_markets = []
            efficiency_scores = {}  # Track efficiency scores for logging

            for db_market in db_markets:
                # If DB row has hex id (legacy), resolve to canonical numeric row via alias or skip
                if db_market.id and str(db_market.id).strip().lower().startswith("0x"):
                    canonical_id = session.execute(
                        text("SELECT canonical_market_id FROM market_aliases WHERE alias_id = :aid"),
                        {"aid": db_market.id},
                    ).scalar()
                    if canonical_id:
                        canonical_row = repo.get(canonical_id)
                        if canonical_row:
                            db_market = canonical_row
                            # Resolved row must have numeric id; skip if still hex (e.g. alias chain)
                            if db_market.id and str(db_market.id).strip().lower().startswith("0x"):
                                logger.debug(
                                    "market_skipped_hex_id_canonical_still_hex",
                                    market_id=(db_market.id[:24] + "..." if db_market.id and len(db_market.id) > 24 else db_market.id),
                                    canonical_id=canonical_id,
                                )
                                record_market_filter_rejection("hex_id_canonical_still_hex", db_market.id)
                                continue
                        else:
                            logger.debug(
                                "market_skipped_hex_id_no_canonical_row",
                                market_id=(db_market.id[:24] + "..." if db_market.id and len(db_market.id) > 24 else db_market.id),
                                canonical_id=canonical_id,
                            )
                            record_market_filter_rejection("hex_id_no_canonical_row", db_market.id)
                            continue
                    else:
                        logger.debug(
                            "market_skipped_hex_id",
                            market_id=(db_market.id[:24] + "..." if db_market.id and len(db_market.id) > 24 else db_market.id),
                        )
                        record_market_filter_rejection("hex_id", db_market.id)
                        continue

                # Final guard: never pass condition_id (hex) to domain model
                if not self._is_valid_market_id_for_domain(db_market.id):
                    logger.debug(
                        "market_skipped_id_not_numeric",
                        market_id=(db_market.id[:24] + "..." if db_market.id and len(str(db_market.id)) > 24 else db_market.id),
                    )
                    record_market_filter_rejection("id_not_numeric", db_market.id)
                    continue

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
                    logger.debug(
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
                            record_market_filter_rejection("arbitrage_dominated", market.id)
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
                            record_market_filter_rejection("too_efficient", market.id)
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
                            record_market_filter_rejection("bot_dominated", market.id)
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
                                record_market_filter_rejection("wrong_regime", market.id)
                                continue

                        # Check priority threshold
                        if min_priority is not None and efficiency_score.priority < min_priority:
                            logger.debug(
                                "market_filtered_priority",
                                market_id=market.id[:16],
                                priority=efficiency_score.priority,
                                threshold=min_priority,
                            )
                            record_market_filter_rejection("low_priority", market.id)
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
                logger.debug(
                    "efficiency_filtering_stats",
                    markets_scored=len(efficiency_scores),
                    markets_passed=len(filtered_markets),
                    avg_efficiency=round(avg_efficiency, 2),
                    avg_priority=round(avg_priority, 2),
                )

            logger.debug("market_filter_completed", filtered_count=len(filtered_markets))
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

            # Filter out markets that have already passed their end_date
            # These cannot be traded even if database still shows status="open"
            if hours_to_close < 0:
                logger.debug(
                    "market_filtered_already_closed",
                    market_id=market.id[:16] if market.id else "unknown",
                    hours_to_close=hours_to_close,
                )
                return False

            # Filter markets that are too close to closing
            if min_time_to_close_hours and hours_to_close < min_time_to_close_hours:
                return False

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

    def _is_valid_market_id_for_domain(self, id_: str | None) -> bool:
        """Return False when id is missing or hex (condition_id); domain model expects numeric id."""
        if not id_:
            return False
        return not str(id_).strip().lower().startswith("0x")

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
            condition_id=db_market.condition_id,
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
        logger.debug("arbitrage_scan_started", min_spread=str(min_spread))

        opportunities = []

        with self.database.session() as session:
            from polytrader.data.storage import MarketRepository, OutcomeRepository

            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            db_markets = market_repo.list_open(limit=limit * 2)

            for db_market in db_markets:
                if not self._is_valid_market_id_for_domain(db_market.id):
                    continue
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

        logger.debug("arbitrage_scan_completed", opportunities_found=len(opportunities))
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
                            record_market_filter_rejection("low_smart_money", market.id)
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
                            record_market_filter_rejection("high_crowding", market.id)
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
                                record_market_filter_rejection("negative_divergence", market.id)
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
                            record_market_filter_rejection("low_tier_performance", market.id)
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
                                record_market_filter_rejection("low_whale_momentum", market.id)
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
        reference_time: Optional[datetime] = None,
        use_neutral_for_missing: bool = True,
    ) -> list[tuple["Market", float]]:
        """Filter markets by pre-computed composite factor scores.

        Uses pre-computed factors from Factor Calculation Service when available.
        Markets without factors get a neutral score (50.0) by default to enable
        graceful degradation when factors are unavailable.

        Args:
            markets: Markets to filter
            min_score: Minimum composite score (0-100)
            top_n: Optional limit to top N markets
            reference_time: For backtesting - get factors as of this time
            use_neutral_for_missing: Assign neutral score (50.0) to markets without
                factors instead of excluding them (default: True for graceful degradation)

        Returns:
            List of (market, score) tuples sorted by score descending
        """
        from polytrader.data.storage.repositories import FactorRepository, CachedFactorRepository

        logger.info(
            "factor_score_filtering_started",
            market_count=len(markets),
            min_score=min_score,
            top_n=top_n,
            backtest_mode=reference_time is not None,
            use_neutral_for_missing=use_neutral_for_missing,
        )

        # Factor age thresholds (in hours)
        # - max_age: Maximum factor age to consider valid (6 hours allows service restarts)
        # - stale_warning: Age at which we log a warning (factors getting old)
        MAX_FACTOR_AGE_HOURS = 6.0
        STALE_WARNING_HOURS = 2.0
        NEUTRAL_SCORE = 50.0  # Score assigned to markets without factors

        market_scores = []
        precomputed_count = 0
        missing_count = 0
        neutral_count = 0
        stale_count = 0

        # Primary path: Query pre-computed factors
        # Markets WITHOUT factors are excluded (not assigned neutral scores)
        with self.database.session() as session:
            # Use CachedFactorRepository for live mode (batch lookups), FactorRepository for backtest
            factor_repo = CachedFactorRepository(session) if reference_time is None else FactorRepository(session)

            if reference_time is not None:
                # Backtest mode: Point-in-time lookup (per-market queries)
                for market in markets:
                    try:
                        factor_score = factor_repo.get_market_factors_at_time(
                            market_id=market.id,
                            reference_time=reference_time,
                            max_lookback_hours=24.0,
                        )
                        if factor_score is not None and factor_score.composite_score is not None:
                            score = float(factor_score.composite_score)
                            market_scores.append((market, score))
                            precomputed_count += 1
                        else:
                            # No factors available
                            missing_count += 1
                            if use_neutral_for_missing:
                                market_scores.append((market, NEUTRAL_SCORE))
                                neutral_count += 1
                                logger.debug(
                                    "market_assigned_neutral_score",
                                    market_id=market.id,
                                    score=NEUTRAL_SCORE,
                                    reason="no_backtest_factors",
                                )
                            else:
                                logger.debug(
                                    "market_excluded_no_factors",
                                    market_id=market.id,
                                    mode="backtest",
                                )
                    except Exception as e:
                        logger.warning(
                            "factor_score_retrieval_failed",
                            market_id=market.id,
                            error=str(e),
                        )
                        missing_count += 1
                        if use_neutral_for_missing:
                            market_scores.append((market, NEUTRAL_SCORE))
                            neutral_count += 1
            else:
                # Live mode: Batch lookup for all markets in one query (FAST)
                market_ids = [m.id for m in markets]
                precomputed_factors = factor_repo.get_latest_market_factors_batch(
                    market_ids=market_ids,
                    max_age_hours=MAX_FACTOR_AGE_HOURS,
                )

                # Diagnostic: log query results to identify factor coverage gaps
                if len(precomputed_factors) < len(market_ids) * 0.5:
                    # Fewer than 50% found — log details for diagnosis
                    found_ids = list(precomputed_factors.keys())[:5]
                    queried_ids = market_ids[:5]
                    # Check composite_score nullity
                    null_composite = sum(
                        1 for f in precomputed_factors.values()
                        if getattr(f, "composite_score", None) is None
                    )
                    logger.warning(
                        "factor_retrieval_gap_diagnostic",
                        queried=len(market_ids),
                        returned=len(precomputed_factors),
                        null_composite_scores=null_composite,
                        max_age_hours=MAX_FACTOR_AGE_HOURS,
                        sample_queried_ids=queried_ids,
                        sample_found_ids=found_ids,
                        cache_enabled=getattr(factor_repo, "_enabled", "N/A"),
                    )

                now = datetime.now(timezone.utc)
                for market in markets:
                    factor_score = precomputed_factors.get(market.id)

                    if factor_score is not None and factor_score.composite_score is not None:
                        # Use pre-computed score
                        score = float(factor_score.composite_score)
                        age_hours = (now - factor_score.score_date).total_seconds() / 3600

                        # Warn if factors are stale (but still usable)
                        if age_hours > STALE_WARNING_HOURS:
                            logger.warning(
                                "using_stale_factors",
                                market_id=market.id,
                                score=score,
                                age_hours=f"{age_hours:.1f}",
                                threshold_hours=STALE_WARNING_HOURS,
                            )
                            stale_count += 1
                        else:
                            logger.debug(
                                "using_fresh_factors",
                                market_id=market.id,
                                score=score,
                                age_hours=f"{age_hours:.1f}",
                            )

                        market_scores.append((market, score))
                        precomputed_count += 1
                    else:
                        # No factors available
                        missing_count += 1
                        if use_neutral_for_missing:
                            # Graceful degradation: assign neutral score
                            market_scores.append((market, NEUTRAL_SCORE))
                            neutral_count += 1
                            logger.debug(
                                "market_assigned_neutral_score",
                                market_id=market.id,
                                score=NEUTRAL_SCORE,
                                reason="no_precomputed_factors",
                            )
                        else:
                            # Strict mode: exclude markets without factors
                            logger.debug(
                                "market_excluded_no_factors",
                                market_id=market.id,
                                mode="live",
                            )

        # Filter by minimum score
        filtered = [(m, s) for m, s in market_scores if s >= min_score]

        # Sort by score descending
        filtered.sort(key=lambda x: x[1], reverse=True)

        # Limit to top N if specified
        if top_n and len(filtered) > top_n:
            filtered = filtered[:top_n]

        # Calculate average score for logging
        avg_score = sum(s for _, s in market_scores) / len(market_scores) if market_scores else 0

        logger.info(
            "factor_score_filtering_completed",
            original_count=len(markets),
            filtered_count=len(filtered),
            avg_score=f"{avg_score:.2f}" if avg_score else "N/A",
            min_score_used=min_score,
            top_n=top_n,
            with_factors=precomputed_count,
            missing_factors=missing_count,
            neutral_assigned=neutral_count,
            stale_factors=stale_count,
        )

        # Warn if many markets are missing factors (using neutral scores)
        if neutral_count > 0:
            neutral_pct = neutral_count / len(markets) * 100
            if neutral_pct > 30:
                logger.warning(
                    "many_markets_using_neutral_scores",
                    neutral_count=neutral_count,
                    total=len(markets),
                    neutral_pct=f"{neutral_pct:.1f}%",
                    hint="FactorCalculationService may need to run longer to populate factors",
                )

        # Warn if many markets are missing factors entirely (strict mode)
        if missing_count > 0 and precomputed_count > 0 and not use_neutral_for_missing:
            missing_pct = missing_count / len(markets) * 100
            if missing_pct > 50:
                logger.warning(
                    "many_markets_missing_factors",
                    missing_count=missing_count,
                    total=len(markets),
                    missing_pct=f"{missing_pct:.1f}%",
                    hint="Check if FactorCalculationService is running",
                )

        if len(filtered) == 0:
            logger.warning(
                "no_markets_passed_factor_filter",
                original_count=len(markets),
                min_score=min_score,
            )

        return filtered

    def _compute_basic_factor_score(self, market: "Market") -> float:
        """Compute basic factor score on-demand when pre-computed unavailable.

        Uses simplified calculation with only basic factors (no Phase 2).
        This is a fallback mechanism - pre-computed factors should be used
        in normal operation.

        Args:
            market: Market to score

        Returns:
            Composite score 0-100
        """
        try:
            # Load outcomes if needed
            from polytrader.data.storage.repositories import OutcomeRepository

            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                db_outcomes = outcome_repo.get_by_market(market.id)

                if not db_outcomes or len(db_outcomes) == 0:
                    return 50.0  # Neutral score

                outcome_id = db_outcomes[0].id

            # Use FactorService with Phase 2 disabled (fast)
            from polytrader.analytics.factor_service import FactorService

            factor_service = FactorService(
                database=self.database,
                enable_caching=True,
                cache_ttl_minutes=60,
                include_phase2_factors=False,  # Basic factors only
            )

            factors = factor_service.get_factors_sync(
                market=market,
                outcome_id=outcome_id,
                reference_date=None,
            )

            if factors is None:
                return 50.0

            # Simple composite from basic factors
            # Weights based on factor_analysis.yaml global config
            score = (
                (factors.momentum_factor or 0) * 0.635 +
                (factors.liquidity_factor or 0) * 0.220 +
                (factors.volume_factor or 0) * 0.145
            ) * 100

            # Clamp to 0-100
            score = max(0.0, min(100.0, score))

            logger.debug(
                "computed_basic_factor_score",
                market_id=market.id,
                score=score,
                momentum=factors.momentum_factor,
                liquidity=factors.liquidity_factor,
                volume=factors.volume_factor,
            )

            return score

        except Exception as e:
            logger.warning(
                "basic_factor_computation_failed",
                market_id=market.id,
                error=str(e),
            )
            return 50.0  # Neutral score on error

    def find_statistical_arbitrage_markets(
        self,
        min_deviation: Decimal = Decimal("0.003"),  # 0.3% minimum deviation
        limit: int = 20,
    ) -> list[tuple[Market, Decimal]]:
        """Find markets with statistical arbitrage opportunities.

        Statistical arbitrage exists when outcome prices don't sum to 1.0,
        indicating market inefficiency that can be exploited.

        Args:
            min_deviation: Minimum deviation from 1.0 to consider (default 0.3%).
            limit: Maximum number of markets to return.

        Returns:
            List of (market, deviation) tuples sorted by deviation (highest first).
        """
        logger.info(
            "statistical_arbitrage_scan_started",
            min_deviation=str(min_deviation),
            limit=limit,
        )

        opportunities = []

        with self.database.session() as session:
            from polytrader.data.storage.models import MarketModel, OutcomeModel
            from sqlalchemy import func

            # Query to find markets where outcome prices don't sum to 1.0
            # Subquery: sum prices by market
            price_sum_subquery = (
                session.query(
                    OutcomeModel.market_id,
                    func.sum(OutcomeModel.price).label("total_price"),
                    func.count(OutcomeModel.id).label("outcome_count"),
                )
                .filter(OutcomeModel.price > 0)
                .group_by(OutcomeModel.market_id)
                .having(func.count(OutcomeModel.id) >= 2)
                .subquery()
            )

            # Exclude decided markets: require at least one outcome in tradeable range
            min_tradeable = 0.005
            max_tradeable = 0.995
            if self.threshold_config:
                min_tradeable = float(self.threshold_config.get_market_filter("min_tradeable_outcome_price") or min_tradeable)
                max_tradeable = float(self.threshold_config.get_market_filter("max_tradeable_outcome_price") or max_tradeable)

            tradeable_market_ids = (
                session.query(OutcomeModel.market_id)
                .filter(OutcomeModel.price > min_tradeable)
                .filter(OutcomeModel.price < max_tradeable)
                .distinct()
                .subquery()
            )

            # Join with markets and filter by deviation
            results = (
                session.query(
                    MarketModel,
                    price_sum_subquery.c.total_price,
                )
                .join(
                    price_sum_subquery,
                    MarketModel.id == price_sum_subquery.c.market_id,
                )
                .filter(MarketModel.status == "open")
                .filter(
                    (MarketModel.end_date.is_(None)) | (MarketModel.end_date > func.now())
                )
                .filter(MarketModel.id.in_(session.query(tradeable_market_ids.c.market_id)))
                .filter(
                    func.abs(price_sum_subquery.c.total_price - 1.0) >= float(min_deviation)
                )
                .order_by(
                    func.abs(price_sum_subquery.c.total_price - 1.0).desc()
                )
                .limit(limit)
                .all()
            )

            for db_market, total_price in results:
                if not self._is_valid_market_id_for_domain(db_market.id):
                    continue
                market = self._db_to_domain(db_market)
                deviation = abs(Decimal(str(total_price)) - Decimal("1.0"))
                opportunities.append((market, deviation))

        logger.info(
            "statistical_arbitrage_scan_completed",
            opportunities_found=len(opportunities),
        )

        return opportunities

    def filter_near_resolved_markets(
        self,
        markets: list[Market],
    ) -> list[Market]:
        """Remove markets where ALL outcomes are at extreme prices (effectively decided).

        A market is considered "near-resolved" when no outcome price falls within
        the tradeable range [min_price, max_price]. These markets have known outcomes
        awaiting formal resolution — no strategy can extract edge from them.

        Uses conservative thresholds (default 0.005/0.995) to preserve the operating
        range of tail-risk strategies (0.01-0.12) and extreme-price strategies.

        Args:
            markets: List of markets to filter.

        Returns:
            Filtered list with near-resolved markets removed.
        """
        if not markets:
            return []

        # Load thresholds from config
        # Tightened from 0.005/0.995 — markets outside 0.02-0.98 are effectively
        # decided and generate garbage signals from stale OHLCV moving averages
        min_price = 0.02
        max_price = 0.98
        if self.threshold_config:
            min_price = float(self.threshold_config.get_market_filter("min_tradeable_outcome_price") or min_price)
            max_price = float(self.threshold_config.get_market_filter("max_tradeable_outcome_price") or max_price)

        market_ids = [m.id for m in markets]

        # Extract outcome prices inside session scope to avoid DetachedInstanceError.
        # ORM objects cannot be accessed after the session closes (bhk3).
        prices_by_market: dict[str, list[float]] = {}
        with self.database.session() as session:
            from polytrader.data.storage import OutcomeRepository

            outcome_repo = OutcomeRepository(session)
            outcomes_by_market = outcome_repo.get_by_markets_batch(market_ids)
            for mid, outcomes in outcomes_by_market.items():
                prices_by_market[mid] = [
                    float(o.price) for o in outcomes if o.price is not None
                ]

        kept = []
        removed_count = 0
        for market in markets:
            prices = prices_by_market.get(market.id, [])

            # Fail open: keep markets with no outcomes in DB
            if not prices:
                kept.append(market)
                continue

            # Keep if ANY outcome is in tradeable range
            has_tradeable = any(
                min_price <= p <= max_price
                for p in prices
            )

            if has_tradeable:
                kept.append(market)
            else:
                removed_count += 1
                record_market_filter_rejection("near_resolved", market.id)

        if removed_count > 0:
            logger.info(
                "near_resolved_filter_applied",
                total=len(markets),
                removed=removed_count,
                kept=len(kept),
                min_price=min_price,
                max_price=max_price,
            )

        return kept