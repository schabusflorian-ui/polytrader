"""
High-performance signal generation engine.

Processes multiple markets and strategies in parallel for high throughput.
"""

from __future__ import annotations

import asyncio
import inspect
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Optional

from polytrader.core.logging import get_logger, sampled_debug, sampled_warning
from polytrader.core.latency_tracker import get_latency_tracker
from polytrader.core.models_polymarket import Market, Outcome, OrderbookSnapshot
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData, OHLCVConfig
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)

# M-042: Intelligence enrichment success/failure counts for diagnostics and alerting
_intelligence_enrichment_success_count = 0
_intelligence_enrichment_failure_count = 0


def get_intelligence_enrichment_stats() -> dict[str, int]:
    """Return current intelligence enrichment success and failure counts (M-042)."""
    return {
        "success_count": _intelligence_enrichment_success_count,
        "failure_count": _intelligence_enrichment_failure_count,
    }


def _increment_intelligence_enrichment_success() -> None:
    global _intelligence_enrichment_success_count
    _intelligence_enrichment_success_count += 1


def _increment_intelligence_enrichment_failure() -> None:
    global _intelligence_enrichment_failure_count
    _intelligence_enrichment_failure_count += 1


def reset_intelligence_enrichment_stats() -> None:
    """Reset enrichment counters (for testing only)."""
    global _intelligence_enrichment_success_count, _intelligence_enrichment_failure_count
    _intelligence_enrichment_success_count = 0
    _intelligence_enrichment_failure_count = 0


