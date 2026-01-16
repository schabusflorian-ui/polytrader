"""
Base strategy interface.

All trading strategies must implement this interface. Supports both stateless
(pure functions) and stateful (learning) strategies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from polytrader.core.models import Signal
from polytrader.core.models_polymarket import Market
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
