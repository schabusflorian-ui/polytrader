"""
Agent 12 Integration Example: IC Analysis in Trading Loop

This example shows how to integrate the IC analysis system into your trading loop.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.analytics import (
    ICCalculator,
    RollingICTracker,
    DynamicStrategySelector,
    StrategyWeightAllocator,
    ICMonitorService,
    TradeOutcome,
)

logger = get_logger(__name__)


class ICIntegratedTradingLoop:
    """
    Trading loop with integrated IC analysis and dynamic strategy selection.
    
    Features:
    - Calculates IC for all strategies
    - Auto-enables/disables strategies based on IC
    - Allocates capital proportional to IC × Sharpe
    - Monitors for regime changes
    """
    
    def __init__(self):
        # IC Analysis Components
        self.ic_calculator = ICCalculator(
            min_samples=50,
            strong_ic_threshold=0.10,
            weak_ic_threshold=0.05,
        )
        
        self.rolling_tracker = RollingICTracker(
            ic_calculator=self.ic_calculator,
            windows=[30, 90, 180],
        )
        
        self.strategy_selector = DynamicStrategySelector(
            ic_calculator=self.ic_calculator,
            min_ic=0.05,
            min_sharpe=0.5,
            min_win_rate=0.48,
        )
        
        self.weight_allocator = StrategyWeightAllocator(
            min_allocation=0.05,
            max_allocation=0.50,
        )
        
        # Storage for signals and outcomes
        self.signals_by_strategy = {}
        self.outcomes_by_strategy = {}
        
        # Last update time
        self.last_ic_update = None
    
    async def should_update_ic(self) -> bool:
        """Check if it's time to update IC analysis (daily)."""
        if self.last_ic_update is None:
            return True
        
        hours_since_update = (datetime.now(timezone.utc) - self.last_ic_update).total_seconds() / 3600
        return hours_since_update >= 24
    
    async def update_ic_analysis(self):
        """Update IC analysis for all strategies."""
        logger.info("updating_ic_analysis")
        
        # 1. Calculate rolling IC for all strategies
        ic_results = {}
        for strategy_name in self.signals_by_strategy.keys():
            signals = self.signals_by_strategy.get(strategy_name, [])
            outcomes = self.outcomes_by_strategy.get(strategy_name, [])
            
            if not signals:
                continue
            
            rolling_ic = self.rolling_tracker.calculate_rolling_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
            )
            ic_results[strategy_name] = rolling_ic
            
            # Check for regime changes
            regime_changed, reason = self.rolling_tracker.detect_regime_change(
                rolling_ic, threshold=0.10
            )
            if regime_changed:
                logger.warning(
                    "strategy_regime_change",
                    strategy=strategy_name,
                    reason=reason,
                )
        
        # 2. Update strategy statuses (enable/disable based on IC)
        statuses = self.strategy_selector.update_all_strategies(
            signals_by_strategy=self.signals_by_strategy,
            outcomes_by_strategy=self.outcomes_by_strategy,
        )
        
        # 3. Calculate capital allocation weights
        weights = self.weight_allocator.calculate_weights(statuses)
        
        # 4. Log summary
        active_strategies = self.strategy_selector.get_active_strategies()
        logger.info(
            "ic_analysis_complete",
            active_strategies=len(active_strategies),
            disabled_strategies=len(self.strategy_selector.get_disabled_strategies()),
            weights={k: f"{v:.1%}" for k, v in weights.items()},
        )
        
        # Print reports
        print("\n" + "=" * 80)
        print(self.strategy_selector.generate_status_report())
        print(self.weight_allocator.generate_allocation_report(statuses))
        print("=" * 80 + "\n")
        
        self.last_ic_update = datetime.now(timezone.utc)
    
    async def generate_signals(self, markets, market_data, context):
        """Generate signals from active strategies only."""
        # Get active strategies
        active_strategies = self.strategy_selector.get_active_strategies()
        
        if not active_strategies:
            logger.warning("no_active_strategies")
            return []
        
        # Get weights
        weights = self.weight_allocator.calculate_weights(
            self.strategy_selector._strategy_status
        )
        
        all_signals = []
        
        for strategy_name in active_strategies:
            # Get strategy instance
            strategy = self._get_strategy(strategy_name)
            if not strategy:
                continue
            
            # Generate signals
            signals = await strategy.analyze(markets, market_data, context)
            
            # Add weight to each signal for position sizing
            for signal in signals:
                signal.metadata = signal.metadata or {}
                signal.metadata['strategy_weight'] = weights.get(strategy_name, 0.0)
                signal.metadata['ic_approved'] = True
            
            all_signals.extend(signals)
            
            logger.debug(
                "strategy_signals_generated",
                strategy=strategy_name,
                num_signals=len(signals),
                weight=f"{weights.get(strategy_name, 0):.1%}",
            )
        
        return all_signals
    
    async def execute_signal(self, signal: Signal, kelly_engine, execution_engine):
        """Execute a signal with IC-adjusted position sizing."""
        # Get strategy weight from metadata
        strategy_weight = signal.metadata.get('strategy_weight', 1.0)
        
        # Calculate base position size using Kelly
        kelly_result = kelly_engine.calculate_position_size(
            signal=signal,
            bankroll=self._get_bankroll(),
            market_price=signal.metadata.get('market_price', 0.5),
        )
        
        # Adjust position size by strategy weight
        adjusted_size = kelly_result.position_size * strategy_weight
        
        # Execute
        logger.info(
            "executing_signal_with_ic_weight",
            strategy=signal.source,
            market_id=signal.market_id,
            base_size=float(kelly_result.position_size),
            strategy_weight=strategy_weight,
            adjusted_size=float(adjusted_size),
        )
        
        # Execute trade
        trade = await execution_engine.execute_trade(
            signal=signal,
            size=adjusted_size,
        )
        
        return trade
    
    async def record_trade_outcome(
        self,
        signal: Signal,
        entry_price: float,
        exit_price: float,
        pnl: float,
    ):
        """Record trade outcome for IC calculation."""
        strategy_name = signal.source
        
        # Calculate return
        return_pct = (exit_price - entry_price) / entry_price
        if signal.direction == SignalDirection.SHORT:
            return_pct = -return_pct
        
        # Create outcome
        outcome = TradeOutcome(
            market_id=signal.market_id,
            signal_timestamp=signal.timestamp,
            entry_price=entry_price,
            exit_price=exit_price,
            return_pct=return_pct,
            pnl=pnl,
            exit_timestamp=datetime.now(timezone.utc),
            strategy_name=strategy_name,
        )
        
        # Store outcome
        if strategy_name not in self.outcomes_by_strategy:
            self.outcomes_by_strategy[strategy_name] = []
        
        self.outcomes_by_strategy[strategy_name].append(outcome)
        
        logger.debug(
            "trade_outcome_recorded",
            strategy=strategy_name,
            market_id=signal.market_id,
            return_pct=f"{return_pct:.2%}",
            pnl=f"${pnl:.2f}",
        )
    
    async def run_trading_iteration(self):
        """Run one iteration of the trading loop."""
        # 1. Update IC analysis (daily)
        if await self.should_update_ic():
            await self.update_ic_analysis()
        
        # 2. Get markets
        markets = await self._get_markets()
        market_data = await self._get_market_data(markets)
        context = await self._build_context()
        
        # 3. Generate signals (only from active strategies)
        signals = await self.generate_signals(markets, market_data, context)
        
        logger.info(
            "signals_generated",
            num_signals=len(signals),
            active_strategies=len(self.strategy_selector.get_active_strategies()),
        )
        
        # 4. Execute signals
        for signal in signals:
            # ... risk checks, execution, etc.
            pass
    
    def _get_strategy(self, strategy_name: str):
        """Get strategy instance by name."""
        # TODO: Implement strategy registry lookup
        pass
    
    def _get_bankroll(self) -> Decimal:
        """Get current bankroll."""
        # TODO: Implement
        return Decimal("10000")
    
    async def _get_markets(self):
        """Get markets."""
        # TODO: Implement
        return []
    
    async def _get_market_data(self, markets):
        """Get market data."""
        # TODO: Implement
        return {}
    
    async def _build_context(self):
        """Build context."""
        # TODO: Implement
        return {}


async def main():
    """Run example."""
    loop = ICIntegratedTradingLoop()
    
    # Simulate trading loop
    for i in range(10):
        logger.info(f"iteration_{i}")
        await loop.run_trading_iteration()
        await asyncio.sleep(60)  # Wait 1 minute


if __name__ == "__main__":
    print("Agent 12 Integration Example")
    print("=" * 80)
    print()
    print("This example shows how to integrate IC analysis into your trading loop.")
    print()
    print("Key features:")
    print("  1. Daily IC calculation for all strategies")
    print("  2. Auto-enable/disable based on IC performance")
    print("  3. Dynamic capital allocation (IC × Sharpe)")
    print("  4. Regime change detection")
    print("  5. IC-adjusted position sizing")
    print()
    print("=" * 80)
    print()
    
    # asyncio.run(main())
