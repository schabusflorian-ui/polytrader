"""
Base strategy interface.

All trading strategies must implement this interface. Supports both stateless
(pure functions) and stateful (learning) strategies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection, Timeframe
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult


class TradeOutcome:
    """Outcome of a trade for stateful strategy learning.
    
    Used by stateful strategies to learn from trade results.
    """

    def __init__(
        self,
        market_id: str,
        outcome_id: str,
        signal: Signal,
        entry_price: float,
        exit_price: float,
        pnl: float,
        was_profitable: bool,
    ):
        """Initialize trade outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal: Original signal that led to this trade.
            entry_price: Entry price.
            exit_price: Exit/resolution price.
            pnl: Profit/loss.
            was_profitable: Whether trade was profitable.
        """
        self.market_id = market_id
        self.outcome_id = outcome_id
        self.signal = signal
        self.entry_price = entry_price
        self.exit_price = exit_price
        self.pnl = pnl
        self.was_profitable = was_profitable


class BaseStrategy(ABC):
    """Base interface for all trading strategies.
    
    This is the core interface that all strategies must implement.
    It supports both stateless (pure functions) and stateful (learning) strategies.
    
    Stateless strategies:
    - Pure functions that analyze market data and return signals
    - No internal state, same input = same output
    - Easier to test and reason about
    
    Stateful strategies:
    - Maintain internal state across calls
    - Can learn from trade outcomes
    - Can adapt based on historical performance
    - Must implement update_state() and reset_state()
    
    Example:
        ```python
        class MyStrategy(BaseStrategy):
            @property
            def name(self) -> str:
                return "my_strategy"
            
            @property
            def version(self) -> str:
                return "1.0.0"
            
            def analyze(
                self,
                market: Market,
                market_data: MarketData,
                context: StrategyContext,
            ) -> StrategyResult:
                # Your strategy logic here
                signals = []
                confidence = 0.7
                
                return StrategyResult(
                    strategy_name=self.name,
                    signals=signals,
                    confidence=confidence,
                    market_conditions={},
                    metadata={},
                    timestamp=datetime.now(timezone.utc),
                )
        ```
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique strategy identifier.
        
        Returns:
            Strategy name (e.g., "trend_following", "mean_reversion").
        """
        pass

    @property
    @abstractmethod
    def version(self) -> str:
        """Strategy version for tracking.
        
        Returns:
            Version string (e.g., "1.0.0").
        """
        pass

    @property
    def is_stateful(self) -> bool:
        """Whether strategy maintains internal state.

        Returns:
            True if strategy is stateful, False if stateless.
        """
        return False

    @property
    def strategy_type(self) -> Optional[str]:
        """Strategy type for risk profile selection.

        Returns the strategy type used to select optimal risk controls.
        Override this to specify a custom type, otherwise uses automatic
        mapping based on strategy name.

        Returns:
            Strategy type string (e.g., "momentum", "mean_reversion", "value").
            None to use automatic mapping.
        """
        return None

    @property
    def tunable_parameters(self) -> dict:
        """Tunable parameters for this strategy.
        
        Override this to declare parameters that can be optimized.
        This enables enforcement of nested cross-validation for parameter tuning.
        
        Returns:
            Dict of parameter names to their default values.
            Empty dict if no tunable parameters.
            
        Example:
            ```python
            @property
            def tunable_parameters(self) -> dict:
                return {
                    "lookback_period": 20,
                    "threshold": 0.05,
                    "min_volume": 1000,
                }
            ```
            
        Note:
            - Strategies with >3 tunable parameters require nested CV for validation
            - This helps prevent overfitting during parameter optimization
        """
        return {}

    @property
    def min_timeframe(self) -> Optional[Timeframe]:
        """Minimum OHLCV timeframe for meaningful backtest results.

        Returns None if any timeframe is acceptable (default). Strategies
        operating on microstructure or short-lived edges should return
        Timeframe.MINUTE_1 or MINUTE_5. The backtest engine emits a
        WARNING when the configured timeframe is coarser than this minimum.
        """
        return None

    @abstractmethod
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market and generate strategy result.
        
        This is the main method that strategies implement. It receives:
        - Market: The market being analyzed
        - MarketData: Flexible data container (OHLCV, orderbook, external data)
        - Context: Account state, positions, risk limits
        
        Returns:
            StrategyResult with signals, confidence, and metadata.
            
        Note:
            - Strategies should return empty signals list if no opportunity found
            - Confidence should be 0.0 if no signal, > 0.0 if signal exists
            - Execution latency will be measured automatically
        """
        pass

    def update_state(self, result: StrategyResult, outcome: TradeOutcome) -> None:
        """Update internal state based on trade outcome.
        
        Only called for stateful strategies (is_stateful = True).
        Allows strategies to learn from trade results.
        
        Args:
            result: The original strategy result that led to the trade.
            outcome: The outcome of the trade (profit/loss, etc.).
        """
        pass

    def reset_state(self) -> None:
        """Reset strategy state.

        Only called for stateful strategies (is_stateful = True).
        Useful for backtesting or resetting learning state.
        """
        pass

    @staticmethod
    def estimate_fair_value(
        price: float,
        direction: SignalDirection,
        strength: float,
        edge_estimate: float | None = None,
    ) -> float:
        """Estimate fair value from price, direction, and signal strength.

        Provides a consistent default for strategies that don't compute their
        own probability estimate. Strategies with explicit fair value calculations
        (value, arbitrage, mean reversion) should compute their own fair_value
        directly instead of using this helper.

        Args:
            price: Current market price (probability, 0 to 1).
            direction: Signal direction (LONG or SHORT).
            strength: Signal strength [0, 1].
            edge_estimate: Optional explicit edge magnitude to use instead
                of the strength-based formula.

        Returns:
            Estimated fair value clamped to [0.01, 0.99].
        """
        # Cap displacement both in absolute terms (15 cents) and relative to price
        # (100% of price). For cheap options (3-10 cents), the relative cap prevents
        # unreasonable edge percentages (was 210%+, now max ~100%).
        max_abs = 0.15
        max_rel = max(price, 0.01) * 1.0  # at most double the price

        if edge_estimate is not None:
            capped_edge = min(abs(edge_estimate), max_abs, max_rel)
            if direction == SignalDirection.LONG:
                fv = price + capped_edge
            else:
                fv = price - capped_edge
            return max(0.01, min(0.99, fv))

        if direction == SignalDirection.LONG:
            headroom = 1.0 - price
            displacement = strength * min(max_abs, max_rel, headroom * 0.3)
            fv = price + displacement
        elif direction == SignalDirection.SHORT:
            headroom = price
            displacement = strength * min(max_abs, max_rel, headroom * 0.3)
            fv = price - displacement
        else:
            fv = price

        return max(0.01, min(0.99, fv))

    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Define risk controls for this strategy's positions.
        
        Override this method to define custom risk management rules for your strategy.
        Each strategy type should have risk controls that match its trading style:
        
        - Mean Reversion: Tight stops (5%), quick targets (15%)
        - Trend Following: Wide stops (20%), trailing stops
        - Scalping: Very tight stops (2%), quick targets (3%)
        - Value: Medium stops (15%), larger targets (50%)
        
        Args:
            signal: The signal that triggered the position.
            position_id: ID of the position to attach controls to.
            entry_price: Entry price of the position.
            
        Returns:
            List of RiskControl objects to attach to the position.
            Empty list if no risk controls needed (not recommended).
            
        Example:
            ```python
            def get_risk_controls_for_signal(self, signal, position_id, entry_price):
                return [
                    RiskControl(
                        control_id=str(uuid.uuid4()),
                        position_id=position_id,
                        market_id=signal.market_id,
                        outcome_id=signal.outcome_id,
                        control_type=RiskControlType.STOP_LOSS,
                        trigger_pnl_pct=-0.10,  # 10% stop loss
                        status=RiskControlStatus.ACTIVE,
                        created_at=datetime.now(timezone.utc),
                    ),
                    RiskControl(
                        control_id=str(uuid.uuid4()),
                        position_id=position_id,
                        market_id=signal.market_id,
                        outcome_id=signal.outcome_id,
                        control_type=RiskControlType.TAKE_PROFIT,
                        trigger_pnl_pct=0.20,  # 20% take profit
                        status=RiskControlStatus.ACTIVE,
                        created_at=datetime.now(timezone.utc),
                    ),
                ]
            ```
        
        Note:
            - Default implementation uses StrategyRiskProfileModel for optimal controls
            - Override for fully custom risk management
            - Return empty list to disable automatic risk controls
            - Controls are monitored every 60 seconds by PositionMonitoringService
        """
        # Use StrategyRiskProfileModel for strategy-type-specific risk controls
        from polytrader.risk.polymarket.strategy_risk_profiles import StrategyRiskProfileModel
        from polytrader.risk.polymarket.strategy_type_mappings import get_strategy_type_str

        controls = []

        # Determine strategy type
        strategy_type = self.strategy_type
        if strategy_type is None:
            # Auto-map based on strategy name
            strategy_type = get_strategy_type_str(self.name)

        # Calculate optimal risk controls
        model = StrategyRiskProfileModel()
        risk_controls = model.calculate_risk_controls(
            strategy_type=strategy_type,
            entry_price=entry_price,
            signal_strength=signal.strength if hasattr(signal, 'strength') else None,
            entry_edge=signal.metadata.get('edge') if signal.metadata else None,
        )

        # Stop loss
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=float(risk_controls.stop_loss_pct),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "strategy_type": strategy_type,
                "risk_profile": "strategy_type_specific",
                "urgency": risk_controls.urgency,
            }
        ))

        # Take profit (if not hold-to-resolution)
        if risk_controls.take_profit_pct is not None:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=float(risk_controls.take_profit_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "strategy_type": strategy_type,
                    "risk_profile": "strategy_type_specific",
                }
            ))

        # Trailing stop (for momentum strategies)
        if risk_controls.trailing_stop_pct is not None:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_pnl_pct=float(risk_controls.trailing_stop_pct),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "strategy_type": strategy_type,
                    "risk_profile": "strategy_type_specific",
                }
            ))

        # Time-based exit
        if risk_controls.time_exit_at is not None:
            controls.append(RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_EXIT,
                trigger_time=risk_controls.time_exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "strategy_type": strategy_type,
                    "risk_profile": "strategy_type_specific",
                }
            ))

        return controls
