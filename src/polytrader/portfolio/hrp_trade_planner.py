"""
HRP-Enhanced Trade Planner.

Wraps the existing TradePlanner with HRP portfolio optimization to provide
portfolio-level diversification and risk management.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position, Signal
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.portfolio.category_diversification import CategoryDiversificationFilter
from polytrader.portfolio.hrp_engine import HRPEngine
from polytrader.portfolio.models import PortfolioConstraints
from polytrader.portfolio.optimizer_service import PortfolioOptimizerService
from polytrader.portfolio.rebalancing_manager import RebalancingManager
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)


class HRPTradePlanner:
    """
    HRP-Enhanced Trade Planner.
    
    Integrates Hierarchical Risk Parity (HRP) portfolio optimization with
    the existing trade planning infrastructure. Provides:
    - Portfolio-level diversification
    - Category exposure limits
    - Smart rebalancing
    - Correlation-aware position sizing
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        enable_hrp: bool = True,
        hrp_config: Optional[dict] = None,
        entry_timing_optimizer=None,
        **trade_planner_kwargs,
    ):
        """Initialize HRP-enhanced trade planner.
        
        Args:
            database: Database instance.
            enable_hrp: Whether to use HRP optimization (default: True).
            hrp_config: HRP configuration dict (uses defaults if None).
            entry_timing_optimizer: Optional EntryTimingOptimizer for Agent 08 (ENTER/WAIT/SKIP).
            **trade_planner_kwargs: Passed to TradePlanner (e.g. enable_unified_signals, orderbook_analyzer).
        """
        self.database = database or get_database()
        self.enable_hrp = enable_hrp
        
        # Initialize base trade planner (with Agent 08 timing when provided)
        planner_kwargs = dict(database=self.database, **trade_planner_kwargs)
        if entry_timing_optimizer is not None:
            planner_kwargs["entry_timing_optimizer"] = entry_timing_optimizer
        self.base_planner = TradePlanner(**planner_kwargs)
        
        # Initialize HRP components if enabled
        if self.enable_hrp:
            self._initialize_hrp_components(hrp_config or {})
        else:
            logger.info("hrp_disabled", message="Using base trade planner without HRP")
    
    def _initialize_hrp_components(self, config: dict):
        """Initialize HRP portfolio optimization components.
        
        Args:
            config: HRP configuration dictionary.
        """
        # Kelly engine components (reuse from base planner if available)
        # The base planner already has a kelly_engine that we can reuse
        if hasattr(self.base_planner, 'kelly_engine') and self.base_planner.kelly_engine:
            self.kelly_engine = self.base_planner.kelly_engine
            self.kelly_config = self.kelly_engine.config if hasattr(self.kelly_engine, 'config') else KellyConfig()
        else:
            # Fallback: create our own (needs risk_manager from base planner)
            self.kelly_config = KellyConfig()
            self.kelly_engine = KellyBetSizingEngine(
                config=self.kelly_config,
                risk_manager=self.base_planner.risk_manager,
                performance_tracker=getattr(self.base_planner, 'performance_tracker', None),
            )
        self.correlation_estimator = CorrelationEstimator(self.kelly_config)
        
        # HRP components
        self.hrp_engine = HRPEngine()
        
        # Portfolio constraints from config
        hrp_settings = config.get('hrp', {})
        self.constraints = PortfolioConstraints(
            min_weight=hrp_settings.get('min_weight', 0.02),
            max_weight=hrp_settings.get('max_weight', 0.25),
        )
        
        # Portfolio optimizer service
        self.portfolio_optimizer = PortfolioOptimizerService(
            hrp_engine=self.hrp_engine,
            correlation_estimator=self.correlation_estimator,
            kelly_engine=self.kelly_engine,
            constraints=self.constraints,
        )
        
        # Category diversification filter
        category_limits = config.get('category_limits', {})
        self.category_filter = CategoryDiversificationFilter(
            max_category_exposure=category_limits,
            default_max_exposure=category_limits.get('default', 0.40),
        )
        
        # Rebalancing manager
        rebalancing_config = config.get('rebalancing', {})
        self.rebalancing_manager = RebalancingManager(
            rebalance_interval_days=rebalancing_config.get('interval_days', 7),
            variance_threshold=rebalancing_config.get('variance_threshold', 0.20),
            drift_threshold=rebalancing_config.get('drift_threshold', 0.10),
        )
        
        # State tracking
        self._last_allocation = None
        
        logger.info(
            "hrp_components_initialized",
            min_weight=self.constraints.min_weight,
            max_weight=self.constraints.max_weight,
            rebalance_interval=self.rebalancing_manager.rebalance_interval,
        )
    
    async def plan_trades(
        self,
        account_equity: Decimal,
        max_trades: int = 10,
        min_signal_strength: float = 0.6,
    ) -> list[Order]:
        """Plan trades with optional HRP portfolio optimization.
        
        Workflow:
        1. Check if rebalancing is needed (HRP only)
        2. Generate signals using base planner
        3. If HRP enabled: Optimize portfolio allocation
        4. If HRP enabled: Apply category limits
        5. Adjust order sizes based on HRP weights
        6. Return final orders
        
        Args:
            account_equity: Current account equity.
            max_trades: Maximum number of trades.
            min_signal_strength: Minimum signal strength.
        
        Returns:
            List of planned orders (with HRP-adjusted sizes if enabled).
        """
        if not self.enable_hrp:
            # HRP disabled, use base planner
            return await self.base_planner.plan_trades(
                account_equity=account_equity,
                max_trades=max_trades,
                min_signal_strength=min_signal_strength,
            )
        
        logger.info(
            "hrp_trade_planning_started",
            account_equity=float(account_equity),
            max_trades=max_trades,
        )
        
        # Get current positions
        current_positions = self._get_current_positions()
        
        # Calculate current portfolio variance for rebalancing decision
        current_variance = self._calculate_portfolio_variance(current_positions)
        
        # Step 1: Check if rebalancing is needed
        should_rebalance, rebalance_reason = self.rebalancing_manager.should_rebalance(
            current_positions=current_positions,
            target_allocation=self._last_allocation,
            current_portfolio_variance=current_variance,
        )
        
        if not should_rebalance:
            logger.info(
                "hrp_rebalancing_skipped",
                reason="within_thresholds",
                days_since_last=self._days_since_last_rebalance(),
            )
            # No rebalancing needed, return empty (maintain current positions)
            return []
        
        logger.info(
            "hrp_rebalancing_triggered",
            reason=rebalance_reason,
        )
        
        # Step 2: Generate signals using base planner
        # Note: Base planner returns orders, we need signals for HRP
        # So we'll need to extract signals from the planner
        base_orders = await self.base_planner.plan_trades(
            account_equity=account_equity,
            max_trades=max_trades * 2,  # Get more candidates for HRP to optimize
            min_signal_strength=min_signal_strength,
        )
        
        if not base_orders:
            logger.info("hrp_no_signals", message="Base planner returned no orders")
            return []
        
        # Convert orders to signals for HRP optimization
        signals, markets = self._extract_signals_from_orders(base_orders)
        
        if not signals:
            logger.info("hrp_no_valid_signals")
            return []
        
        # Step 3: Optimize portfolio using HRP
        try:
            allocation = self._optimize_portfolio_async_wrapper(
                signals=signals,
                markets=markets,
                current_positions=current_positions,
                bankroll=account_equity,
            )
        except Exception as e:
            logger.error(
                "hrp_optimization_failed",
                error=str(e),
                falling_back_to_base=True,
            )
            # Fall back to base planner if HRP fails
            return base_orders[:max_trades]
        
        # Step 4: Apply category limits
        filtered_allocation = self.category_filter.apply_category_limits(
            allocation=allocation,
            markets=markets,
        )
        
        # Validate category exposures
        is_valid, violations = self.category_filter.validate_exposures(
            filtered_allocation,
            markets,
        )
        
        if not is_valid:
            logger.warning(
                "hrp_category_violations",
                violations=violations,
            )
        
        # Step 5: Convert allocation to orders
        hrp_orders = self._allocation_to_orders(
            allocation=filtered_allocation,
            base_orders=base_orders,
            markets=markets,
            max_trades=max_trades,
        )
        
        # Step 6: Record rebalance
        # Use the current variance calculated earlier (post-rebalance variance would need
        # to simulate the new positions, so we use current as baseline)
        self.rebalancing_manager.record_rebalance(
            allocation=filtered_allocation,
            portfolio_variance=current_variance,
        )
        self._last_allocation = filtered_allocation
        
        logger.info(
            "hrp_trade_planning_complete",
            n_orders=len(hrp_orders),
            total_size=float(filtered_allocation.total_size),
            n_categories=len(filtered_allocation.get_category_weights()),
        )
        
        return hrp_orders
    
    def _get_current_positions(self) -> list[Position]:
        """Get all active positions from database.
        
        Returns:
            List of active positions.
        """
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            return position_repo.get_all_active_positions()
    
    def _calculate_portfolio_variance(
        self,
        positions: list[Position],
        lookback_days: int = 30,
    ) -> Optional[float]:
        """Calculate portfolio variance from position returns.
        
        Computes weighted portfolio returns based on position values and
        their historical price movements, then calculates variance.
        
        Args:
            positions: List of current positions.
            lookback_days: Number of days of history to use.
            
        Returns:
            Portfolio variance as float, or None if insufficient data.
        """
        import numpy as np
        
        if not positions:
            return None
        
        # Get market IDs from positions
        market_ids = [p.market_id for p in positions if p.market_id]
        if not market_ids:
            return None
        
        # Load price history for position markets
        price_history = self._get_price_history(market_ids, lookback_days)
        
        if not price_history:
            logger.debug("portfolio_variance_no_price_history")
            return None
        
        # Calculate portfolio weights based on position values
        portfolio_weights: dict[str, float] = {}
        total_value = Decimal("0")
        
        for position in positions:
            if position.market_id and position.current_price and position.quantity:
                value = abs(position.current_price * position.quantity)
                total_value += value
        
        if total_value == 0:
            return None
        
        for position in positions:
            if position.market_id and position.current_price and position.quantity:
                value = abs(position.current_price * position.quantity)
                portfolio_weights[position.market_id] = float(value / total_value)
        
        # Calculate returns for each market
        market_returns: dict[str, list[float]] = {}
        
        for market_id, prices in price_history.items():
            if market_id not in portfolio_weights:
                continue
            
            if len(prices) < 2:
                continue
            
            # Calculate log returns
            returns = []
            for i in range(1, len(prices)):
                prev_price = prices[i - 1][1]
                curr_price = prices[i][1]
                if prev_price > 0:
                    returns.append(np.log(curr_price / prev_price))
            
            if returns:
                market_returns[market_id] = returns
        
        if not market_returns:
            return None
        
        # Find common time range (use shortest return series)
        min_length = min(len(r) for r in market_returns.values())
        if min_length < 10:
            return None
        
        # Truncate all return series to same length
        for market_id in market_returns:
            market_returns[market_id] = market_returns[market_id][-min_length:]
        
        # Calculate weighted portfolio returns
        portfolio_returns = []
        
        for t in range(min_length):
            portfolio_return = 0.0
            total_weight = 0.0
            
            for market_id, weight in portfolio_weights.items():
                if market_id in market_returns:
                    portfolio_return += weight * market_returns[market_id][t]
                    total_weight += weight
            
            if total_weight > 0:
                portfolio_returns.append(portfolio_return / total_weight)
        
        if len(portfolio_returns) < 10:
            return None
        
        # Calculate variance
        variance = float(np.var(portfolio_returns))
        
        logger.debug(
            "portfolio_variance_calculated",
            n_positions=len(positions),
            n_markets_with_data=len(market_returns),
            n_observations=len(portfolio_returns),
            variance=variance,
        )
        
        return variance
    
    def _days_since_last_rebalance(self) -> Optional[int]:
        """Get days since last rebalance."""
        if not self.rebalancing_manager._last_rebalance:
            return None
        
        delta = datetime.now(timezone.utc) - self.rebalancing_manager._last_rebalance
        return delta.days
    
    def _extract_signals_from_orders(
        self,
        orders: list[Order],
    ) -> tuple[list[Signal], dict[str, Market]]:
        """Extract signals and markets from orders.
        
        This converts Order objects back to Signal objects for HRP.
        
        Args:
            orders: List of planned orders.
        
        Returns:
            Tuple of (signals, markets_dict).
        """
        signals = []
        markets = {}
        
        for order in orders:
            # Reconstruct signal from order metadata
            # Order metadata may contain original signal data from the base planner
            meta = order.metadata or {}

            # Extract probability: metadata → infer from limit price (price ≈ probability
            # in prediction markets) → fallback
            probability = meta.get('probability', meta.get('signal_probability'))
            if probability is None and order.price is not None:
                # In prediction markets, limit price is the market's implied probability
                probability = float(order.price)
            if probability is None:
                probability = 0.5  # Uninformative prior
                logger.debug(
                    "hrp_signal_probability_defaulted",
                    market_id=order.market_id,
                )

            # Extract confidence: metadata → signal_strength → fallback
            confidence = meta.get('confidence', meta.get('signal_confidence',
                         meta.get('signal_strength')))
            if confidence is None:
                confidence = 0.5  # Uninformative prior
                logger.debug(
                    "hrp_signal_confidence_defaulted",
                    market_id=order.market_id,
                )

            entry_price = float(order.price) if order.price else 0.5

            signal = Signal(
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                probability=float(probability),
                confidence=float(confidence),
                entry_price=entry_price,
            )
            signals.append(signal)
            
            # Get market info from database
            market = self._get_market(order.market_id)
            if market:
                markets[market.id] = market
        
        return signals, markets
    
    def _get_market(self, market_id: str) -> Optional[Market]:
        """Get market from database.
        
        Args:
            market_id: Market ID.
        
        Returns:
            Market or None.
        """
        with self.database.session() as session:
            from polytrader.data.storage import MarketRepository
            
            market_repo = MarketRepository(session)
            return market_repo.get_by_id(market_id)
    
    def _get_price_history(
        self,
        market_ids: list[str],
        lookback_days: int = 30,
    ) -> dict[str, list[tuple[datetime, float]]]:
        """Load price history from database for volatility/correlation estimation.
        
        Args:
            market_ids: List of market IDs to load.
            lookback_days: Number of days of history to load.
            
        Returns:
            Dictionary mapping market_id to list of (timestamp, price) tuples.
        """
        from datetime import timedelta
        from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
        
        price_history: dict[str, list[tuple[datetime, float]]] = {}
        
        try:
            with self.database.session() as session:
                bar_repo = OHLCVBarRepository(session)
                cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
                
                for market_id in market_ids:
                    # Get OHLCV bars for this market
                    bars = bar_repo.get_recent(
                        market_id=market_id,
                        timeframe="1h",  # Hourly bars
                        since=cutoff,
                        limit=lookback_days * 24,  # Approximate max hourly bars
                    )
                    
                    if bars:
                        # Convert to (timestamp, price) tuples, sorted by time
                        prices = [
                            (bar.timestamp, float(bar.close))
                            for bar in sorted(bars, key=lambda b: b.timestamp)
                        ]
                        if len(prices) >= 10:  # Minimum data requirement
                            price_history[market_id] = prices
                            
            logger.debug(
                "price_history_loaded",
                markets_requested=len(market_ids),
                markets_with_data=len(price_history),
            )
            
        except Exception as e:
            logger.warning(
                "price_history_load_failed",
                error=str(e),
                market_count=len(market_ids),
            )
        
        return price_history

    def _optimize_portfolio_async_wrapper(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
        current_positions: list[Position],
        bankroll: Decimal,
    ):
        """Wrapper for async portfolio optimization (sync context).
        
        Args:
            signals: List of signals.
            markets: Dictionary of markets.
            current_positions: Current positions.
            bankroll: Total bankroll.
        
        Returns:
            Portfolio allocation.
        """
        import asyncio
        
        # Load price history for volatility/correlation estimation
        market_ids = [sig.market_id for sig in signals if sig.market_id]
        price_history = self._get_price_history(market_ids)
        
        # Run async optimization in sync context
        # Use asyncio.run() which is the preferred pattern in Python 3.10+
        try:
            # Check if already in an event loop (e.g., called from FastAPI)
            asyncio.get_running_loop()
            # Already in async context - need nest_asyncio or refactor caller
            # For now, log warning and try with nest_asyncio if available
            try:
                import nest_asyncio
                nest_asyncio.apply()
                loop = asyncio.get_event_loop()
                allocation = loop.run_until_complete(
                    self.portfolio_optimizer.optimize_portfolio(
                        signals=signals,
                        markets=markets,
                        current_positions=current_positions,
                        bankroll=bankroll,
                        price_history=price_history,
                    )
                )
                return allocation
            except ImportError:
                from polytrader.core.logging import get_logger
                logger = get_logger(__name__)
                logger.warning(
                    "hrp_optimization_skipped_nested_loop",
                    reason="Called from async context without nest_asyncio installed"
                )
                return None
        except RuntimeError:
            # No running loop - safe to use asyncio.run()
            return asyncio.run(
                self.portfolio_optimizer.optimize_portfolio(
                    signals=signals,
                    markets=markets,
                    current_positions=current_positions,
                    bankroll=bankroll,
                    price_history=price_history,
                )
            )
    
    def _allocation_to_orders(
        self,
        allocation,
        base_orders: list[Order],
        markets: dict[str, Market],
        max_trades: int,
    ) -> list[Order]:
        """Convert HRP allocation to orders.
        
        Takes base orders and adjusts their sizes according to HRP weights.
        
        Args:
            allocation: Portfolio allocation from HRP.
            base_orders: Original orders from base planner.
            markets: Dictionary of markets.
            max_trades: Maximum number of orders.
        
        Returns:
            List of HRP-adjusted orders.
        """
        # Create lookup of base orders
        base_order_lookup = {
            f"{o.market_id}_{o.outcome_id}": o
            for o in base_orders
        }
        
        hrp_orders = []
        
        # For each allocation, find corresponding base order and adjust size
        for alloc in allocation.allocations[:max_trades]:
            key = f"{alloc.market_id}_{alloc.outcome_id}"
            base_order = base_order_lookup.get(key)
            
            if not base_order:
                # No base order for this allocation, skip
                logger.debug(
                    "hrp_allocation_without_base_order",
                    market_id=alloc.market_id,
                    outcome_id=alloc.outcome_id,
                )
                continue
            
            # Create new order with HRP-adjusted size
            hrp_order = Order(
                market_id=alloc.market_id,
                outcome_id=alloc.outcome_id,
                order_type=base_order.order_type,
                side=base_order.side,
                size=alloc.size,  # HRP size
                limit_price=base_order.limit_price,
                strategy_name=base_order.strategy_name,
                metadata={
                    **(base_order.metadata or {}),
                    'hrp_weight': alloc.hrp_weight,
                    'kelly_fraction': alloc.kelly_fraction,
                    'sizing_method': 'hrp',
                },
            )
            
            hrp_orders.append(hrp_order)
        
        return hrp_orders
    
    def execute_planned_trades(
        self,
        orders: list[Order],
        markets: dict[str, Market],
        fresh_orderbooks: Optional[dict] = None,
    ) -> list[Order]:
        """Execute planned trades.

        Delegates to base planner's execution service.

        Args:
            orders: Planned orders.
            markets: Dictionary of markets.
            fresh_orderbooks: Pre-fetched CLOB orderbooks (passed through).

        Returns:
            Executed orders.
        """
        return self.base_planner.execute_planned_trades(orders, markets, fresh_orderbooks=fresh_orderbooks)
