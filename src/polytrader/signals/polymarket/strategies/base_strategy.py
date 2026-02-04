"""
Base strategy interface.

All trading strategies must implement this interface. Supports both stateless
(pure functions) and stateful (learning) strategies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType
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
                    timestamp=datetime.utcnow(),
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
                        created_at=datetime.utcnow(),
                    ),
                    RiskControl(
                        control_id=str(uuid.uuid4()),
                        position_id=position_id,
                        market_id=signal.market_id,
                        outcome_id=signal.outcome_id,
                        control_type=RiskControlType.TAKE_PROFIT,
                        trigger_pnl_pct=0.20,  # 20% take profit
                        status=RiskControlStatus.ACTIVE,
                        created_at=datetime.utcnow(),
                    ),
                ]
            ```
        
        Note:
            - Default implementation provides conservative 10% stop / 20% profit
            - Override for strategy-specific risk management
            - Return empty list to disable automatic risk controls
            - Controls are monitored every 60 seconds by PositionMonitoringService
        """
        # Default implementation: Conservative risk controls
        # Override this method in your strategy for custom controls
        
        controls = []
        
        # Default stop-loss at -10%
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=-0.10,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "default_conservative"
            }
        ))
        
        # Default take-profit at +20%
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=0.20,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "default_conservative"
            }
        ))
        
        return controls
