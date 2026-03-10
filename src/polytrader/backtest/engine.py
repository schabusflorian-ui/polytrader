"""
Backtesting engine for strategies.

Simulates strategy execution on historical data with realistic fill simulation.

**Historical Data**: As of 2026-01-19, 190K+ OHLCV bars available covering 
11K+ markets. Data automatically loaded via DataProvider.

See docs/HISTORICAL_DATA_ACCESS_GUIDE.md for data availability details.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, TYPE_CHECKING
import time
import psutil

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models import Order, Position, Trade
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, OrderStatus, OrderType, Timeframe
from polytrader.data.storage import Database, get_database
from polytrader.risk.polymarket.kelly.config import KellyConfig

if TYPE_CHECKING:
    from polytrader.risk.polymarket import PolymarketRiskManager
# Lazy import to avoid circular dependency with kelly.engine
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal, SignalAggregator
from polytrader.signals.polymarket.signal_engine import SignalEngine
# Lazy import to avoid circular dependency
# from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy, TradeOutcome
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker

from .data_provider import DataProvider
from .factor_cache import BacktestFactorCache
from .results import BacktestResult, ResultsCalculator, SignalFunnelTracer, TradeRecord
from .simulator import Simulator

def _ensure_aware(dt: datetime | None) -> datetime | None:
    """Ensure a datetime is timezone-aware (assume UTC if naive)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


# Lazy import to avoid loading proxy module at module level
_ohlcv_proxy_cls = None


def _get_ohlcv_proxy_cls():
    """Lazy-load OHLCVOrderbookProxy."""
    global _ohlcv_proxy_cls
    if _ohlcv_proxy_cls is None:
        from polytrader.signals.polymarket.orderbook_proxy import OHLCVOrderbookProxy
        _ohlcv_proxy_cls = OHLCVOrderbookProxy
    return _ohlcv_proxy_cls


logger = get_logger(__name__)


@dataclass
class BacktestConfig:
    """Configuration for backtest execution.

    Default slippage is set to 20bps (0.2%) which accounts for:
    - Execution lag between signal and fill
    - Market impact of our orders
    - Wider spreads during volatile periods
    - Partial fills requiring multiple attempts

    Default fee model is "profit_based" matching Polymarket's actual fee
    structure: 2% charged on profits only, not on notional. Use
    "notional_legacy" to revert to old behavior (2.5% on notional at
    both entry and exit) for comparison with historical backtest results.
    """

    slippage_bps: int = 20  # Slippage in basis points (default 0.2% - conservative)
    fee_rate: Decimal = Decimal("0.02")  # Trading fee rate (2% — matches Polymarket)
    fee_model: str = "profit_based"  # "profit_based" (Polymarket: 2% on profits) or "notional_legacy" (old: on notional)
    gas_fee_per_trade: Decimal = Decimal("0.05")  # Gas fee per trade (default $0.05 for Polygon)
    risk_free_rate: float = 0.02  # Risk-free rate for Sharpe calculation (2%)
    timestep_minutes: int = 1  # Backtest timestep resolution
    enable_slippage: bool = True  # Enable slippage simulation
    enable_fees: bool = True  # Enable fee calculation
    enable_gas_fees: bool = True  # Enable gas fee calculation
    enable_market_impact_feedback: bool = True  # Enable market impact feedback loop
    min_liquidity: Decimal = Decimal("100")  # Minimum liquidity for trading
    min_price_levels: int = 3  # Minimum unique price levels (skip flat-price markets)
    timeframe: Timeframe = Timeframe.HOUR_1  # Default timeframe for OHLCV data (most common in DB)
    min_confidence: float = 0.5  # Minimum aggregated confidence to act on a signal (0-1)
    direction_threshold: float = 0.1  # Minimum |avg_direction| to classify LONG/SHORT (aggregator)
    signal_aggregation_method: str = "max_confidence"  # Aggregation method: weighted_average, max_confidence, majority_vote, consensus
    kelly_config: Optional[KellyConfig] = None  # Kelly bet sizing configuration
    use_entry_timing_optimizer: bool = False  # Agent 08: gate orders by ENTER/WAIT/SKIP
    use_event_driven_stepping: bool = True  # Skip empty timesteps; only visit bar / resolution / daily timestamps
    use_ohlcv_orderbook_proxy: bool = True  # Fall back to OHLCV-derived orderbook when real data unavailable
    ohlcv_proxy_min_confidence: float = 0.3  # Minimum proxy confidence to use (0-1)
    ohlcv_proxy_min_bars: int = 20  # Minimum OHLCV bars needed for proxy
    skip_duplicate_positions: bool = True  # Skip orders that match an existing position's direction
    # Risk of ruin protection
    bankruptcy_threshold_pct: float = 0.10  # Halt backtest if equity drops below this % of initial capital (10% = stop at 10% of starting capital)
    # Position exit controls
    enable_stop_loss: bool = True  # Close positions that hit stop-loss threshold
    stop_loss_pct: float = 0.15  # Stop-loss threshold as fraction of entry price (15%)
    enable_take_profit: bool = True  # Close positions that hit take-profit threshold
    take_profit_pct: float = 0.30  # Take-profit threshold as fraction of entry price (30%)
    close_positions_at_end: bool = True  # Force-close all open positions at backtest end

    # Factor calculation options (NEW)
    enable_factors: bool = True  # Enable factor calculation for strategies (may slow backtest)
    enable_intelligence: bool = False  # Enable intelligence service (experimental)
    enable_indicators: bool = False  # Enable technical indicators (RSI, MACD, etc.)
    factor_cache_ttl_minutes: int = 60  # Cache factors to improve performance (60 min TTL)

    # Performance: truncate OHLCV bars passed to strategies.  Most strategies
    # use a lookback of 20-50 bars; passing 4000+ bars just to build a pandas
    # DataFrame every call is the primary backtest speed bottleneck.
    max_ohlcv_bars: int = 0  # 0 = no limit (full history). 200 recommended for smoke tests.
    enable_orderbook_prefetch: bool = True  # Prefetch orderbook snapshots (disable to skip 8k+ queries for OHLCV-only runs)
    force_market_orders: bool = False  # Force all orders to MARKET type (for slippage sensitivity analysis)