class SignalEngine:
    """High-performance signal generation engine.
    
    This engine processes multiple markets and strategies in parallel
    to achieve high throughput (100+ markets/second).
    
    Performance optimizations:
    - Parallel execution of strategies
    - Caching of market data
    - Batch database queries
    - Lazy loading of data
    - Connection pooling
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        max_workers: int = 10,
        enable_caching: bool = True,
        cache_ttl_seconds: int = 300,  # Increased from 60s to 5min for better hit rate
        persist_results: bool = True,
        ohlcv_config: Optional[OHLCVConfig] = None,
        load_all_outcomes: bool = True,
        orderbook_history_limit: int = 10,
        factor_service: Optional["FactorService"] = None,
    ):
        """Initialize signal engine.
        
        Args:
            database: Database instance.
            max_workers: Maximum number of parallel workers.
            enable_caching: Enable market data caching.
            cache_ttl_seconds: Cache TTL in seconds.
            persist_results: Whether to persist strategy results to database.
            ohlcv_config: Configuration for OHLCV data loading.
            load_all_outcomes: Whether to load all outcomes (enables cross-outcome analysis).
            orderbook_history_limit: Number of historical orderbook snapshots to load.
            factor_service: Optional FactorService for enriching context with factor scores.
        """
        self.database = database or get_database()
        self.max_workers = max_workers
        self.enable_caching = enable_caching
        self.cache_ttl_seconds = cache_ttl_seconds
        self.persist_results = persist_results
        self.ohlcv_config = ohlcv_config or OHLCVConfig()
        self.load_all_outcomes = load_all_outcomes
        self.orderbook_history_limit = orderbook_history_limit
        self.factor_service = factor_service
        self.enable_factors = True  # Set False to skip factor DB queries in _enrich_context
        self.enable_intelligence = True  # Set False to skip intelligence DB queries
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        # Use cache abstraction layer
        if enable_caching:
            from polytrader.core.cache import get_cache
            self._cache = get_cache()
        else:
            self._cache = None
        self._pending_results: list[StrategyResult] = []  # Batch results for scaling
        self.latency_tracker = get_latency_tracker()  # Latency tracking

    async def generate_signals(
        self,
        markets: list[Market],
        strategies: list[BaseStrategy],
        context: StrategyContext,
    ) -> list[StrategyResult]:
        """Generate signals in parallel for multiple markets/strategies.
        
        OPTIMIZED: Uses batch data loading to reduce database queries.
        
        Args:
            markets: List of markets to analyze.
            strategies: List of strategies to run.
            context: Strategy context.
        
        Returns:
            List of strategy results.
        """
        # Intentional: this block covers full signal generation (batch load + parallel
        # execution + persist) for accurate latency; do not narrow the scope.
        with self.latency_tracker.measure("signal_generation"):
            logger.info(
                "signal_generation_started",
                market_count=len(markets),
                strategy_count=len(strategies),
            )
            
            # OPTIMIZATION: Batch load all market data upfront (1 query vs N queries)
            start_batch_load = time.time()
            market_data_cache = self._batch_load_market_data(markets)
            batch_load_ms = (time.time() - start_batch_load) * 1000
            
            logger.info(
                "batch_market_data_loaded",
                market_count=len(markets),
                markets_with_data=len(market_data_cache),
                latency_ms=batch_load_ms
            )
            
            # Create tasks for parallel execution
            tasks = []
            for market in markets:
                for strategy in strategies:
                    # Use pre-loaded market data
                    market_data = market_data_cache.get(market.id)
                    if market_data:
                        task = self._generate_signal_with_data_async(
                            market, strategy, context, market_data
                        )
                        tasks.append(task)

            # Execute with concurrency limit to prevent connection pool exhaustion
            # Phase 3: Batch execution (max 10 concurrent tasks at once)
            # Rationale: 50+ concurrent tasks (10 markets × 5 strategies) with 250-500 DB queries
            # overwhelm the connection pool (15 connections). Batching prevents cascade failures.
            MAX_CONCURRENT_TASKS = 10
            results = []
            for i in range(0, len(tasks), MAX_CONCURRENT_TASKS):
                batch = tasks[i:i + MAX_CONCURRENT_TASKS]
                batch_results = await asyncio.gather(*batch, return_exceptions=True)
                results.extend(batch_results)
            
            # Filter out exceptions and log them
            valid_results = []
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    logger.error(
                        "signal_generation_failed",
                        error=str(result),
                        index=i,
                    )
                else:
                    valid_results.append(result)
            
            logger.info(
                "signal_generation_completed",
                total_results=len(valid_results),
                failed=len(results) - len(valid_results),
            )
            
            # Record metrics
            total_signals = sum(len(r.signals) for r in valid_results if r.signals)
            self._record_signal_metrics(len(markets), len(strategies), total_signals, len(valid_results))
            
            # Persist results and signals to database
            if self.persist_results and valid_results:
                self._persist_results(valid_results)
                # CRITICAL FIX: Also persist individual signals
                self._persist_signals(valid_results)
            
            return valid_results

    def generate_signals_sync(
        self,
        markets: list[Market],
        strategies: list[BaseStrategy],
        context: StrategyContext,
        market_data_override: Optional[dict[str, MarketData]] = None,
        factor_cache: Optional[dict[str, Any]] = None,
    ) -> list[StrategyResult]:
        """Synchronous version for backtesting.

        Args:
            markets: List of markets to analyze.
            strategies: List of strategies to run.
            context: Strategy context.
            market_data_override: Optional dict of {market_id: MarketData} for backtesting.
                When provided, this point-in-time data is used instead of loading from DB.
                CRITICAL for backtest correctness - prevents look-ahead bias.
            factor_cache: Optional dict of {market_id: MarketFactorScoreModel} for pre-loaded factors.
                When provided, skips per-market DB queries in _enrich_context.

        Returns:
            List of strategy results.
        """
        # Track latency
        with self.latency_tracker.measure("signal_generation_sync"):
            # Only log INFO for actual batches (>1 market), otherwise DEBUG
            if len(markets) > 1:
                logger.info(
                    "signal_generation_batch_started",
                    market_count=len(markets),
                    strategy_count=len(strategies),
                )
            else:
                logger.debug(
                    "signal_generation_single_market",
                    market_count=len(markets),
                    strategy_count=len(strategies),
                )

            results = []

            # Get market_data override for this market (if provided)
            override_data_for_market = None

            for market in markets:
                # Extract override for this specific market (backtest provides point-in-time data)
                if market_data_override and market.id in market_data_override:
                    override_data_for_market = market_data_override[market.id]
                else:
                    override_data_for_market = None

                # Extract factor override for this market
                factor_override = factor_cache.get(market.id) if factor_cache else None

                with self.latency_tracker.measure_component("market_analysis", metadata={"market_id": market.id}):
                    for strategy in strategies:
                        try:
                            with self.latency_tracker.measure_component("strategy_analysis", metadata={"strategy": strategy.name}):
                                result = self._generate_signal_sync(
                                    market,
                                    strategy,
                                    context,
                                    market_data_override=override_data_for_market,
                                    factor_override=factor_override,
                                )
                                if result:
                                    results.append(result)
                        except Exception as e:
                            logger.error(
                                "signal_generation_failed",
                                market_id=market.id,
                                strategy_name=strategy.name,
                                error=str(e),
                            )
        
            # Only log INFO for actual batches (>1 market), otherwise DEBUG
            total_signals = sum(len(r.signals) for r in results if r.signals)
            if len(markets) > 1:
                logger.info(
                    "signal_generation_batch_completed",
                    market_count=len(markets),
                    total_results=len(results),
                    total_signals=total_signals,
                )
            else:
                logger.debug(
                    "signal_generation_completed",
                    total_results=len(results),
                )
            
            # Record metrics (total_signals already calculated above)
            self._record_signal_metrics(len(markets), len(strategies), total_signals, len(results))
            
            # Persist results to database (batch operation for scaling)
            if self.persist_results and results:
                self._persist_results(results)
                # CRITICAL FIX: Also persist individual signals
                self._persist_signals(results)
                # Flush any remaining pending results (< 50) so tail is never dropped (root cause fix)
                self.flush_results()

            return results

    async def _generate_signal_async(
        self,
        market: Market,
        strategy: BaseStrategy,
        context: StrategyContext,
    ) -> Optional[StrategyResult]:
        """Generate signal asynchronously.
        
        Args:
            market: Market to analyze.
            strategy: Strategy to run.
            context: Strategy context.
        
        Returns:
            Strategy result or None if failed.
        """
        # Run in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            self._executor,
            self._generate_signal_sync,
            market,
            strategy,
            context,
        )
        return result

    def _generate_signal_sync(
        self,
        market: Market,
        strategy: BaseStrategy,
        context: StrategyContext,
        market_data_override: Optional[MarketData] = None,
        factor_override: Optional[Any] = None,
    ) -> Optional[StrategyResult]:
        """Generate signal synchronously.

        Args:
            market: Market to analyze.
            strategy: Strategy to run.
            context: Strategy context.
            market_data_override: Optional point-in-time MarketData for backtesting.
                When provided, this data is used instead of loading from DB (prevents look-ahead bias).
            factor_override: Optional pre-loaded MarketFactorScoreModel.
                When provided, skips per-market DB query in _enrich_context.

        Returns:
            Strategy result or None if failed.
        """
        start_time = time.time()

        try:
            # Use override (backtest) or load from DB (live)
            if market_data_override is not None:
                market_data = market_data_override
                # High-frequency log - sample at 1%
                sampled_debug(
                    logger,
                    "using_backtest_market_data_override",
                    market_id=market.id,
                )
            else:
                # Get or load market data from DB (latency tracked by caller)
                market_data = self._get_market_data(market)

            # Centralized market guard — skip untradeable markets before strategy analysis
            # Pass context.current_time as reference for staleness checks (backtest mode
            # uses simulated time; live mode uses wall-clock time via default).
            skip_reason = self._should_skip_market(
                market, market_data,
                reference_time=getattr(context, "current_time", None),
            )
            if skip_reason:
                sampled_debug(
                    logger,
                    "market_skipped_by_guard",
                    market_id=market.id,
                    strategy=strategy.name,
                    reason=skip_reason,
                )
                return StrategyResult.no_signal(skip_reason, strategy_name=strategy.name)

            # Enrich context with factor scores if available
            enriched_context = self._enrich_context(market, market_data, context, factor_override=factor_override)

            # Generate signal (latency tracked by caller)
            result = strategy.analyze(market, market_data, enriched_context)

            # Calculate latency
            latency_ms = (time.time() - start_time) * 1000
            result.execution_latency_ms = latency_ms

            # Per-strategy signal generation latency
            if latency_ms > 2000:
                sampled_warning(
                    logger,
                    "signal_gen_slow",
                    strategy=strategy.name,
                    market_id=market.id,
                    latency_ms=f"{latency_ms:.1f}",
                )
            else:
                sampled_debug(
                    logger,
                    "signal_gen_latency",
                    strategy=strategy.name,
                    market_id=market.id,
                    latency_ms=f"{latency_ms:.1f}",
                    has_signal=bool(result and result.signals),
                )

            # AGENT ATTRIBUTION: Tag signals with agent_name for performance tracking
            self._add_agent_attribution(result)

            return result

        except Exception as e:
            logger.error(
                "signal_generation_error",
                market_id=market.id,
                strategy_name=strategy.name,
                error=str(e),
            )
            return None

    async def _generate_signal_with_data_async(
        self,
        market: Market,
        strategy: BaseStrategy,
        context: StrategyContext,
        market_data: MarketData,
    ) -> Optional[StrategyResult]:
        """Generate signal with pre-loaded data (OPTIMIZED for batch processing).
        
        Args:
            market: Market to analyze.
            strategy: Strategy to run.
            context: Strategy context.
            market_data: Pre-loaded market data.
        
        Returns:
            Strategy result or None if failed.
        """
        # Run in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            self._executor,
            self._generate_signal_with_data_sync,
            market,
            strategy,
            context,
            market_data,
        )
        return result
    
    def _generate_signal_with_data_sync(
        self,
        market: Market,
        strategy: BaseStrategy,
        context: StrategyContext,
        market_data: MarketData,
    ) -> Optional[StrategyResult]:
        """Generate signal with pre-loaded data (sync version).
        
        Args:
            market: Market to analyze.
            strategy: Strategy to run.
            context: Strategy context.
            market_data: Pre-loaded market data.
        
        Returns:
            Strategy result or None if failed.
        """
        start_time = time.time()

        try:
            # Centralized market guard — skip untradeable markets before strategy analysis
            skip_reason = self._should_skip_market(
                market, market_data,
                reference_time=getattr(context, "current_time", None),
            )
            if skip_reason:
                sampled_debug(
                    logger,
                    "market_skipped_by_guard",
                    market_id=market.id,
                    strategy=strategy.name,
                    reason=skip_reason,
                )
                return StrategyResult.no_signal(skip_reason, strategy_name=strategy.name)

            # Enrich context with factor scores if available
            enriched_context = self._enrich_context(market, market_data, context)

            # Generate signal
            result = strategy.analyze(market, market_data, enriched_context)

            # Calculate latency
            latency_ms = (time.time() - start_time) * 1000
            result.execution_latency_ms = latency_ms

            # Per-strategy signal generation latency
            if latency_ms > 2000:
                sampled_warning(
                    logger,
                    "signal_gen_slow",
                    strategy=strategy.name,
                    market_id=market.id,
                    latency_ms=f"{latency_ms:.1f}",
                )
            else:
                sampled_debug(
                    logger,
                    "signal_gen_latency",
                    strategy=strategy.name,
                    market_id=market.id,
                    latency_ms=f"{latency_ms:.1f}",
                    has_signal=bool(result and result.signals),
                )

            # AGENT ATTRIBUTION: Tag signals with agent_name for performance tracking
            self._add_agent_attribution(result)

            return result

        except Exception as e:
            logger.error(
                "signal_generation_error",
                market_id=market.id,
                strategy_name=strategy.name,
                error=str(e),
            )
            return None

    def _should_skip_market(
        self,
        market: Market,
        market_data: MarketData,
        reference_time: Optional[datetime] = None,
    ) -> Optional[str]:
        """Check if market should be skipped by ALL strategies.

        Centralized guard that prevents strategies from generating signals
        for markets that cannot produce valid trades (resolved, near-resolved,
        zero liquidity, stale data). This protects all 49 strategies without
        requiring per-strategy patches.

        In backtest mode (reference_time is set), these guards are skipped
        because all DB fields (status, liquidity, outcome.price) reflect
        CURRENT state, not point-in-time historical state. The backtest engine
        handles market activity via its own bar_ts_index and resolution logic.

        Args:
            market: Market to check.
            market_data: Market data.
            reference_time: Simulated time in backtest mode. When set, guards
                that rely on current DB state are skipped. None = live trading.

        Returns:
            Skip reason string, or None if market is tradeable.
        """
        # In backtest mode, skip all guards — DB fields reflect current state,
        # not point-in-time. The backtest engine handles market lifecycle itself.
        if reference_time is not None:
            return None

        # === Live trading guards below ===

        # 1. Resolved market — no edge possible
        if market.is_resolved():
            return "market_resolved"

        # 2. All outcomes at extreme prices — effectively decided, awaiting formal close
        if market_data.all_outcomes:
            all_extreme = all(
                o.price is not None and (float(o.price) < 0.02 or float(o.price) > 0.98)
                for o in market_data.all_outcomes
            )
            if all_extreme:
                return "all_outcomes_extreme"

        # 3. Open market with zero liquidity — likely resolved but status stale
        if market.is_open() and market.liquidity is not None and float(market.liquidity) == 0:
            return "zero_liquidity_open_market"

        # 4. OHLCV data too stale (>24h old) — features/fair values will be wrong
        if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
            latest_ts = market_data.ohlcv.index.max()
            if hasattr(latest_ts, "to_pydatetime"):
                latest_dt = latest_ts.to_pydatetime()
                now = datetime.now(timezone.utc)
                if latest_dt.tzinfo is None:
                    latest_dt = latest_dt.replace(tzinfo=timezone.utc)
                age_hours = (now - latest_dt).total_seconds() / 3600
                if age_hours > 24:
                    return "ohlcv_stale"

        return None  # Market is tradeable

    def _enrich_context(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
        factor_override: Optional[Any] = None,
    ) -> StrategyContext:
        """Enrich strategy context with pre-computed factor scores and intelligence.

        Uses pre-computed factors from Factor Calculation Service for performance.
        Also enriches with market intelligence from Intelligence Service.

        Args:
            market: Market being analyzed.
            market_data: Market data.
            context: Base strategy context.
            factor_override: Optional pre-loaded MarketFactorScoreModel.
                When provided, skips per-market DB query (FAST).

        Returns:
            Enriched context with factor_scores and market_intelligence populated.
        """
        # Initialize enriched_context with the original context
        enriched_context = context

        try:
            from polytrader.analytics.factors.factor_calculator import MarketFactors

            # Use pre-loaded factor if available, otherwise query DB.
            # CRITICAL: Extract all ORM attributes inside session scope to avoid
            # "Instance <MarketFactorScoreModel> is not bound to a Session" (factor_enrichment_failed).
            factor_scores: Optional[MarketFactors] = None
            factor_score_date: Optional[datetime] = None

            if factor_override is not None:
                # Caller may pass MarketFactors (DTO) or ORM; use getattr so both work (avoids factor_enrichment_failed).
                _m = factor_override
                try:
                    _pol = getattr(_m, "is_politics", None) or getattr(_m, "category_politics", None) or 0.0
                    _crypto = getattr(_m, "is_crypto", None) or getattr(_m, "category_crypto", None) or 0.0
                    _sports = getattr(_m, "is_sports", None) or getattr(_m, "category_sports", None) or 0.0
                    _score_date = getattr(_m, "score_date", None) or getattr(_m, "computed_at", None)
                    # Ensure computed_at is timezone-aware
                    if _score_date is not None and getattr(_score_date, "tzinfo", None) is None:
                        _score_date = _score_date.replace(tzinfo=timezone.utc)
                    factor_scores = MarketFactors(
                        market_id=market.id,
                        liquidity_factor=getattr(_m, "liquidity_factor", None),
                        volume_factor=getattr(_m, "volume_factor", None),
                        momentum_factor=getattr(_m, "momentum_factor", None),
                        volatility_factor=getattr(_m, "volatility_factor", None),
                        time_to_close_factor=getattr(_m, "time_to_close_factor", None),
                        liquidity_percentile=getattr(_m, "liquidity_percentile", None),
                        volume_percentile=getattr(_m, "volume_percentile", None),
                        momentum_percentile=getattr(_m, "momentum_percentile", None),
                        volatility_percentile=getattr(_m, "volatility_percentile", None),
                        is_politics=float(_pol) if _pol is not None else 0.0,
                        is_crypto=float(_crypto) if _crypto is not None else 0.0,
                        is_sports=float(_sports) if _sports is not None else 0.0,
                        composite_score=getattr(_m, "composite_score", None),
                        smart_money_factor=getattr(_m, "smart_money_factor", None),
                        whale_activity_factor=getattr(_m, "whale_activity_factor", None),
                        market_profitability_factor=getattr(_m, "market_profitability_factor", None),
                        quality_factor=getattr(_m, "quality_factor", None),
                        manipulation_risk_factor=getattr(_m, "manipulation_risk_factor", None),
                        flow_imbalance_factor=getattr(_m, "flow_imbalance_factor", None),
                        orderbook_pressure_factor=getattr(_m, "orderbook_pressure_factor", None),
                        sentiment_divergence_factor=getattr(_m, "sentiment_divergence_factor", None),
                        crowding_risk_factor=getattr(_m, "crowding_risk_factor", None),
                        smart_money_momentum_factor=getattr(_m, "smart_money_momentum_factor", None),
                        tier_performance_factor=getattr(_m, "tier_performance_factor", None),
                        computed_at=_score_date,
                    )
                    factor_score_date = _score_date
                except Exception:
                    # Missing attr or detached ORM: fall back to DB query.
                    factor_scores = None
                    factor_score_date = None
            if factor_scores is None and self.enable_factors:
                # Fallback: Query DB (with Redis cache) and extract inside session.
                from polytrader.data.storage.repositories import CachedFactorRepository
                with self.database.session() as session:
                    factor_repo = CachedFactorRepository(session)
                    factor_score_model = factor_repo.get_latest_market_factors(
                        market_id=market.id,
                        max_age_hours=2.0,
                    )
                    if factor_score_model is not None:
                        _m = factor_score_model
                        _db_score_date = getattr(_m, "score_date", None)
                        # Ensure computed_at is timezone-aware
                        if _db_score_date is not None and getattr(_db_score_date, "tzinfo", None) is None:
                            _db_score_date = _db_score_date.replace(tzinfo=timezone.utc)
                        factor_scores = MarketFactors(
                            market_id=market.id,
                            liquidity_factor=_m.liquidity_factor,
                            volume_factor=_m.volume_factor,
                            momentum_factor=_m.momentum_factor,
                            volatility_factor=_m.volatility_factor,
                            time_to_close_factor=_m.time_to_close_factor,
                            liquidity_percentile=_m.liquidity_percentile,
                            volume_percentile=_m.volume_percentile,
                            momentum_percentile=_m.momentum_percentile,
                            volatility_percentile=_m.volatility_percentile,
                            is_politics=_m.category_politics or 0.0,
                            is_crypto=_m.category_crypto or 0.0,
                            is_sports=_m.category_sports or 0.0,
                            composite_score=_m.composite_score,
                            smart_money_factor=_m.smart_money_factor,
                            whale_activity_factor=_m.whale_activity_factor,
                            market_profitability_factor=_m.market_profitability_factor,
                            quality_factor=_m.quality_factor,
                            manipulation_risk_factor=_m.manipulation_risk_factor,
                            flow_imbalance_factor=_m.flow_imbalance_factor,
                            orderbook_pressure_factor=_m.orderbook_pressure_factor,
                            sentiment_divergence_factor=_m.sentiment_divergence_factor,
                            crowding_risk_factor=_m.crowding_risk_factor,
                            smart_money_momentum_factor=_m.smart_money_momentum_factor,
                            tier_performance_factor=_m.tier_performance_factor,
                            computed_at=_db_score_date,
                        )
                        factor_score_date = _db_score_date

            if factor_scores is not None:
                    from dataclasses import replace
                    enriched_context = replace(context, factor_scores=factor_scores)

                    # Use simulation time (backtest) or wall-clock time (live)
                    _now = context.current_time or datetime.now(timezone.utc)
                    if getattr(_now, "tzinfo", None) is None:
                        _now = _now.replace(tzinfo=timezone.utc)
                    _fd = factor_score_date
                    if _fd and getattr(_fd, "tzinfo", None) is None:
                        _fd = _fd.replace(tzinfo=timezone.utc)
                    age_minutes = ((_now - _fd).total_seconds() / 60.0) if _fd else 0.0

                    # Staleness circuit breaker: warn and null out stale factors
                    # so strategies that depend on factors will skip this market
                    _max_age = getattr(context, "max_factor_age_minutes", 30.0)
                    if age_minutes > _max_age:
                        logger.warning(
                            "factor_staleness_circuit_breaker",
                            market_id=market.id,
                            age_minutes=round(age_minutes, 1),
                            max_age_minutes=_max_age,
                            action="nullifying_stale_factors",
                        )
                        # Null out factors -- strategies will get no_signal for this market
                        enriched_context = replace(context, factor_scores=None)
                    else:
                        # Use sampled logging to reduce volume (1% sample rate)
                        sampled_debug(
                            logger,
                            "context_enriched_with_precomputed_factors",
                            market_id=market.id,
                            age_minutes=age_minutes,
                            liquidity=factor_scores.liquidity_factor,
                            momentum=factor_scores.momentum_factor,
                        )
                    # Don't return early - continue to intelligence enrichment below

            # NOTE: On-demand factor calculation disabled for performance.
            # If precomputed factors aren't available, continue without them.
            # Strategies that need factors will return no_signal.
            # This prevents 30-second blocking per market.
            sampled_debug(
                logger,
                "no_precomputed_factors_continuing_without",
                market_id=market.id,
            )

        except Exception as e:
            logger.warning(
                "factor_enrichment_failed",
                market_id=market.id,
                error=str(e),
            )

        # Enrich with market intelligence from Intelligence Service
        if self.enable_intelligence:
            try:
                from polytrader.data.intelligence import get_intelligence_api

                intel_api = get_intelligence_api()
                intelligence = intel_api.get_market_intelligence(market.id)

                if intelligence:
                    from dataclasses import replace

                    enriched_context = replace(
                        enriched_context,
                        market_intelligence=intelligence,
                    )
                    # Also populate market_data.intelligence for strategies that check there
                    market_data.intelligence = intelligence
                    _increment_intelligence_enrichment_success()

                    sampled_debug(
                        logger,
                        "context_enriched_with_intelligence",
                        market_id=market.id,
                        quality_score=intelligence.quality_score,
                    )
            except Exception as e:
                _increment_intelligence_enrichment_failure()
                logger.warning(
                    "intelligence_enrichment_failed",
                    market_id=market.id,
                    error=str(e),
                )

        # Copy factor_scores to market_data.factors for backward compatibility
        # (Some strategies check market_data.factors instead of context.factor_scores)
        if enriched_context.factor_scores:
            market_data.factors = enriched_context.factor_scores

        return enriched_context

    def _batch_load_market_data(self, markets: list[Market]) -> dict[str, MarketData]:
        """Batch load market data for multiple markets (OPTIMIZED).

        This method loads data for ALL markets in 3 queries instead of 3N queries.
        Sessions are internal to the loader; callers must not catch exceptions from
        this method and then perform further DB work in the same session (would risk
        reusing an aborted transaction).

        Args:
            markets: List of markets to load data for.

        Returns:
            Dict mapping market_id → MarketData.
        """
        # Try to load from cache first
        result = {}
        uncached_markets = []
        
        for market in markets:
            if self.enable_caching and self._cache:
                cache_key = f"market_data:{market.id}"
                cached_data = self._cache.get(cache_key)
                if cached_data is not None:
                    result[market.id] = cached_data
                    continue
            
            uncached_markets.append(market)
        
        if not uncached_markets:
            logger.debug("all_markets_cached", count=len(markets))
            return result
        
        logger.debug(
            "batch_loading_uncached_markets",
            total=len(markets),
            cached=len(result),
            to_load=len(uncached_markets)
        )
        
        # Use batch loader for uncached markets
        from polytrader.signals.polymarket.batch_market_loader import BatchMarketDataLoader
        
        loader = BatchMarketDataLoader(self.database, self.ohlcv_config)
        uncached_data = loader.load_batch(uncached_markets, load_indicators=True)
        
        # Cache the newly loaded data
        for market_id, market_data in uncached_data.items():
            if self.enable_caching and self._cache:
                cache_key = f"market_data:{market_id}"
                self._cache.set(cache_key, market_data, ttl=self.cache_ttl_seconds)
            
            result[market_id] = market_data
        
        return result
    
    def _get_market_data(self, market: Market) -> MarketData:
        """Get or load market data (LEGACY - use _batch_load_market_data for better performance).
        
        Args:
            market: Market to get data for.
        
        Returns:
            Market data.
        """
        # Check cache using abstraction layer
        if self.enable_caching and self._cache:
            cache_key = f"market_data:{market.id}"
            cached_data = self._cache.get(cache_key)
            if cached_data is not None:
                return cached_data

        # Load data from database
        market_data = self._load_market_data(market)

        # Update cache using abstraction layer
        if self.enable_caching and self._cache:
            cache_key = f"market_data:{market.id}"
            self._cache.set(cache_key, market_data, ttl=self.cache_ttl_seconds)
        
        return market_data

    def _load_market_data(self, market: Market) -> MarketData:
        """Load market data from database.
        
        Enhanced to support:
        - All outcomes for cross-outcome analysis
        - Multiple timeframes for OHLCV
        - Orderbook history
        - Extended indicator library
        
        Args:
            market: Market to load data for.
        
        Returns:
            Market data with OHLCV, orderbook, indicators, and all outcomes.
        """
        from polytrader.core.types import Timeframe
        from polytrader.data.storage import (
            OHLCVBarRepository,
            OrderbookSnapshotRepository,
            OutcomeRepository,
        )
        from polytrader.signals.polymarket.indicators import (
            calculate_bollinger_bands,
            calculate_macd,
            calculate_rsi,
            calculate_stochastic,
        )

        import pandas as pd

        ohlcv_data = None
        ohlcv_by_outcome = {}
        ohlcv_by_timeframe = {}
        all_outcomes_list = []
        orderbook = None
        orderbook_by_outcome = {}
        orderbook_history = []
        indicators = {}

        with self.database.session() as session:
            # Load all outcomes for this market
            outcome_repo = OutcomeRepository(session)
            db_outcomes = outcome_repo.get_by_market(market.id)

            if not db_outcomes:
                # No outcomes - return minimal data
                return MarketData(market=market)

            # Convert to Outcome models
            for db_outcome in db_outcomes:
                outcome = Outcome(
                    id=db_outcome.id,
                    market_id=db_outcome.market_id,
                    name=db_outcome.name,
                    clob_token_id=db_outcome.clob_token_id,
                    price=db_outcome.price,
                    resolved_price=db_outcome.resolved_price,
                    is_winning=db_outcome.is_winning,
                )
                all_outcomes_list.append(outcome)

            # Determine primary outcome (first one, or use config)
            primary_outcome = all_outcomes_list[0]
            if self.ohlcv_config.outcome_id:
                primary_outcome = next(
                    (o for o in all_outcomes_list if o.id == self.ohlcv_config.outcome_id),
                    primary_outcome,
                )

            # Load OHLCV data for primary outcome
            bar_repo = OHLCVBarRepository(session)
            timeframe_map = {
                "1m": Timeframe.MINUTE_1,
                "5m": Timeframe.MINUTE_5,
                "15m": Timeframe.MINUTE_15,
                "1h": Timeframe.HOUR_1,
                "1d": Timeframe.DAY_1,
            }
            timeframe = timeframe_map.get(self.ohlcv_config.timeframe, Timeframe.MINUTE_1)

            bars = bar_repo.get_recent(
                market_id=market.id,
                outcome_id=primary_outcome.id,
                timeframe=timeframe,
                limit=self.ohlcv_config.limit,
            )
            
            # FIX: If no bars found for requested timeframe, try other timeframes
            if not bars:
                # Try alternative timeframes in order of preference
                alternative_timeframes = [
                    Timeframe.MINUTE_5,
                    Timeframe.MINUTE_15,
                    Timeframe.HOUR_1,
                    Timeframe.MINUTE_1,  # Try 1m as fallback
                ]
                for alt_timeframe in alternative_timeframes:
                    if alt_timeframe == timeframe:
                        continue  # Skip the one we already tried
                    bars = bar_repo.get_recent(
                        market_id=market.id,
                        outcome_id=primary_outcome.id,
                        timeframe=alt_timeframe,
                        limit=self.ohlcv_config.limit,
                    )
                    if bars:
                        logger.debug(
                            "using_alternative_timeframe",
                            market_id=market.id,
                            requested=timeframe.value,
                            found=alt_timeframe.value,
                            bar_count=len(bars),
                        )
                        break

            if bars:
                data = []
                for bar in bars:
                    data.append(
                        {
                            "timestamp": bar.timestamp,
                            "open": float(bar.open),
                            "high": float(bar.high),
                            "low": float(bar.low),
                            "close": float(bar.close),
                            "volume": float(bar.volume),
                        }
                    )

                if data:
                    ohlcv_data = pd.DataFrame(data)
                    ohlcv_data = ohlcv_data.sort_values("timestamp")
                    ohlcv_data = ohlcv_data.set_index("timestamp")

            # Load OHLCV for all outcomes if enabled
            if self.load_all_outcomes:
                for outcome in all_outcomes_list:
                    if outcome.id == primary_outcome.id:
                        continue  # Already loaded
                    
                    bars = bar_repo.get_recent(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        timeframe=timeframe,
                        limit=self.ohlcv_config.limit,
                    )
                    
                    if bars:
                        data = []
                        for bar in bars:
                            data.append(
                                {
                                    "timestamp": bar.timestamp,
                                    "open": float(bar.open),
                                    "high": float(bar.high),
                                    "low": float(bar.low),
                                    "close": float(bar.close),
                                    "volume": float(bar.volume),
                                }
                            )
                        
                        if data:
                            df = pd.DataFrame(data)
                            df = df.sort_values("timestamp")
                            df = df.set_index("timestamp")
                            ohlcv_by_outcome[outcome.id] = df

            # Load latest orderbook snapshot for primary outcome
            orderbook_repo = OrderbookSnapshotRepository(session)
            recent_snapshots = orderbook_repo.get_recent(
                market_id=market.id,
                outcome_id=primary_outcome.id,
                limit=1,
            )
            snapshot = recent_snapshots[0] if recent_snapshots else None

            if snapshot:
                orderbook = OrderbookSnapshot(
                    id=snapshot.id,
                    market_id=snapshot.market_id,
                    outcome_id=snapshot.outcome_id,
                    timestamp=snapshot.timestamp,
                    best_bid_price=snapshot.best_bid_price,
                    best_bid_size=snapshot.best_bid_size,
                    best_ask_price=snapshot.best_ask_price,
                    best_ask_size=snapshot.best_ask_size,
                    midpoint=snapshot.midpoint,
                    spread=snapshot.spread,
                    bids=snapshot.bids,
                    asks=snapshot.asks,
                )

            # Load orderbook history
            if self.orderbook_history_limit > 0:
                history_snapshots = orderbook_repo.get_recent(
                    market_id=market.id,
                    outcome_id=primary_outcome.id,
                    limit=self.orderbook_history_limit,
                )
                
                for snapshot in history_snapshots:
                    orderbook_history.append(
                        OrderbookSnapshot(
                            id=snapshot.id,
                            market_id=snapshot.market_id,
                            outcome_id=snapshot.outcome_id,
                            timestamp=snapshot.timestamp,
                            best_bid_price=snapshot.best_bid_price,
                            best_bid_size=snapshot.best_bid_size,
                            best_ask_price=snapshot.best_ask_price,
                            best_ask_size=snapshot.best_ask_size,
                            midpoint=snapshot.midpoint,
                            spread=snapshot.spread,
                            bids=snapshot.bids,
                            asks=snapshot.asks,
                        )
                    )

            # Load orderbooks for all outcomes if enabled
            if self.load_all_outcomes:
                for outcome in all_outcomes_list:
                    if outcome.id == primary_outcome.id:
                        continue  # Already loaded
                    
                    snapshots = orderbook_repo.get_recent(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        limit=1,
                    )
                    
                    if snapshots:
                        snapshot = snapshots[0]
                        orderbook_by_outcome[outcome.id] = OrderbookSnapshot(
                            id=snapshot.id,
                            market_id=snapshot.market_id,
                            outcome_id=snapshot.outcome_id,
                            timestamp=snapshot.timestamp,
                            best_bid_price=snapshot.best_bid_price,
                            best_bid_size=snapshot.best_bid_size,
                            best_ask_price=snapshot.best_ask_price,
                            best_ask_size=snapshot.best_ask_size,
                            midpoint=snapshot.midpoint,
                            spread=snapshot.spread,
                            bids=snapshot.bids,
                            asks=snapshot.asks,
                        )

        # Pre-compute indicators OUTSIDE the session (CPU-heavy, no DB access needed).
        # This avoids holding a DB connection idle-in-transaction during computation.
        if ohlcv_data is not None and len(ohlcv_data) >= 20:
            # Simple Moving Average
            ohlcv_data["sma_20"] = ohlcv_data["close"].rolling(window=20).mean()
            indicators["sma_20"] = float(ohlcv_data["sma_20"].iloc[-1]) if not ohlcv_data["sma_20"].isna().iloc[-1] else None

            # RSI
            if len(ohlcv_data) >= 14:
                rsi_series = calculate_rsi(ohlcv_data["close"], period=14)
                if not rsi_series.empty:
                    ohlcv_data["rsi"] = rsi_series
                    indicators["rsi"] = float(rsi_series.iloc[-1]) if not rsi_series.isna().iloc[-1] else None

            # Bollinger Bands
            bb = calculate_bollinger_bands(ohlcv_data["close"], period=20, num_std=2.0)
            if not bb["upper"].empty:
                ohlcv_data["bb_upper"] = bb["upper"]
                ohlcv_data["bb_lower"] = bb["lower"]
                indicators["bb_upper"] = float(bb["upper"].iloc[-1]) if not bb["upper"].isna().iloc[-1] else None
                indicators["bb_lower"] = float(bb["lower"].iloc[-1]) if not bb["lower"].isna().iloc[-1] else None

            # MACD
            if len(ohlcv_data) >= 26:
                macd_result = calculate_macd(ohlcv_data["close"], fast_period=12, slow_period=26, signal_period=9)
                if not macd_result["macd"].empty:
                    ohlcv_data["macd"] = macd_result["macd"]
                    ohlcv_data["macd_signal"] = macd_result["signal"]
                    ohlcv_data["macd_histogram"] = macd_result["histogram"]
                    indicators["macd"] = float(macd_result["macd"].iloc[-1]) if not macd_result["macd"].isna().iloc[-1] else None

            # Stochastic
            if len(ohlcv_data) >= 14:
                stoch_result = calculate_stochastic(
                    ohlcv_data["high"],
                    ohlcv_data["low"],
                    ohlcv_data["close"],
                    k_period=14,
                    d_period=3,
                )
                if not stoch_result["k"].empty:
                    ohlcv_data["stoch_k"] = stoch_result["k"]
                    ohlcv_data["stoch_d"] = stoch_result["d"]
                    indicators["stoch_k"] = float(stoch_result["k"].iloc[-1]) if not stoch_result["k"].isna().iloc[-1] else None
                    indicators["stoch_d"] = float(stoch_result["d"].iloc[-1]) if not stoch_result["d"].isna().iloc[-1] else None

        return MarketData(
            market=market,
            ohlcv=ohlcv_data,
            ohlcv_by_outcome=ohlcv_by_outcome if ohlcv_by_outcome else None,
            ohlcv_by_timeframe=ohlcv_by_timeframe if ohlcv_by_timeframe else None,
            all_outcomes=all_outcomes_list if self.load_all_outcomes else None,
            orderbook=orderbook,
            orderbook_by_outcome=orderbook_by_outcome if orderbook_by_outcome else None,
            orderbook_history=orderbook_history if orderbook_history else None,
            indicators=indicators if indicators else None,
        )

    def _persist_results(self, results: list[StrategyResult]) -> None:
        """Persist strategy results to database (batch operation for scaling).

        Only persists results that generated at least one signal.
        Empty results (no signals, NULL market_id) are skipped to avoid
        writing millions of junk rows per day.

        Args:
            results: List of strategy results to persist.
        """
        if not results:
            return

        try:
            # Skip results with no signals — these have NULL market_id,
            # zero confidence, and no useful data (96% of historical rows)
            meaningful_results = [r for r in results if r.signals]
            if not meaningful_results:
                return
            self._pending_results.extend(meaningful_results)
            
            if len(self._pending_results) >= 50:
                with self.database.session() as session:
                    from polytrader.data.storage import StrategyResultRepository

                    repo = StrategyResultRepository(session)
                    repo.bulk_create(self._pending_results)
                    session.commit()
                    self._pending_results.clear()
                    logger.debug("strategy_results_persisted", count=50)
        except Exception as e:
            logger.error(
                "strategy_results_persistence_failed",
                error=str(e),
                results_count=len(results),
            )
    
    def _persist_signals(self, results: list[StrategyResult]) -> None:
        """Persist individual Signal objects to database with deduplication.

        Uses create_or_update() to deduplicate signals:
        - Signals are grouped into time buckets (configurable, default 5 min)
        - Only persists if direction changed or strength changed by >threshold
        - Dramatically reduces signal volume while preserving meaningful changes

        Args:
            results: List of strategy results containing signals.
        """
        signals_to_persist: list = []
        if not results:
            return

        try:
            for result in results:
                if result.signals:
                    signals_to_persist.extend(result.signals)

            if not signals_to_persist:
                return

            # Bulk upsert in one round-trip (root cause fix for latency)
            with self.database.session() as session:
                from polytrader.data.storage.repositories.signal_repository import SignalRepository

                signal_repo = SignalRepository(session)
                try:
                    created, skipped = signal_repo.bulk_create_or_update(signals_to_persist)
                    session.commit()
                    logger.info(
                        "signals_persisted",
                        total=len(signals_to_persist),
                        created=created,
                        skipped=skipped,
                    )
                except Exception as e:
                    # Rollback the failed transaction before per-signal fallback.
                    # Without this, the session is in an aborted state and all
                    # subsequent operations would fail.
                    session.rollback()
                    logger.warning(
                        "signal_bulk_persist_failed_fallback",
                        error=str(e),
                        count=len(signals_to_persist),
                        message="Falling back to per-signal persist",
                    )
                    created = 0
                    skipped = 0
                    for signal in signals_to_persist:
                        try:
                            result = signal_repo.create_or_update(signal)
                            if result is not None:
                                created += 1
                            else:
                                skipped += 1
                        except Exception as per_signal_err:
                            logger.warning(
                                "signal_persistence_failed",
                                signal_id=signal.market_id,
                                error=str(per_signal_err),
                            )
                    session.commit()
                    logger.info(
                        "signals_persisted",
                        total=len(signals_to_persist),
                        created=created,
                        skipped=skipped,
                    )
        except Exception as e:
            logger.error(
                "signals_persistence_failed",
                error=str(e),
                signals_count=len(signals_to_persist),
            )

    def flush_results(self) -> None:
        """Manually flush pending results to database."""
        if not self._pending_results:
            return

        try:
            with self.database.session() as session:
                from polytrader.data.storage import StrategyResultRepository

                repo = StrategyResultRepository(session)
                repo.bulk_create(self._pending_results)
                session.commit()
                count = len(self._pending_results)
                self._pending_results.clear()
                logger.debug("strategy_results_flushed", count=count)
        except Exception as e:
            logger.error("strategy_results_flush_failed", error=str(e))

    def clear_cache(self) -> None:
        """Clear the market data cache."""
        if self._cache:
            self._cache.clear()
            logger.debug("signal_engine_cache_cleared")

    def _record_signal_metrics(
        self,
        markets_count: int,
        strategies_count: int,
        signals_count: int,
        results_count: int,
    ) -> None:
        """Record signal generation metrics.
        
        Args:
            markets_count: Number of markets analyzed.
            strategies_count: Number of strategies run.
            signals_count: Total signals generated.
            results_count: Number of strategy results.
        """
        try:
            from polytrader.observability.metrics import get_metrics_registry
            
            registry = get_metrics_registry()
            
            # Record signal generation metrics
            registry.counter("polytrader_signal_generation_runs_total").inc()
            registry.counter("polytrader_signals_generated_total").inc(signals_count)
            registry.gauge("polytrader_markets_analyzed").set(markets_count)
            registry.gauge("polytrader_strategies_executed").set(strategies_count)
            registry.gauge("polytrader_strategy_results_total").set(results_count)
            
            if markets_count > 0:
                signal_rate = signals_count / markets_count
                registry.gauge("polytrader_signal_generation_rate").set(signal_rate)
        except Exception as e:
            # Don't fail signal generation if metrics fail
            logger.debug("signal_metrics_recording_failed", error=str(e))

    def _add_agent_attribution(self, result: StrategyResult) -> None:
        """Add agent_name to all signals in a strategy result.

        Tags each signal with the agent bundle that owns this strategy.
        Enables agent-level performance tracking and governance.

        Args:
            result: Strategy result containing signals to tag.
        """
        if not result or not result.signals:
            return

        # Import here to avoid circular dependency
        from polytrader.agents.strategy_agent_map import get_agent_for_strategy

        # Get agent name for this strategy
        agent_name = get_agent_for_strategy(result.strategy_name)

        # Tag all signals with agent_name
        # Note: Signals may be frozen (Pydantic frozen=True), so we update metadata carefully
        for i, signal in enumerate(result.signals):
            # Get existing metadata or create new dict
            updated_metadata = dict(signal.metadata) if signal.metadata else {}

            # Add agent attribution
            updated_metadata["agent_name"] = agent_name
            updated_metadata["strategy_name"] = result.strategy_name

            # If signal is frozen, create a new copy with updated metadata
            try:
                signal.metadata = updated_metadata
            except (AttributeError, ValueError):
                # Signal is frozen - use model_copy to create new instance
                result.signals[i] = signal.model_copy(update={"metadata": updated_metadata})

        logger.debug(
            "agent_attribution_added",
            strategy=result.strategy_name,
            agent=agent_name,
            signal_count=len(result.signals),
        )

    def shutdown(self, wait: bool = True) -> None:
        """Explicitly shutdown the signal engine.

        Call this when done using the engine (e.g. before process exit or when
        replacing the engine). Idempotent; safe to call multiple times.
        """
        if hasattr(self, "_executor") and self._executor is not None:
            self._executor.shutdown(wait=wait)
            self._executor = None  # type: ignore[assignment]
            logger.debug("signal_engine_shutdown")

    def __del__(self):
        """Cleanup executor on deletion. Prefer calling shutdown() explicitly."""
        if hasattr(self, "_executor") and self._executor is not None:
            try:
                self._executor.shutdown(wait=False)
            except Exception:  # Avoid raising during interpreter shutdown
                pass