class BacktestEngine:
    """Backtesting engine for strategies."""

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[BacktestConfig] = None,
    ) -> None:
        """Initialize backtesting engine.

        Args:
            database: Database instance (uses global if None).
            config: Backtest configuration (uses defaults if None).
        """
        self.database = database or get_database()
        self.config = config or BacktestConfig()
        self.data_provider = DataProvider(self.database)
        self.simulator = Simulator(
            slippage_bps=self.config.slippage_bps,
            fee_rate=self.config.fee_rate,
            enable_slippage=self.config.enable_slippage,
            enable_fees=self.config.enable_fees,
            enable_impact_feedback=self.config.enable_market_impact_feedback,
            gas_fee_per_trade=self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0"),
            fee_model=self.config.fee_model,
        )
        self.results_calculator = ResultsCalculator(
            risk_free_rate=self.config.risk_free_rate
        )
        
        # Threshold for requiring nested CV
        self.max_params_without_nested_cv = 3

        # Optional affinity-based signal weight provider.
        # Set by CampaignRunner when affinity data is available.
        self.affinity_weight_provider = None

        # Factor calculation infrastructure (Phase 2+ strategies)
        self.factor_cache: Optional[BacktestFactorCache] = None
        self._factor_calculator = None  # Lazy-loaded when needed
        if self.config.enable_factors:
            self.factor_cache = BacktestFactorCache(
                ttl_minutes=self.config.factor_cache_ttl_minutes
            )

    def _get_factor_calculator(self):
        """Lazy-load FactorCalculator to avoid circular imports."""
        if self._factor_calculator is None:
            from polytrader.analytics.factors.factor_calculator import FactorCalculator
            self._factor_calculator = FactorCalculator(
                db=self.database,
                logger=get_logger(__name__),
            )
        return self._factor_calculator

    def _validate_strategy_parameters(
        self,
        strategies: list[BaseStrategy],
    ) -> None:
        """Validate strategies for parameter overfitting risk.
        
        Strategies with >3 tunable parameters are flagged for requiring
        nested cross-validation to prevent overfitting during parameter tuning.
        
        Args:
            strategies: List of strategies to validate.
            
        Raises:
            ValueError: If a strategy has too many parameters without proper validation.
        """
        for strategy in strategies:
            tunable_params = getattr(strategy, 'tunable_parameters', {})
            param_count = len(tunable_params)
            
            if param_count > self.max_params_without_nested_cv:
                logger.warning(
                    "strategy_has_many_tunable_parameters",
                    strategy_name=strategy.name,
                    param_count=param_count,
                    parameters=list(tunable_params.keys()),
                    recommendation="Use nested cross-validation for parameter optimization",
                    max_without_cv=self.max_params_without_nested_cv,
                )
                
                # Add warning metadata to strategy if possible
                if hasattr(strategy, 'metadata'):
                    strategy.metadata = strategy.metadata or {}
                    strategy.metadata['nested_cv_recommended'] = True
                    strategy.metadata['tunable_param_count'] = param_count
            
            elif param_count > 0:
                logger.debug(
                    "strategy_parameter_validation_passed",
                    strategy_name=strategy.name,
                    param_count=param_count,
                )

    def run_backtest(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        markets_override: Optional[List[Market]] = None,
        max_markets: Optional[int] = None,
    ) -> BacktestResult:
        """Run backtest on historical data.

        Args:
            strategies: List of strategies to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital.
            markets_override: Optional list of markets to use instead of loading
                from DB (e.g. for regime-filtered validation).
            max_markets: Maximum number of markets to load (for testing/quick runs).
                        Only markets with OHLCV data will be loaded.

        Returns:
            BacktestResult with performance metrics.
        """
        # Ensure all dates are timezone-aware (UTC) to prevent naive/aware comparison errors
        start_date = _ensure_aware(start_date) or start_date
        end_date = _ensure_aware(end_date) or end_date

        logger.info(
            "backtest_started",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            initial_capital=str(initial_capital),
            strategy_count=len(strategies),
            markets_override=markets_override is not None,
            max_markets=max_markets,
        )

        # Validate strategies for parameter overfitting risk
        self._validate_strategy_parameters(strategies)

        # Warn when strategies require finer-grained data than configured
        bar_minutes = self._TIMEFRAME_MINUTES.get(self.config.timeframe, 60)
        for strategy in strategies:
            min_tf = getattr(strategy, "min_timeframe", None)
            if min_tf is not None:
                required_minutes = self._TIMEFRAME_MINUTES.get(min_tf, 1)
                if bar_minutes > required_minutes:
                    logger.warning(
                        "strategy_fidelity_mismatch",
                        strategy=strategy.name,
                        min_timeframe=min_tf.value,
                        configured_timeframe=self.config.timeframe.value,
                        message=(
                            f"Strategy requires {min_tf.value} bars but backtest "
                            f"uses {self.config.timeframe.value}. Results may be unreliable."
                        ),
                    )

        # Load markets active in time range (or use override)
        markets = (
            markets_override
            if markets_override is not None
            else self.data_provider.load_markets(
                start_date, 
                end_date, 
                max_markets=max_markets,
                require_ohlcv_data=True,  # Always require OHLCV for backtesting
                min_liquidity=self.config.min_liquidity,
                min_price_levels=self.config.min_price_levels,
            )
        )
        if not markets:
            logger.warning("no_markets_found", start_date=start_date.isoformat(), end_date=end_date.isoformat())
            return self._create_empty_result(initial_capital, start_date, end_date, strategies)

        # Auto-prefetch: load all data for these markets in bulk before the
        # main O(markets × timesteps) loop.  This turns thousands of individual
        # DB queries into a handful of batch queries.
        market_ids_for_prefetch = [m.id for m in markets]
        try:
            self.data_provider.prefetch_market_data(
                market_ids=market_ids_for_prefetch,
                start_date=start_date,
                end_date=end_date,
                timeframes=[self.config.timeframe],
                enable_orderbook_prefetch=self.config.enable_orderbook_prefetch,
            )
        except Exception as e:
            logger.warning(
                "prefetch_failed_falling_back_to_per_query",
                error=str(e),
                market_count=len(market_ids_for_prefetch),
            )

        # Initialize state
        account_equity = initial_capital
        cash = initial_capital
        positions: dict[str, Position] = {}  # market_id -> Position
        trades: list[TradeRecord] = []
        equity_curve: list[tuple[datetime, Decimal]] = []
        positions_history: list = []
        resolved_markets: set[str] = set()  # Track markets that have been resolved
        resolutions_processed: int = 0
        resolution_pnl: Decimal = Decimal("0")
        consecutive_losses_by_market: dict[str, int] = {}  # Circuit breaker: N consecutive losses -> scale down

        # Bankruptcy protection threshold (stop trading if equity drops below this)
        MIN_EQUITY_THRESHOLD = initial_capital * Decimal(str(self.config.bankruptcy_threshold_pct))
        bankruptcy_triggered = False

        # Heartbeat logging for Railway monitoring (logs every 5 minutes)
        backtest_start_time = time.time()
        last_heartbeat = backtest_start_time
        total_timeline_steps = 0

        # Initialize components
        signal_engine = SignalEngine(database=self.database, enable_caching=False)
        signal_engine.enable_factors = self.config.enable_factors
        signal_engine.enable_intelligence = self.config.enable_intelligence
        from polytrader.signals.polymarket.signal_aggregator import AggregationMethod
        agg_method = AggregationMethod(self.config.signal_aggregation_method)
        signal_aggregator = SignalAggregator(method=agg_method)
        # Lazy import to avoid circular dependency
        from polytrader.risk.polymarket import PolymarketRiskManager
        risk_manager = PolymarketRiskManager(database=self.database)
        performance_tracker = StrategyPerformanceTracker()
        
        # Initialize Kelly engine if configured
        kelly_engine = None
        if self.config.kelly_config:
            # Lazy import to avoid circular dependency
            import dataclasses
            from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
            from polytrader.risk.polymarket.kelly.config import KellyConfig
            kelly_cfg = self.config.kelly_config
            # Enable efficiency-aware sizing when an efficiency strategy is present (Agent 07)
            if any(
                "efficiency" in getattr(s, "name", "").lower()
                for s in strategies
            ):
                kelly_cfg = dataclasses.replace(
                    kelly_cfg, use_efficiency_aware_sizing=True
                )
            kelly_engine = KellyBetSizingEngine(
                config=kelly_cfg,
                risk_manager=risk_manager,
                performance_tracker=performance_tracker,
            )
        
        # Integrated strategy evaluator (value-bet filter + Kelly sizing) when Kelly is used
        integrated_evaluator = None
        if kelly_engine:
            from polytrader.risk.polymarket.edge_calculator import EdgeCalculator
            from polytrader.signals.polymarket.integrated_strategy_evaluator import (
                IntegratedStrategyEvaluator,
            )
            integrated_evaluator = IntegratedStrategyEvaluator(
                edge_calculator=EdgeCalculator(),
                kelly_engine=kelly_engine,
                performance_tracker=performance_tracker,
                use_config_thresholds=True,
            )
        # Lazy import to avoid circular dependency
        from polytrader.signals.polymarket.signal_to_order import (
            SignalToOrderPipeline,
            get_representative_strategy_result,
        )
        signal_to_order_pipeline = SignalToOrderPipeline(
            bet_sizing_engine=kelly_engine,
            risk_manager=risk_manager,
            integrated_evaluator=integrated_evaluator,
            use_integrated_evaluation=integrated_evaluator is not None,
        )

        # Signal funnel tracer — always-on, negligible overhead
        funnel = SignalFunnelTracer()
        funnel.min_confidence_used = self.config.min_confidence

        # OHLCV orderbook proxy: derive orderbook-like data from OHLCV bars
        # when real orderbook snapshots are unavailable (common in backtests).
        self._ohlcv_proxy = None
        if self.config.use_ohlcv_orderbook_proxy:
            ProxyCls = _get_ohlcv_proxy_cls()
            self._ohlcv_proxy = ProxyCls(
                min_bars=self.config.ohlcv_proxy_min_bars,
            )

        # Initialize strategy states
        for strategy in strategies:
            if strategy.is_stateful:
                strategy.reset_state()

        # Simulate time progression
        timestep = timedelta(minutes=self.config.timestep_minutes)

        # Agent 08: one timing optimizer per backtest when enabled
        entry_timing_optimizer = None
        if self.config.use_entry_timing_optimizer:
            from polytrader.signals.polymarket.entry_timing_optimizer import (
                EntryTimingOptimizer,
            )
            entry_timing_optimizer = EntryTimingOptimizer()

        # Build reverse index: timestamp → {market_ids with bars}.
        # Used to skip signal generation for markets with no new data.
        bar_ts_index = self.data_provider.build_bar_timestamp_index()
        # Pre-build a market_id → Market lookup for fast filtering
        market_by_id: dict[str, Market] = {m.id: m for m in markets}

        for current_time in self._generate_timeline(markets, start_date, end_date, timestep):
            funnel.timestamps_visited += 1
            total_timeline_steps += 1

            # Heartbeat logging every 5 minutes (for Railway monitoring)
            current_wall_time = time.time()
            if current_wall_time - last_heartbeat > 300:  # 5 minutes = 300 seconds
                elapsed_minutes = (current_wall_time - backtest_start_time) / 60
                try:
                    memory_mb = psutil.Process().memory_info().rss / 1024 / 1024
                except (ImportError, AttributeError, OSError):
                    memory_mb = 0  # If psutil fails, don't crash the backtest

                # Calculate rough progress (timeline steps)
                total_days = (end_date - start_date).days
                timestep_hours = timestep.to_hours() if hasattr(timestep, 'to_hours') else 1
                estimated_total_steps = total_days * 24 / timestep_hours
                progress_pct = (total_timeline_steps / estimated_total_steps * 100) if estimated_total_steps > 0 else 0

                logger.info(
                    "backtest_heartbeat",
                    elapsed_minutes=round(elapsed_minutes, 1),
                    memory_mb=round(memory_mb, 1),
                    progress_pct=f"{progress_pct:.1f}%",
                    trades_so_far=len(trades),
                    current_equity=str(account_equity),
                    current_time=current_time.isoformat(),
                )
                last_heartbeat = current_wall_time

            # Record equity at this timestep
            equity_curve.append((current_time, account_equity))

            # Early bankruptcy check - BEFORE processing any signals for this timestep
            # This prevents wasting compute on signals when we're already at risk of ruin
            if not bankruptcy_triggered and account_equity <= MIN_EQUITY_THRESHOLD:
                logger.critical(
                    "bankruptcy_detected_halting_backtest_early",
                    cash=str(cash),
                    account_equity=str(account_equity),
                    min_equity_threshold=str(MIN_EQUITY_THRESHOLD),
                    initial_capital=str(initial_capital),
                    timestamp=current_time.isoformat(),
                    num_positions=len(positions),
                    total_trades=len(trades),
                )
                funnel.rejection_reasons["bankruptcy"] = funnel.rejection_reasons.get("bankruptcy", 0) + 1
                bankruptcy_triggered = True
                break  # HALT BACKTEST - risk of ruin reached

            # Only process markets that have new bar data at this timestamp.
            # At daily-midnight equity-sample points the set will be empty,
            # which is correct — we just record equity and check resolutions.
            if bar_ts_index:
                active_ids = bar_ts_index.get(current_time, set())
                markets_to_process = [market_by_id[mid] for mid in active_ids if mid in market_by_id]
            else:
                markets_to_process = markets

            for market in markets_to_process:
                funnel.markets_evaluated += 1
                # Skip if market wasn't active at this time
                m_start = _ensure_aware(market.start_date)
                m_end = _ensure_aware(market.end_date)
                if m_start and m_start > current_time:
                    funnel.markets_skipped_inactive += 1
                    continue
                if m_end and m_end < current_time:
                    funnel.markets_skipped_inactive += 1
                    continue

                # Get market state at current time (no future data)
                market_state = self.data_provider.get_market_state_at_timestamp(
                    market.id, current_time, self.config.timeframe
                )

                if not market_state or not market_state.get("outcomes"):
                    funnel.markets_skipped_no_state += 1
                    continue
                funnel.markets_with_data += 1

                outcomes = market_state["outcomes"]
                ohlcv_bars = market_state.get("ohlcv_bars", [])
                orderbook = market_state.get("orderbook")

                # Update position prices from latest OHLCV bar close (needed for SL/TP)
                # CRITICAL: Positions are keyed by (market_id, outcome_id) to support multiple outcomes
                ohlcv_by_outcome = market_state.get("ohlcv_by_outcome", {})
                for outcome in outcomes:
                    pos_key = (market.id, outcome.id)
                    if pos_key in positions:
                        pos = positions[pos_key]
                        # Use bars from this outcome
                        position_bars = ohlcv_by_outcome.get(outcome.id, [])

                        if position_bars:
                            # Use latest bar's close price as current market price
                            latest_bar = position_bars[-1]
                            bar_close = getattr(latest_bar, "close", None)
                            if bar_close is not None and float(bar_close) > 0:
                                pos.current_price = Decimal(str(bar_close))

                # Point-in-time liquidity proxy from OHLCV volume.
                # market.liquidity in the DB is a CURRENT snapshot (0 for resolved
                # markets).  Strategies use it for filtering and sizing, so we
                # derive a dynamic estimate: sum of OHLCV volume over the last 7
                # days of bars.  This is look-ahead-free and tracks actual market
                # activity at each simulated timestamp.
                if ohlcv_bars:
                    _LIQUIDITY_WINDOW = 168  # 7 days × 24 hours (hourly bars)
                    recent_bars = ohlcv_bars[-_LIQUIDITY_WINDOW:]
                    rolling_volume = sum(
                        float(getattr(b, "volume", 0) or 0) for b in recent_bars
                    )
                    market.liquidity = Decimal(str(round(rolling_volume, 2)))

                    # Also override volume_24h (same stale-snapshot issue).
                    # Resolved markets have volume_24h=0 in the DB which
                    # causes strategies to reject them via OR-logic filters.
                    _VOL_24H_WINDOW = 24  # 24 hours (hourly bars)
                    recent_24h = ohlcv_bars[-_VOL_24H_WINDOW:]
                    vol_24h = sum(
                        float(getattr(b, "volume", 0) or 0) for b in recent_24h
                    )
                    market.volume_24h = Decimal(str(round(vol_24h, 2)))

                # Build MarketData (only data up to current time)
                market_data = self._build_market_data(
                    market, outcomes, ohlcv_bars, orderbook, current_time
                )
                if market_data.orderbook_is_proxy:
                    funnel.proxy_orderbook_activations += 1

                # Use proxy orderbook for fills if real orderbook is unavailable.
                # _build_market_data generates a proxy from OHLCV but only stores
                # it in market_data — the local 'orderbook' stays None without this.
                if orderbook is None and market_data.orderbook is not None:
                    orderbook = market_data.orderbook

                # Skip markets with excessively wide spread (>20%).
                # Paper trading rejects these via execution_validator;
                # without this gate the backtest fills at unrealistic mid-prices.
                if market_data.orderbook and market_data.orderbook_is_proxy:
                    ob = market_data.orderbook
                    if ob.spread is not None and ob.midpoint is not None and ob.midpoint > 0:
                        spread_pct = float(ob.spread / ob.midpoint)
                        if spread_pct > 0.20:
                            funnel.spread_rejected += 1
                            continue  # skip this market at this timestep

                # Log first 3 market data samples for debugging signal generation
                if funnel.strategy_calls < 3:
                    outcome_prices = []
                    if market_data.all_outcomes:
                        outcome_prices = [
                            (o.id[:8], float(o.price) if o.price else None)
                            for o in market_data.all_outcomes[:4]
                        ]
                    ohlcv_len = len(market_data.ohlcv) if market_data.ohlcv is not None else 0
                    logger.debug(
                        "backtest_market_data_sample",
                        market_id=market.id,
                        current_time=current_time.isoformat(),
                        outcome_count=len(market_data.all_outcomes) if market_data.all_outcomes else 0,
                        outcome_prices=str(outcome_prices),
                        ohlcv_bars=ohlcv_len,
                        has_orderbook=market_data.orderbook is not None,
                        is_proxy=market_data.orderbook_is_proxy,
                        liquidity=float(market.liquidity) if market.liquidity else None,
                    )

                # Build StrategyContext
                context = StrategyContext(
                    account_equity=account_equity,
                    current_positions=positions,
                    risk_limits=RiskLimits(
                        max_position_size=account_equity * Decimal("0.25"),  # 25% of current equity
                        max_category_exposure=account_equity * Decimal("0.50"),  # 50% per category
                        risk_per_trade=Decimal("0.02"),
                        max_drawdown=Decimal("0.20"),
                    ),
                    available_capital=cash,
                    current_time=current_time,
                )

                # Generate signals
                funnel.strategy_calls += 1
                # Generate signals with point-in-time data (FIX: Phase 1 PRIMARY BLOCKER)
                # Pass market_data_override to prevent signal engine from loading latest DB data
                # This ensures strategies see ONLY historical data up to current_time (no look-ahead bias)
                strategy_results = signal_engine.generate_signals_sync(
                    markets=[market],
                    strategies=strategies,
                    context=context,
                    market_data_override={market.id: market_data},  # Point-in-time data for this market
                )

                # Count raw signals
                raw_count = sum(
                    len(r.signals) for r in strategy_results if r.signals
                )
                funnel.raw_signals_generated += raw_count
                if raw_count == 0:
                    funnel.raw_results_empty += 1
                    # Diagnostic: track WHY strategies return 0 signals
                    for r in strategy_results:
                        reason = "unknown"
                        if r.market_conditions:
                            # Strategies set market_conditions with rejection reasons
                            reason = str(r.market_conditions)
                        elif hasattr(r, "metadata") and r.metadata and r.metadata.get("reason"):
                            reason = r.metadata["reason"]
                        # Truncate to first key for aggregation
                        reason_key = reason[:80]
                        funnel.rejection_reasons[reason_key] = funnel.rejection_reasons.get(reason_key, 0) + 1

                # Aggregate signals — apply affinity-based weights when available
                affinity_weights = None
                if self.affinity_weight_provider:
                    category = market.category or "unknown"
                    affinity_weights = self.affinity_weight_provider.get_weights(
                        category=category,
                    )
                aggregated_signals = signal_aggregator.aggregate(
                    strategy_results,
                    min_confidence=self.config.min_confidence,
                    strategy_weights=affinity_weights,
                    direction_threshold=self.config.direction_threshold,
                )
                funnel.signals_after_aggregation += len(aggregated_signals)

                # Record signals
                for result in strategy_results:
                    for signal in result.signals:
                        performance_tracker.record_signal(result.strategy_name, signal)

                # Check leverage constraint before creating new orders
                total_exposure = sum(
                    abs(pos.quantity * pos.current_price) if pos.current_price else Decimal("0")
                    for pos in positions.values()
                )
                leverage = total_exposure / account_equity if account_equity > 0 else Decimal("0")
                max_leverage = Decimal("1.0")  # No leverage in prediction markets (100% of equity max)

                if leverage >= max_leverage:
                    logger.warning(
                        "leverage_limit_reached_skipping_signals",
                        leverage=f"{float(leverage):.2f}",
                        max_leverage=f"{float(max_leverage):.2f}",
                        total_exposure=str(total_exposure),
                        account_equity=str(account_equity),
                        market_id=market.id,
                    )
                    funnel.rejection_reasons["leverage_limit"] = funnel.rejection_reasons.get("leverage_limit", 0) + len(aggregated_signals)
                    continue  # Skip this market, already at max leverage

                # Convert signals to orders
                orders = []
                kelly_fractions_map = {}  # Track Kelly fractions per order

                for signal in aggregated_signals:
                    # AggregatedSignal is always actionable (non-NEUTRAL)
                    if signal.direction.value == 0:  # NEUTRAL
                        funnel.signals_neutral += 1
                        continue

                    # Skip if we already have a position in the same direction
                    # Use (market_id, outcome_id) as position key
                    pos_key = (market.id, signal.outcome_id or "")
                    if self.config.skip_duplicate_positions and pos_key in positions:
                        existing = positions[pos_key]
                        if existing.quantity > 0 and signal.direction.value > 0:
                            # Already LONG, signal is LONG → skip
                            funnel.signals_skipped_existing_position += 1
                            continue
                        if existing.quantity < 0 and signal.direction.value < 0:
                            # Already SHORT, signal is SHORT → skip
                            funnel.signals_skipped_existing_position += 1
                            continue

                    # Agent 08: skip or defer if timing says WAIT/SKIP
                    if entry_timing_optimizer:
                        timing_decision = entry_timing_optimizer.should_enter_now(
                            signal=signal,
                            market=market,
                            current_positions=positions,
                            account_equity=account_equity,
                            market_data=None,
                            as_of_time=current_time,
                        )
                        if timing_decision.action == "WAIT":
                            funnel.signals_deferred_timing += 1
                            continue
                        if timing_decision.action == "SKIP":
                            funnel.signals_skipped_timing += 1
                            continue

                    # Get outcome for this signal
                    outcome = next(
                        (o for o in outcomes if o.id == signal.outcome_id), None
                    )
                    if not outcome:
                        funnel.signals_no_outcome += 1
                        continue

                    # Get entry price from orderbook, outcome, or OHLCV bars (in priority order)
                    entry_price = Decimal("0.5")  # Final fallback
                    _price_defaulted = False

                    # Try orderbook first (most accurate)
                    if orderbook:
                        if signal.direction.value > 0:  # LONG
                            if orderbook.best_ask_price:
                                entry_price = orderbook.best_ask_price
                            elif outcome.price:
                                entry_price = outcome.price
                        else:  # SHORT
                            if orderbook.best_bid_price:
                                entry_price = orderbook.best_bid_price
                            elif outcome.price:
                                entry_price = outcome.price
                    elif outcome.price:
                        entry_price = outcome.price

                    # Fallback to OHLCV close price if still at default
                    if entry_price == Decimal("0.5") and ohlcv_bars:
                        latest_bar = ohlcv_bars[-1]
                        bar_close = getattr(latest_bar, "close", None)
                        if bar_close is not None and float(bar_close) > 0:
                            entry_price = Decimal(str(bar_close))

                    if entry_price == Decimal("0.5"):
                        _price_defaulted = True
                        funnel.entry_price_defaulted += 1

                    # Calculate Kelly fraction if Kelly engine is available
                    kelly_fraction = None
                    if kelly_engine:
                        try:
                            from polytrader.core.models import Signal as CoreSignal
                            from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
                            
                            # Extract priority / efficiency from contributing strategy signals (Agent 07)
                            priority_val = None
                            efficiency_score_val = None
                            market_regime_val = None
                            for result in strategy_results:
                                for s in result.signals:
                                    if (
                                        (s.market_id or "") == (signal.market_id or "")
                                        and (s.outcome_id or "") == (signal.outcome_id or "")
                                        and s.direction == signal.direction
                                    ):
                                        meta = getattr(s, "metadata", None) or {}
                                        if "priority" in meta:
                                            try:
                                                priority_val = float(meta["priority"])
                                            except (TypeError, ValueError):
                                                pass
                                        if "efficiency_score" in meta:
                                            try:
                                                efficiency_score_val = float(meta["efficiency_score"])
                                            except (TypeError, ValueError):
                                                pass
                                        if "regime" in meta:
                                            market_regime_val = str(meta["regime"])
                                        if priority_val is not None:
                                            break
                                if priority_val is not None:
                                    break
                            
                            core_signal = CoreSignal(
                                market_id=signal.market_id,
                                outcome_id=signal.outcome_id,
                                direction=signal.direction,
                                strength=signal.strength,
                                source="aggregated",
                            )
                            
                            bet_request = BetSizingRequest(
                                signal=core_signal,
                                strategy_confidence=signal.confidence,
                                account_equity=account_equity,
                                market=market,
                                current_positions=positions,
                                entry_price=entry_price,
                                priority=priority_val,
                                efficiency_score=efficiency_score_val,
                                market_regime=market_regime_val,
                            )
                            
                            bet_result = kelly_engine.calculate_position_size(bet_request)
                            # Kelly fraction is the recommended size as fraction of account equity
                            if bet_result.recommended_size > 0 and account_equity > 0:
                                kelly_fraction = bet_result.recommended_size / account_equity
                                # Note: circuit breaker is applied only at order-level (below)
                                # to avoid double-reduction of position size
                        except Exception as e:
                            logger.debug(
                                "kelly_fraction_calculation_failed",
                                error=str(e),
                                market_id=signal.market_id,
                            )

                    # Pass representative strategy result so integrated evaluation (value-bet + Kelly) is used
                    representative_result = get_representative_strategy_result(
                        signal, strategy_results
                    )
                    # Process signal to order
                    order = signal_to_order_pipeline.process_signal(
                        signal=signal,
                        account_equity=float(account_equity),
                        current_positions=positions,
                        market=market,
                        entry_price=float(entry_price),
                        strategy_result=representative_result,
                        reference_time=current_time,
                    )

                    if order:
                        funnel.orders_created += 1
                        # Circuit breaker: reduce order size after 3+ consecutive losses on this market
                        if consecutive_losses_by_market.get(market.id, 0) >= 3:
                            scaled_qty = (order.quantity * Decimal("0.5")).quantize(Decimal("0.01"))
                            if scaled_qty > 0:
                                order = order.model_copy(update={"quantity": scaled_qty})
                                logger.debug(
                                    "circuit_breaker_order_reduction",
                                    market_id=market.id,
                                    original_qty=str(order.quantity),
                                    scaled_qty=str(scaled_qty),
                                    consecutive_losses=consecutive_losses_by_market[market.id],
                                )
                            else:
                                funnel.orders_zero_after_rounding += 1
                                logger.debug(
                                    "circuit_breaker_rounded_to_zero",
                                    market_id=market.id,
                                    original_qty=str(order.quantity),
                                )
                                # Skip this order entirely — zero quantity is not tradeable
                                continue
                        orders.append(order)
                        if kelly_fraction is not None:
                            kelly_fractions_map[id(order)] = kelly_fraction
                    else:
                        funnel.orders_rejected_pipeline += 1
                        reason = getattr(signal_to_order_pipeline, "last_rejection_reason", None) or "unknown"
                        funnel.rejection_reasons[reason] = funnel.rejection_reasons.get(reason, 0) + 1

                # Simulate order fills
                for order_idx, order in enumerate(orders):
                    # Get entry price for this order (same logic as signal entry price)
                    order_entry_price = Decimal("0.5")  # Final fallback

                    # Try orderbook first (most accurate)
                    if orderbook:
                        if order.side == OrderSide.BUY:
                            if orderbook.best_ask_price:
                                order_entry_price = orderbook.best_ask_price
                            elif outcome.price:
                                order_entry_price = outcome.price
                        else:  # SELL
                            if orderbook.best_bid_price:
                                order_entry_price = orderbook.best_bid_price
                            elif outcome.price:
                                order_entry_price = outcome.price
                    elif outcome.price:
                        order_entry_price = outcome.price

                    # Fallback to OHLCV close price if still at default
                    if order_entry_price == Decimal("0.5") and ohlcv_bars:
                        latest_bar = ohlcv_bars[-1]
                        bar_close = getattr(latest_bar, "close", None)
                        if bar_close is not None and float(bar_close) > 0:
                            order_entry_price = Decimal(str(bar_close))

                    # Force MARKET order type for slippage sensitivity analysis.
                    # LIMIT orders clamp fill price to the limit, neutralising slippage.
                    fill_order = order
                    if self.config.force_market_orders and order.order_type == OrderType.LIMIT:
                        fill_order = order.model_copy(update={'order_type': OrderType.MARKET})

                    fill_result = self.simulator.simulate_fill(
                        fill_order, orderbook, order_entry_price, timestamp=current_time
                    )

                    if not fill_result.trade:
                        funnel.fills_failed_no_trade += 1
                        logger.debug(
                            "fill_failed_no_trade",
                            order_id=order.id,
                            market_id=order.market_id,
                            order_type=order.order_type.value if order.order_type else "unknown",
                        )
                        continue

                    if fill_result.trade:
                        trade = fill_result.trade

                        # Track partial fills
                        if getattr(fill_result, "is_partial", False):
                            funnel.fills_partial += 1

                        # Calculate gas fee
                        gas_fee = self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0")
                        total_trade_fee = trade.fee + gas_fee

                        # Check if we have enough cash
                        trade_cost = trade.quantity * trade.price + total_trade_fee
                        if trade.side == OrderSide.BUY and trade_cost > cash:
                            funnel.fills_rejected_cash += 1
                            logger.debug(
                                "insufficient_cash",
                                trade_cost=str(trade_cost),
                                cash=str(cash),
                            )
                            continue

                        funnel.fills_executed += 1
                        # Update cash
                        if trade.side == OrderSide.BUY:
                            cash -= trade_cost
                        else:  # SELL
                            cash += (trade.quantity * trade.price) - total_trade_fee

                        # Update positions
                        position = self._update_position(
                            positions, trade, market, outcome
                        )

                        # Get Kelly fraction for this trade (from the order that generated it)
                        kelly_fraction = kelly_fractions_map.get(id(order)) if order else None
                        
                        # Record trade
                        trade_record = TradeRecord(
                            trade_id=trade.id or f"trade_{current_time.timestamp()}",
                            market_id=trade.market_id or "",
                            outcome_id=trade.outcome_id or "",
                            entry_time=current_time,
                            exit_time=None,  # Will be set on resolution
                            entry_price=trade.price,
                            exit_price=None,
                            quantity=trade.quantity,
                            side=trade.side.name,
                            pnl=Decimal("0"),  # Will be calculated on resolution
                            fee=total_trade_fee,  # Include gas fee in total fee
                            gas_fee=gas_fee,
                            is_winning=False,
                            kelly_fraction=kelly_fraction,
                            strategy_name=order.strategy_id if order else None,  # Track which strategy generated this trade
                            market_category=market.category or "unknown",
                        )
                        trades.append(trade_record)

                        # Update account equity (approximate with unrealized P&L)
                        account_equity = cash + self._calculate_positions_value(
                            positions, market_state
                        )

            # Check position exits (stop-loss, take-profit)
            if self.config.enable_stop_loss or self.config.enable_take_profit:
                cash = self._check_position_exits(
                    positions=positions,
                    trades=trades,
                    cash=cash,
                    current_time=current_time,
                    funnel=funnel,
                )
                account_equity = cash + self._calculate_final_positions_value(positions)

            # Check for bankruptcy (critical risk control)
            if not bankruptcy_triggered and (cash <= 0 or account_equity <= MIN_EQUITY_THRESHOLD):
                logger.critical(
                    "bankruptcy_detected_halting_backtest",
                    cash=str(cash),
                    account_equity=str(account_equity),
                    min_equity_threshold=str(MIN_EQUITY_THRESHOLD),
                    initial_capital=str(initial_capital),
                    current_time=current_time.isoformat(),
                    total_trades=len(trades),
                )
                funnel.rejection_reasons["bankruptcy"] = funnel.rejection_reasons.get("bankruptcy", 0) + 1
                bankruptcy_triggered = True
                break  # HALT BACKTEST - risk of ruin reached

            # Check for market resolutions
            for market in markets:
                # Skip if already resolved
                if market.id in resolved_markets:
                    continue
                    
                # Check if market should resolve at this time
                if _ensure_aware(market.resolution_date) and _ensure_aware(market.resolution_date) <= current_time:
                    # Load resolution data to ensure we have resolved_outcome_id
                    resolved_market = self.data_provider.load_resolutions(
                        market.id,
                        start_date,
                        end_date,
                        max_timestamp=current_time,
                    )
                    
                    if resolved_market and resolved_market.resolved_outcome_id:
                        # Use the resolved market data
                        market = resolved_market
                    
                    # Handle resolution
                    resolution_result = self._handle_market_resolution(
                        market,
                        positions,
                        trades,
                        performance_tracker,
                        current_time,
                    )

                    if resolution_result:
                        _, cash_from_resolution, resolution_pnl_delta = resolution_result
                        # BUGFIX: Add cash FIRST, then recalculate equity correctly
                        # Previously: account_equity = new_account_equity (which excluded existing cash!)
                        cash += cash_from_resolution  # Add cash from closing position
                        account_equity = cash + self._calculate_final_positions_value(positions)
                        resolution_pnl += resolution_pnl_delta
                        resolutions_processed += 1
                        resolved_markets.add(market.id)
                        # Update circuit breaker: consecutive losses per market
                        market_trades = [
                            t for t in trades
                            if t.market_id == market.id and t.exit_time is not None
                        ]
                        market_trades.sort(key=lambda t: t.entry_time)
                        consecutive = 0
                        for t in reversed(market_trades):
                            if getattr(t, "is_winning", True):
                                break
                            consecutive += 1
                        consecutive_losses_by_market[market.id] = consecutive

        # Force-close all remaining open positions at backtest end
        if self.config.close_positions_at_end:
            cash = self._close_all_positions(
                positions=positions,
                trades=trades,
                cash=cash,
                close_time=end_date,
                funnel=funnel,
            )

        # Calculate final metrics
        final_equity = cash + self._calculate_final_positions_value(positions)

        result = self.results_calculator.calculate_metrics(
            initial_capital=initial_capital,
            final_equity=final_equity,
            equity_curve=equity_curve,
            trades=trades,
            strategy_performance=performance_tracker._performances,
            start_date=start_date,
            end_date=end_date,
        )
        
        # Add resolution metrics
        result.resolutions_processed = resolutions_processed
        result.resolution_pnl = resolution_pnl

        # Attach signal funnel diagnostics
        result.signal_funnel = funnel
        funnel.log_summary(logger)

        # Fidelity warnings for strategies with sub-bar edge lifetimes
        result.validation_warnings.extend(
            self._check_strategy_fidelity(strategies)
        )
        for warning in result.validation_warnings:
            logger.warning("backtest_fidelity_warning", warning=warning)

        logger.info(
            "backtest_completed",
            final_equity=str(final_equity),
            total_return=str(result.total_return),
            total_trades=result.total_trades,
            resolutions_processed=resolutions_processed,
        )

        # Diagnostic log at WARNING level for Railway visibility (LOG_LEVEL=WARNING)
        logger.warning(
            "backtest_result_summary",
            initial_capital=str(initial_capital),
            final_equity=str(final_equity),
            total_trades=result.total_trades,
            sharpe_ratio=result.sharpe_ratio,
            win_rate=result.win_rate,
            resolutions_processed=resolutions_processed,
            # Full funnel metrics
            timestamps_visited=funnel.timestamps_visited,
            markets_evaluated=funnel.markets_evaluated,
            markets_skipped_inactive=funnel.markets_skipped_inactive,
            markets_skipped_no_state=funnel.markets_skipped_no_state,
            markets_with_data=funnel.markets_with_data,
            strategy_calls=funnel.strategy_calls,
            raw_signals=funnel.raw_signals_generated,
            raw_results_empty=funnel.raw_results_empty,
            signals_after_aggregation=funnel.signals_after_aggregation,
            signals_neutral=funnel.signals_neutral,
            signals_filtered_confidence=funnel.signals_filtered_confidence,
            orders_created=funnel.orders_created,
            fills_executed=funnel.fills_executed,
            rejection_reasons=str(dict(funnel.rejection_reasons)) if funnel.rejection_reasons else "{}",
            equity_curve_points=len(equity_curve),
            open_positions=len(positions),
            num_markets_loaded=len(markets),
        )

        return result

    # ------------------------------------------------------------------
    # Per-market backtesting
    # ------------------------------------------------------------------

    def run_backtest_per_market(
        self,
        strategies: list[BaseStrategy],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        markets: List[Market],
    ) -> dict[str, BacktestResult]:
        """Run independent backtests per market, sharing prefetched data.

        Prefetches all OHLCV / orderbook / outcome data for the full market
        set in a single batch, then runs ``run_backtest()`` once per market.
        Because ``prefetch_market_data()`` short-circuits when all requested
        IDs are already loaded, subsequent per-market calls skip the DB
        round-trip entirely.

        Each market gets a fresh capital pool, positions, and equity curve —
        the results are fully independent and can be used directly in the
        affinity matrix.

        Args:
            strategies: List of strategies to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Starting capital per market.
            markets: List of Market objects to test individually.

        Returns:
            Dict mapping market_id → BacktestResult.
        """
        if not markets:
            return {}

        # Bulk prefetch all markets' data once
        market_ids = [m.id for m in markets]
        try:
            self.data_provider.prefetch_market_data(
                market_ids=market_ids,
                start_date=start_date,
                end_date=end_date,
                timeframes=[self.config.timeframe],
            )
        except Exception as e:
            logger.warning(
                "per_market_prefetch_failed",
                error=str(e),
                market_count=len(markets),
            )

        results: dict[str, BacktestResult] = {}
        failed = 0

        for market in markets:
            try:
                # run_backtest() with a single-market override will skip the
                # prefetch (all data already loaded) and iterate only the
                # timestamps relevant to this market.
                result = self.run_backtest(
                    strategies=strategies,
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                    markets_override=[market],
                )
                results[market.id] = result
            except Exception as e:
                failed += 1
                logger.warning(
                    "per_market_backtest_failed",
                    market_id=market.id,
                    error=str(e),
                )

        logger.info(
            "per_market_backtest_complete",
            total=len(markets),
            succeeded=len(results),
            failed=failed,
        )

        return results

    # ------------------------------------------------------------------
    # Event-driven timeline helpers
    # ------------------------------------------------------------------

    def _build_event_timeline(
        self,
        markets: list[Market],
        start_date: datetime,
        end_date: datetime,
    ) -> list[datetime]:
        """Build a sorted timeline of timestamps where something interesting happens.

        Combines:
        1. Every unique OHLCV bar timestamp from the prefetch cache
        2. Market resolution dates (so resolutions fire at the correct time)
        3. Daily midnight timestamps (for consistent equity-curve sampling,
           which the Sharpe-ratio calculation relies on)

        Returns:
            Sorted, deduplicated list of timestamps in [start_date, end_date].
        """
        # Ensure start/end are tz-aware for all comparisons in this method
        start_date = _ensure_aware(start_date) or start_date
        end_date = _ensure_aware(end_date) or end_date

        ts_set: set[datetime] = set()

        # 1. Bar timestamps from prefetch (ensure all are tz-aware)
        bar_timestamps = self.data_provider.get_prefetched_bar_timestamps()
        ts_set.update(_ensure_aware(t) for t in bar_timestamps if t is not None)

        # 2. Market resolution dates
        for market in markets:
            res_date = _ensure_aware(market.resolution_date)
            if res_date and start_date <= res_date <= end_date:
                ts_set.add(res_date)

        # 3. Daily midnight timestamps for equity-curve regularity
        day = start_date.replace(hour=0, minute=0, second=0, microsecond=0)
        one_day = timedelta(days=1)
        while day <= end_date:
            ts_set.add(day)
            day += one_day

        # Always include the endpoints
        ts_set.add(start_date)
        ts_set.add(end_date)

        # Filter to [start_date, end_date] and sort
        timeline = sorted(t for t in ts_set if start_date <= t <= end_date)
        return timeline

    def _generate_timeline(
        self,
        markets: list[Market],
        start_date: datetime,
        end_date: datetime,
        timestep: timedelta,
    ):
        """Yield timestamps for the main backtest loop.

        When event-driven stepping is enabled AND prefetched data exists,
        yields only the timestamps where bar data, resolutions, or daily
        equity samples occur.  Otherwise falls back to the original
        fixed-step approach (same behavior as before this optimization).

        Yields:
            datetime timestamps in chronological order.
        """
        if (
            self.config.use_event_driven_stepping
            and self.data_provider._prefetched
        ):
            timeline = self._build_event_timeline(markets, start_date, end_date)

            # Compute what the fixed-step count would have been for logging
            fixed_step_count = int(
                (end_date - start_date).total_seconds()
                / max(1, timestep.total_seconds())
            ) + 1

            logger.info(
                "event_driven_timeline_built",
                event_timestamps=len(timeline),
                fixed_step_equivalent=fixed_step_count,
                compression_ratio=round(
                    fixed_step_count / max(1, len(timeline)), 1
                ),
            )

            yield from timeline
        else:
            current = start_date
            while current <= end_date:
                yield current
                current += timestep

    def _build_market_data(
        self,
        market: Market,
        outcomes: list,
        ohlcv_bars: list,
        orderbook: Optional,
        current_time: datetime,
    ) -> MarketData:
        """Build MarketData object from historical data.

        Args:
            market: Market object.
            outcomes: List of outcomes.
            ohlcv_bars: OHLCV bars up to current time.
            orderbook: Current orderbook snapshot.
            current_time: Current timestamp.

        Returns:
            MarketData object.
        """
        import pandas as pd

        # Convert OHLCV bars to DataFrame (skip None or bars with None timestamp)
        # Truncate to last N bars for performance — strategies use 20-50 bar
        # lookbacks; passing 4000+ bars per call is the #1 speed bottleneck.
        bars_for_df = ohlcv_bars
        if (
            self.config.max_ohlcv_bars > 0
            and ohlcv_bars
            and len(ohlcv_bars) > self.config.max_ohlcv_bars
        ):
            bars_for_df = ohlcv_bars[-self.config.max_ohlcv_bars:]

        ohlcv_df = None
        if bars_for_df:
            data = []
            for bar in bars_for_df:
                if bar is None or getattr(bar, "timestamp", None) is None:
                    continue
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
                ohlcv_df = pd.DataFrame(data)
                ohlcv_df = ohlcv_df.sort_values("timestamp")
                ohlcv_df = ohlcv_df.set_index("timestamp")

        # OHLCV orderbook proxy: derive orderbook when real data unavailable.
        # The proxy provides conservative estimates (wider spreads, lower depth
        # than reality) which penalises the backtest — avoiding false confidence.
        orderbook_is_proxy = False
        if (
            orderbook is None
            and self._ohlcv_proxy is not None
            and ohlcv_bars
            and len(ohlcv_bars) >= self.config.ohlcv_proxy_min_bars
        ):
            proxy_snapshot = self._build_proxy_orderbook(
                market.id, ohlcv_bars, outcomes, current_time,
            )
            if proxy_snapshot is not None:
                orderbook = proxy_snapshot
                orderbook_is_proxy = True

        # Calculate factors if enabled (Phase 2+ strategies)
        factors = None
        if self.config.enable_factors and outcomes:
            primary_outcome = outcomes[0]

            # Try to get from cache first
            if self.factor_cache:
                factors = self.factor_cache.get(market.id, primary_outcome.id, current_time)

            # If not cached, calculate
            if factors is None:
                try:
                    import asyncio
                    from polytrader.core.models_polymarket import Market as MarketModel

                    # Get the full market model from database for factor calculation
                    # Note: The 'market' parameter is a lightweight Market object.
                    # FactorCalculator needs the full MarketModel with relationships.
                    db_market = None
                    with self.database.session() as session:
                        db_market = session.query(MarketModel).filter_by(condition_id=market.id).first()

                    if db_market:
                        # Run async factor calculation in sync context
                        factor_calc = self._get_factor_calculator()

                        try:
                            # Try to get running event loop
                            loop = asyncio.get_event_loop()
                            if loop.is_running():
                                # We're already in an async context, can't use run_until_complete
                                # Create a new task instead
                                factors = None  # Skip for now if we're in an event loop
                            else:
                                factors = loop.run_until_complete(
                                    factor_calc.calculate_factors(
                                        market=db_market,
                                        outcome_id=primary_outcome.id,
                                        reference_date=current_time,
                                        include_phase2_factors=True,
                                    )
                                )
                        except RuntimeError:
                            # No event loop, create one
                            factors = asyncio.run(
                                factor_calc.calculate_factors(
                                    market=db_market,
                                    outcome_id=primary_outcome.id,
                                    reference_date=current_time,
                                    include_phase2_factors=True,
                                )
                            )

                        # Cache the result
                        if factors and self.factor_cache:
                            self.factor_cache.put(market.id, primary_outcome.id, current_time, factors)

                except Exception as e:
                    logger = get_logger(__name__)
                    logger.warning(
                        "factor_calculation_failed",
                        market_id=market.id,
                        error=str(e),
                        timestamp=current_time,
                    )
                    factors = None

        return MarketData(
            market=market,
            ohlcv=ohlcv_df,
            orderbook=orderbook,
            orderbook_is_proxy=orderbook_is_proxy,
            orderbook_snapshot=orderbook,  # Point-in-time snapshot for orderflow strategies
            timestamp=current_time,
            all_outcomes=outcomes,  # CRITICAL: Required for strategies to generate signals
            factors=factors,  # Phase 2+ computed factors
        )

    def _build_proxy_orderbook(
        self,
        market_id: str,
        ohlcv_bars: list,
        outcomes: list,
        current_time: datetime,
    ) -> Optional["OrderbookSnapshot"]:
        """Build an OrderbookSnapshot from OHLCV proxy metrics.

        Returns None if proxy confidence is below the configured threshold.
        All estimates are intentionally conservative:
        - Spread is high-low range (wider than true bid-ask → penalises backtest).
        - Depth is volume_ma / 10 (most orderbook-dependent strategies
          require $5K+ depth and will naturally filter out thin markets).
        """
        from polytrader.core.models_polymarket import OrderbookSnapshot

        if not ohlcv_bars:
            return None

        # Use outcome_id from bar data or first outcome
        outcome_id = getattr(ohlcv_bars[0], "outcome_id", None) or ""
        if not outcome_id and outcomes:
            outcome_id = getattr(outcomes[0], "id", "") or ""

        metrics = self._ohlcv_proxy.get_metrics(market_id, outcome_id, ohlcv_bars)
        if not metrics or metrics.confidence < self.config.ohlcv_proxy_min_confidence:
            return None

        close_price = ohlcv_bars[-1].close
        half_spread = metrics.estimated_spread / Decimal("2")

        # Clamp to [0, 1]: prediction market prices are probabilities
        bid_price = max(Decimal("0"), min(Decimal("1"), close_price - half_spread))
        ask_price = max(Decimal("0"), min(Decimal("1"), close_price + half_spread))
        midpoint = (bid_price + ask_price) / Decimal("2")
        actual_spread = ask_price - bid_price

        # Conservative depth: volume_ma / 10, split by buy/sell pressure.
        # This deliberately under-estimates depth so strategies that
        # require real liquidity (spread_capture @ $5K) won't fire.
        raw_depth = metrics.volume_ma / Decimal("10")
        buy_frac = Decimal(str(max(0.01, min(0.99, metrics.estimated_buy_pressure))))
        bid_depth = raw_depth * buy_frac
        ask_depth = raw_depth * (Decimal("1") - buy_frac)
        total_depth = bid_depth + ask_depth
        imbalance = float(bid_depth / ask_depth) if ask_depth > 0 else None

        try:
            return OrderbookSnapshot(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=current_time,
                best_bid_price=bid_price,
                best_bid_size=bid_depth,
                best_ask_price=ask_price,
                best_ask_size=ask_depth,
                midpoint=midpoint,
                spread=actual_spread,
                bids=[{"price": float(bid_price), "size": float(bid_depth)}],
                asks=[{"price": float(ask_price), "size": float(ask_depth)}],
                bid_depth=bid_depth,
                ask_depth=ask_depth,
                total_depth=total_depth,
                imbalance_ratio=imbalance,
            )
        except Exception as e:
            logger.debug(
                "proxy_orderbook_creation_failed",
                error=str(e),
                market_id=market_id,
            )
            return None

    def _update_position(
        self,
        positions: dict[str, Position],
        trade: Trade,
        market: Market,
        outcome,
    ) -> Position:
        """Update position after trade execution.

        Args:
            positions: Dictionary of positions by market_id.
            trade: Executed trade.
            market: Market object.
            outcome: Outcome object.

        Returns:
            Updated position.
        """
        market_id = trade.market_id or market.id
        outcome_id = trade.outcome_id or ""
        # Use (market_id, outcome_id) tuple as key to support multiple outcomes per market
        pos_key = (market_id, outcome_id)

        if pos_key not in positions:
            positions[pos_key] = Position(
                market_id=market_id,
                outcome_id=outcome_id,
                quantity=Decimal("0"),
                entry_price=None,
                current_price=trade.price,
            )

        position = positions[pos_key]

        # Update quantity
        if trade.side == OrderSide.BUY:
            position.quantity += trade.quantity
            if position.outcome_token_quantity is None:
                position.outcome_token_quantity = Decimal("0")
            position.outcome_token_quantity += trade.quantity
        else:  # SELL
            position.quantity -= trade.quantity
            if position.outcome_token_quantity is None:
                position.outcome_token_quantity = Decimal("0")
            position.outcome_token_quantity -= trade.quantity

        # Update entry price (weighted average).
        # Use the pre-update quantity for the averaging calculation:
        #   old_qty = position.quantity before this trade was applied
        if trade.side == OrderSide.BUY:
            old_qty = position.quantity - trade.quantity  # undo the add
        else:
            old_qty = position.quantity + trade.quantity  # undo the subtract

        if position.entry_price is None or old_qty == 0:
            # First fill or position was flat → entry price is simply this trade's price
            position.entry_price = trade.price
        else:
            # Same-direction fill → weighted average
            # Opposite-direction → reset if position flipped, else shrink
            same_direction = (old_qty > 0 and trade.side == OrderSide.BUY) or (
                old_qty < 0 and trade.side == OrderSide.SELL
            )
            if same_direction:
                total_cost = (position.entry_price * abs(old_qty)) + (
                    trade.price * trade.quantity
                )
                new_abs_qty = abs(old_qty) + trade.quantity
                if new_abs_qty > 0:
                    position.entry_price = total_cost / new_abs_qty
            else:
                # Reducing or flipping: if position flipped, reset entry price
                if (old_qty > 0 and position.quantity < 0) or (
                    old_qty < 0 and position.quantity > 0
                ):
                    position.entry_price = trade.price
                # If just reducing (not flipping), keep original entry price

        position.current_price = trade.price
        position.updated_at = trade.timestamp

        return position

    def _calculate_positions_value(
        self,
        positions: dict[str, Position],
        market_state: dict,
    ) -> Decimal:
        """Calculate total value of all positions.

        Args:
            positions: Dictionary of positions.
            market_state: Current market state.

        Returns:
            Total positions value.
        """
        total_value = Decimal("0")

        for position in positions.values():
            if position.current_price and position.quantity:
                # For Polymarket, use outcome_token_quantity
                qty = position.outcome_token_quantity or position.quantity
                total_value += qty * position.current_price

        return total_value

    def _calculate_final_positions_value(
        self,
        positions: dict[str, Position],
    ) -> Decimal:
        """Calculate final value of unresolved positions.

        Args:
            positions: Dictionary of positions.

        Returns:
            Total positions value.
        """
        total_value = Decimal("0")

        for position in positions.values():
            if position.current_price and position.quantity:
                qty = position.outcome_token_quantity or position.quantity
                total_value += qty * position.current_price

        return total_value

    def _check_position_exits(
        self,
        positions: dict[str, Position],
        trades: list[TradeRecord],
        cash: Decimal,
        current_time: datetime,
        funnel: SignalFunnelTracer,
    ) -> Decimal:
        """Check open positions for stop-loss and take-profit exits.

        Iterates all open positions, computes unrealized P&L as a fraction
        of entry price, and closes positions that breach the configured
        stop-loss or take-profit thresholds.

        Args:
            positions: Open positions by market_id.
            trades: Trade record list (exit info updated in-place).
            cash: Current cash balance.
            current_time: Current simulation timestamp.
            funnel: Signal funnel tracer for counter updates.

        Returns:
            Updated cash balance after closing exited positions.
        """
        to_close: list[tuple[tuple, Position, str]] = []  # pos_key is now a tuple

        for pos_key, position in positions.items():
            if position.quantity == 0:
                continue
            if position.entry_price is None or position.current_price is None:
                continue

            entry = position.entry_price
            current = position.current_price

            # Unrealized P&L as fraction of entry
            if entry <= 0:
                continue
            if position.quantity > 0:  # LONG
                pnl_frac = float((current - entry) / entry)
            else:  # SHORT
                pnl_frac = float((entry - current) / entry)

            # Stop-loss triggers first (most urgent)
            if self.config.enable_stop_loss and pnl_frac <= -self.config.stop_loss_pct:
                to_close.append((pos_key, position, "stop_loss"))
            elif self.config.enable_take_profit and pnl_frac >= self.config.take_profit_pct:
                to_close.append((pos_key, position, "take_profit"))

        for pos_key, position, exit_reason in to_close:
            market_id, outcome_id = pos_key  # Unpack tuple
            cash = self._close_position(
                market_id, outcome_id, position, trades, cash, current_time, funnel, exit_reason,
            )
            del positions[pos_key]

        return cash

    def _close_all_positions(
        self,
        positions: dict[str, Position],
        trades: list[TradeRecord],
        cash: Decimal,
        close_time: datetime,
        funnel: SignalFunnelTracer,
    ) -> Decimal:
        """Force-close all open positions at backtest end.

        Args:
            positions: Open positions by market_id.
            trades: Trade record list (exit info updated in-place).
            cash: Current cash balance.
            close_time: Timestamp for the forced close.
            funnel: Signal funnel tracer for counter updates.

        Returns:
            Updated cash balance.
        """
        pos_keys = list(positions.keys())
        for pos_key in pos_keys:
            position = positions[pos_key]
            if position.quantity == 0:
                continue
            if position.current_price is None:
                continue
            market_id, outcome_id = pos_key  # Unpack tuple
            cash = self._close_position(
                market_id, outcome_id, position, trades, cash, close_time, funnel, "end_of_backtest",
            )
            del positions[pos_key]

        return cash

    def _close_position(
        self,
        market_id: str,
        outcome_id: str,
        position: Position,
        trades: list[TradeRecord],
        cash: Decimal,
        exit_time: datetime,
        funnel: SignalFunnelTracer,
        exit_reason: str,
    ) -> Decimal:
        """Close a single position, updating trades and cash.

        Args:
            market_id: Market identifier.
            outcome_id: Outcome identifier.
            position: Position to close.
            trades: Trade records to update with exit info.
            cash: Current cash balance.
            exit_time: Timestamp of the close.
            funnel: Signal funnel tracer.
            exit_reason: One of "stop_loss", "take_profit", "end_of_backtest".

        Returns:
            Updated cash balance.
        """
        exit_price = position.current_price
        entry_price = position.entry_price or Decimal("0")
        qty = abs(position.outcome_token_quantity or position.quantity)

        # Calculate fees for the closing trade
        if self.config.fee_model == "profit_based" and self.config.enable_fees:
            # Polymarket model: fee on profits only
            if position.quantity > 0:  # LONG
                gross_profit = (exit_price - entry_price) * qty
            else:  # SHORT
                gross_profit = (entry_price - exit_price) * qty
            fee = max(Decimal("0"), gross_profit) * self.config.fee_rate
        else:
            fee = qty * exit_price * self.config.fee_rate if self.config.enable_fees else Decimal("0")
        gas = self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0")

        # Update original trade records with exit info
        # CRITICAL: Match by both market_id AND outcome_id to avoid cross-outcome contamination
        for trade_record in trades:
            if (trade_record.market_id == market_id and
                getattr(trade_record, 'outcome_id', None) == outcome_id and
                trade_record.exit_time is None):
                trade_record.exit_time = exit_time
                trade_record.exit_price = exit_price
                trade_qty = trade_record.quantity
                if trade_record.side == "BUY":
                    trade_record.pnl = (exit_price - trade_record.entry_price) * trade_qty
                else:
                    trade_record.pnl = (trade_record.entry_price - exit_price) * trade_qty
                trade_record.is_winning = trade_record.pnl > 0
                # Deduct closing fees from this trade's PnL
                trade_record.fee += fee + gas

        # Update cash — receive proceeds minus fees
        cash += qty * exit_price - fee - gas

        # Update funnel counter
        if exit_reason == "stop_loss":
            funnel.exits_stop_loss += 1
        elif exit_reason == "take_profit":
            funnel.exits_take_profit += 1
        elif exit_reason == "end_of_backtest":
            funnel.exits_end_of_backtest += 1

        return cash

    def _handle_market_resolution(
        self,
        market: Market,
        positions: dict[str, Position],
        trades: list[TradeRecord],
        performance_tracker: StrategyPerformanceTracker,
        resolution_time: datetime,
    ) -> Optional[tuple[Decimal, Decimal, Decimal]]:
        """Handle market resolution and calculate realized P&L.

        Args:
            market: Resolved market.
            positions: Dictionary of positions.
            trades: List of trades.
            performance_tracker: Performance tracker.
            resolution_time: Resolution timestamp.

        Returns:
            Tuple of (new_account_equity, new_cash, resolution_pnl) or None if no positions.
        """
        market_id = market.id

        # Find all positions for this market (may have multiple outcomes)
        market_positions = [(pos_key, pos) for pos_key, pos in positions.items() if pos_key[0] == market_id]

        if not market_positions:
            return None

        # For now, handle the first position found (multi-outcome resolution is complex)
        # TODO: Properly handle multi-outcome market resolution
        pos_key, position = market_positions[0]
        _, outcome_id = pos_key

        if position.quantity == 0:
            return None

        # Determine resolution price
        # Winning outcome = $1, losing outcome = $0
        resolution_price = Decimal("0")
        if market.resolved_outcome_id and position.outcome_id:
            if market.resolved_outcome_id == position.outcome_id:
                resolution_price = Decimal("1")  # Winning outcome
            else:
                resolution_price = Decimal("0")  # Losing outcome

        # Calculate P&L
        if position.entry_price:
            qty = position.outcome_token_quantity or position.quantity
            pnl = (resolution_price - position.entry_price) * qty

            # Update trades with exit information
            for trade_record in trades:
                if (
                    trade_record.market_id == market_id
                    and trade_record.exit_time is None
                ):
                    trade_record.exit_time = resolution_time
                    trade_record.exit_price = resolution_price
                    # Calculate PnL for THIS specific trade (not position-level pnl)
                    if trade_record.entry_price:
                        trade_qty = getattr(trade_record, 'quantity', Decimal("0"))
                        if trade_record.side == "BUY":
                            trade_pnl = (resolution_price - trade_record.entry_price) * trade_qty
                        else:  # SELL
                            trade_pnl = (trade_record.entry_price - resolution_price) * trade_qty
                        trade_record.pnl = trade_pnl
                        trade_record.is_winning = trade_pnl > 0
                    else:
                        trade_record.pnl = pnl  # Fallback to position pnl
                        trade_record.is_winning = pnl > 0
                    
                    # Calculate CLV (Closing Line Value)
                    if trade_record.entry_price and trade_record.entry_price > 0:
                        if trade_record.side == "BUY":
                            clv = (resolution_price - trade_record.entry_price) / trade_record.entry_price
                        else:  # SELL
                            clv = (trade_record.entry_price - resolution_price) / trade_record.entry_price
                        trade_record.clv = clv

            # Create TradeOutcome for performance tracking
            from polytrader.core.models import Signal
            from polytrader.core.types import SignalDirection

            # Find the original signal from trades
            original_signal = None
            for trade_record in trades:
                if trade_record.market_id == market_id and trade_record.exit_time is None:
                    # Create a placeholder signal for the outcome
                    original_signal = Signal(
                        market_id=market_id,
                        outcome_id=position.outcome_id or "",
                        direction=SignalDirection.LONG,  # Placeholder
                        strength=0.5,
                    )
                    break

            if not original_signal:
                original_signal = Signal(
                    market_id=market_id,
                    outcome_id=position.outcome_id or "",
                    direction=SignalDirection.LONG,
                    strength=0.5,
                )

            outcome = TradeOutcome(
                market_id=market_id,
                outcome_id=position.outcome_id or "",
                signal=original_signal,
                entry_price=float(position.entry_price),
                exit_price=float(resolution_price),
                pnl=float(pnl),
                was_profitable=pnl > 0,
            )

            # Record outcome (need to find strategy name from trades)
            strategy_name = None
            for trade_record in trades:
                if trade_record.market_id == market_id:
                    strategy_name = trade_record.strategy_name
                    break

            if strategy_name:
                performance_tracker.record_trade_outcome(strategy_name, outcome)

            # Update cash (close position)
            qty = position.outcome_token_quantity or position.quantity

            # Apply profit-based fee at resolution
            resolution_fee = Decimal("0")
            if self.config.fee_model == "profit_based" and self.config.enable_fees:
                resolution_fee = max(Decimal("0"), pnl) * self.config.fee_rate
            gas = self.config.gas_fee_per_trade if self.config.enable_gas_fees else Decimal("0")
            cash_from_resolution = qty * resolution_price - resolution_fee - gas
            
            # Calculate new account equity (remaining positions + cash from resolution)
            # Note: We return cash_from_resolution which the caller will add to cash balance
            remaining_positions_value = self._calculate_final_positions_value(positions)
            new_account_equity = cash_from_resolution + remaining_positions_value

            # Remove position
            del positions[pos_key]

            return (new_account_equity, cash_from_resolution, pnl)

        return None

    def _create_empty_result(
        self,
        initial_capital: Decimal,
        start_date: datetime,
        end_date: datetime,
        strategies: list[BaseStrategy],
    ) -> BacktestResult:
        """Create empty result when no markets found.

        Args:
            initial_capital: Initial capital.
            start_date: Start date.
            end_date: End date.
            strategies: List of strategies.

        Returns:
            Empty BacktestResult.
        """
        return BacktestResult(
            initial_capital=initial_capital,
            final_equity=initial_capital,
            total_return=Decimal("0"),
            total_return_pct=0.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate=0.0,
            total_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            total_fees=Decimal("0"),
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            max_drawdown=Decimal("0"),
            max_drawdown_pct=0.0,
            profit_factor=0.0,
            average_win=Decimal("0"),
            average_loss=Decimal("0"),
            start_date=start_date,
            end_date=end_date,
            strategies_tested=[s.name for s in strategies],
        )

    # Timeframe ordering for fidelity comparisons (value = minutes)
    _TIMEFRAME_MINUTES = {
        Timeframe.TICK: 0,
        Timeframe.SECOND_1: 1 / 60,
        Timeframe.SECOND_5: 5 / 60,
        Timeframe.SECOND_15: 0.25,
        Timeframe.SECOND_30: 0.5,
        Timeframe.MINUTE_1: 1,
        Timeframe.MINUTE_5: 5,
        Timeframe.MINUTE_15: 15,
        Timeframe.MINUTE_30: 30,
        Timeframe.HOUR_1: 60,
        Timeframe.HOUR_4: 240,
        Timeframe.HOUR_12: 720,
        Timeframe.DAY_1: 1440,
        Timeframe.WEEK_1: 10080,
        Timeframe.MONTH_1: 43200,
    }

    # Strategies with sub-minute edge lifetimes that require high-resolution data.
    # Maps name substring -> (minimum timeframe, edge description).
    _LOW_FIDELITY_STRATEGIES: dict[str, tuple[Timeframe, str]] = {
        "spread_capture": (Timeframe.MINUTE_1, "market-making with minute-level spread dynamics"),
        "liquidity_farming": (Timeframe.MINUTE_1, "liquidity provision with minute-level fills"),
        "statistical_arbitrage": (Timeframe.MINUTE_5, "probability-sum arb with 7-minute half-life"),
        "imbalance_reversion": (Timeframe.MINUTE_1, "orderbook imbalance with 1-minute half-life"),
    }

    def _check_strategy_fidelity(
        self,
        strategies: list[BaseStrategy],
    ) -> list[str]:
        """Check if strategies have edge lifetimes shorter than the backtest timeframe.

        Returns a list of warning strings for strategies whose edge decays
        faster than the OHLCV bar resolution can capture.
        """
        warnings: list[str] = []
        config_minutes = self._TIMEFRAME_MINUTES.get(self.config.timeframe, 60)

        for strategy in strategies:
            for name_pattern, (min_tf, description) in self._LOW_FIDELITY_STRATEGIES.items():
                if name_pattern in strategy.name:
                    min_minutes = self._TIMEFRAME_MINUTES.get(min_tf, 1)
                    if config_minutes > min_minutes:
                        warnings.append(
                            f"{strategy.name} ({description}) requires "
                            f"{min_tf.value} resolution but backtest uses "
                            f"{self.config.timeframe.value}. "
                            f"Results are unreliable — validate via paper trading only."
                        )
                    break

        return warnings
