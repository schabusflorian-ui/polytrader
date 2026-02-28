"""
Online Learning Engine for incremental strategy parameter updates.

Adjusts strategy parameters incrementally based on live trading results
without requiring full retraining.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy, TradeOutcome

logger = get_logger(__name__)


@dataclass
class ParameterUpdate:
    """Record of a parameter update."""
    
    strategy_name: str
    """Strategy name."""
    
    parameter_name: str
    """Parameter that was updated."""
    
    old_value: any
    """Previous value."""
    
    new_value: any
    """New value."""
    
    gradient: float
    """Gradient used for update."""
    
    learning_rate: float
    """Learning rate used."""
    
    timestamp: datetime
    """When update occurred."""
    
    reason: str = "online_learning"
    """Reason for update."""


@dataclass
class OnlineLearningConfig:
    """Configuration for online learning."""
    
    learning_rate: float = 0.01
    """Base learning rate."""
    
    decay: float = 0.999
    """Learning rate decay per update."""
    
    update_frequency: str = "batch"
    """Update frequency: 'per_trade' or 'batch'."""
    
    batch_size: int = 10
    """Number of trades per batch (if batch mode)."""
    
    min_trades_before_update: int = 20
    """Minimum trades before starting updates."""
    
    enabled: bool = True
    """Whether online learning is enabled."""
    
    adaptive_learning_rate: bool = True
    """Whether to adapt learning rate based on performance."""
    
    momentum: float = 0.9
    """Momentum for gradient updates."""


class OnlineLearningEngine:
    """
    Online learning engine for incremental parameter updates.
    
    Uses gradient-based optimization to adjust strategy parameters based on
    live trading results. Supports exponentially weighted moving averages,
    adaptive learning rates, and momentum.
    
    Features:
    - Gradient-based parameter updates
    - Adaptive learning rates
    - Momentum for smoother updates
    - Batch or per-trade updates
    - Parameter bounds enforcement
    - Update history tracking
    
    Example:
        ```python
        engine = OnlineLearningEngine(
            config=OnlineLearningConfig(
                learning_rate=0.01,
                update_frequency="batch",
                batch_size=10,
            ),
            database=database,
        )
        
        # After each trade
        engine.on_trade_completed(strategy, trade_outcome)
        
        # Engine will automatically update parameters when appropriate
        ```
    """
    
    def __init__(
        self,
        config: Optional[OnlineLearningConfig] = None,
        database=None,
    ):
        """Initialize online learning engine.
        
        Args:
            config: OnlineLearningConfig configuration.
            database: Database for persistence.
        """
        self.config = config or OnlineLearningConfig()
        self.database = database
        
        # Update step counter per strategy
        self.steps: dict[str, int] = {}
        
        # Trade buffers for batch mode: strategy_name -> deque of trades
        self.trade_buffers: dict[str, deque[TradeOutcome]] = {}
        
        # Momentum buffers: strategy_name -> {param_name -> momentum}
        self.momentum_buffers: dict[str, dict[str, float]] = {}
        
        # Update history
        self.update_history: list[ParameterUpdate] = []
        
        # Performance tracking for adaptive learning rate
        self.performance_history: dict[str, deque[float]] = {}
        
        logger.info(
            "online_learning_engine_initialized",
            learning_rate=self.config.learning_rate,
            decay=self.config.decay,
            update_frequency=self.config.update_frequency,
        )
    
    def on_trade_completed(
        self,
        strategy: BaseStrategy,
        trade_outcome: TradeOutcome,
    ) -> None:
        """Handle trade completion and potentially update parameters.
        
        Args:
            strategy: Strategy that generated the trade.
            trade_outcome: Outcome of the trade.
        """
        if not self.config.enabled:
            return
        
        if not strategy.is_stateful:
            # Only works with stateful strategies
            return
        
        strategy_name = strategy.name
        
        # Initialize buffers if needed
        if strategy_name not in self.trade_buffers:
            self.trade_buffers[strategy_name] = deque(
                maxlen=self.config.batch_size * 2
            )
            self.performance_history[strategy_name] = deque(maxlen=100)
            self.momentum_buffers[strategy_name] = {}
            self.steps[strategy_name] = 0
        
        # Add to buffer
        self.trade_buffers[strategy_name].append(trade_outcome)
        self.performance_history[strategy_name].append(trade_outcome.pnl)
        
        # Check if we should update
        if self.config.update_frequency == "per_trade":
            if len(self.trade_buffers[strategy_name]) >= self.config.min_trades_before_update:
                self._update_strategy_params(strategy, [trade_outcome])
        elif self.config.update_frequency == "batch":
            if len(self.trade_buffers[strategy_name]) >= self.config.batch_size:
                batch = list(self.trade_buffers[strategy_name])
                self._update_strategy_params(strategy, batch)
                self.trade_buffers[strategy_name].clear()
    
    def _update_strategy_params(
        self,
        strategy: BaseStrategy,
        trades: list[TradeOutcome],
    ) -> None:
        """Update strategy parameters based on trade outcomes.
        
        Args:
            strategy: Strategy to update.
            trades: Recent trades.
        """
        strategy_name = strategy.name
        
        # Compute gradients
        gradients = self._compute_gradients(strategy, trades)
        
        if not gradients:
            return
        
        # Get current learning rate (with decay)
        step = self.steps[strategy_name]
        learning_rate = self._get_learning_rate(strategy_name, step)
        
        # Apply updates with momentum
        for param_name, gradient in gradients.items():
            if not hasattr(strategy, param_name):
                continue
            
            # Get current value
            current_value = getattr(strategy, param_name)
            
            # Skip if not numeric
            if not isinstance(current_value, (int, float, Decimal)):
                continue
            
            # Get or initialize momentum
            if param_name not in self.momentum_buffers[strategy_name]:
                self.momentum_buffers[strategy_name][param_name] = 0.0
            
            # Apply momentum
            momentum = self.momentum_buffers[strategy_name][param_name]
            momentum = self.config.momentum * momentum + gradient
            self.momentum_buffers[strategy_name][param_name] = momentum
            
            # Compute update
            update = learning_rate * momentum
            
            # Apply update
            new_value = float(current_value) + update
            
            # Enforce bounds if applicable
            new_value = self._enforce_bounds(param_name, new_value, strategy)
            
            # Update parameter
            old_value = current_value
            setattr(strategy, param_name, type(current_value)(new_value))
            
            # Record update
            update_record = ParameterUpdate(
                strategy_name=strategy_name,
                parameter_name=param_name,
                old_value=old_value,
                new_value=new_value,
                gradient=gradient,
                learning_rate=learning_rate,
                timestamp=datetime.now(timezone.utc),
            )
            self.update_history.append(update_record)
            
            # Keep history reasonable size
            if len(self.update_history) > 1000:
                self.update_history.pop(0)
            
            logger.info(
                "parameter_updated",
                strategy=strategy_name,
                parameter=param_name,
                old_value=old_value,
                new_value=new_value,
                gradient=gradient,
                learning_rate=learning_rate,
            )
            
            # Persist to database
            if self.database:
                self._save_update_to_db(update_record)
        
        # Increment step
        self.steps[strategy_name] += 1
    
    def _compute_gradients(
        self,
        strategy: BaseStrategy,
        trades: list[TradeOutcome],
    ) -> dict[str, float]:
        """Compute parameter gradients from trade outcomes.
        
        This is a simplified gradient estimation using finite differences
        and reward signal from trade PnL.
        
        Args:
            strategy: Strategy.
            trades: Recent trades.
        
        Returns:
            Dictionary mapping parameter names to gradients.
        """
        gradients = {}
        
        # Compute total reward (sum of PnL)
        total_reward = sum(trade.pnl for trade in trades)
        
        # Average reward
        avg_reward = total_reward / len(trades) if trades else 0.0
        
        # For simplicity, we use a policy gradient-like approach
        # Gradient ≈ (reward - baseline) * feature
        # In reality, you'd want more sophisticated gradient estimation
        
        # Get learnable parameters (common numeric parameters)
        learnable_params = self._get_learnable_parameters(strategy)
        
        for param_name, current_value in learnable_params.items():
            # Simple gradient estimate based on recent performance
            # If performance is good, increase; if bad, decrease
            # This is a simplified heuristic; in practice you'd use
            # more sophisticated methods like REINFORCE or actor-critic
            
            if avg_reward > 0:
                # Positive reward: push in direction of positive change
                gradient = 0.1 * avg_reward / abs(current_value + 1e-6)
            else:
                # Negative reward: reverse direction
                gradient = 0.1 * avg_reward / abs(current_value + 1e-6)
            
            # Clip gradient
            gradient = np.clip(gradient, -1.0, 1.0)
            
            gradients[param_name] = float(gradient)
        
        return gradients
    
    def _get_learnable_parameters(
        self,
        strategy: BaseStrategy,
    ) -> dict[str, float]:
        """Get learnable parameters from strategy.
        
        Args:
            strategy: Strategy.
        
        Returns:
            Dictionary of learnable parameters and their values.
        """
        learnable = {}
        
        # Common parameter names to learn
        param_candidates = [
            "lookback_period",
            "threshold",
            "confidence_threshold",
            "learning_rate",
            "base_confidence",
            "std_multiplier",
            "min_z_score",
            "short_period",
            "long_period",
        ]
        
        for param_name in param_candidates:
            if hasattr(strategy, param_name):
                value = getattr(strategy, param_name)
                if isinstance(value, (int, float, Decimal)):
                    learnable[param_name] = float(value)
        
        return learnable
    
    def _get_learning_rate(self, strategy_name: str, step: int) -> float:
        """Get current learning rate with decay and adaptive adjustment.
        
        Args:
            strategy_name: Strategy name.
            step: Current step number.
        
        Returns:
            Learning rate.
        """
        # Base learning rate with decay
        lr = self.config.learning_rate * (self.config.decay ** step)
        
        # Adaptive adjustment based on recent performance
        if self.config.adaptive_learning_rate:
            if strategy_name in self.performance_history:
                recent_perf = list(self.performance_history[strategy_name])[-20:]
                if len(recent_perf) >= 10:
                    # If performance is volatile, reduce learning rate
                    volatility = np.std(recent_perf)
                    mean_perf = np.mean(recent_perf)
                    
                    if mean_perf != 0:
                        cv = abs(volatility / mean_perf)  # Coefficient of variation
                        if cv > 1.0:
                            # High volatility: reduce learning rate
                            lr *= 0.5
        
        return lr
    
    def _enforce_bounds(
        self,
        param_name: str,
        value: float,
        strategy: BaseStrategy,
    ) -> float:
        """Enforce parameter bounds.
        
        Args:
            param_name: Parameter name.
            value: New value.
            strategy: Strategy.
        
        Returns:
            Bounded value.
        """
        # Common bounds for parameters
        bounds = {
            "lookback_period": (5, 200),
            "threshold": (0.0, 1.0),
            "confidence_threshold": (0.0, 1.0),
            "learning_rate": (0.001, 0.5),
            "base_confidence": (0.1, 1.0),
            "std_multiplier": (0.5, 5.0),
            "min_z_score": (0.5, 5.0),
            "short_period": (3, 50),
            "long_period": (10, 200),
        }
        
        if param_name in bounds:
            min_val, max_val = bounds[param_name]
            value = np.clip(value, min_val, max_val)
        else:
            # Generic bounds: keep within reasonable range
            current_value = getattr(strategy, param_name, value)
            if isinstance(current_value, (int, float, Decimal)):
                # Don't allow changes > 50% from current
                min_val = float(current_value) * 0.5
                max_val = float(current_value) * 1.5
                value = np.clip(value, min_val, max_val)
        
        return value
    
    def _save_update_to_db(self, update: ParameterUpdate) -> None:
        """Save parameter update to database.
        
        Args:
            update: ParameterUpdate to save.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                session.execute(
                    """
                    INSERT INTO strategy_parameter_history (
                        strategy_name, parameter_name, old_value, new_value,
                        update_reason, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        update.strategy_name,
                        update.parameter_name,
                        str(update.old_value),
                        str(update.new_value),
                        update.reason,
                        update.timestamp,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "save_update_to_db_failed",
                strategy=update.strategy_name,
                parameter=update.parameter_name,
                error=str(e),
            )
    
    def get_update_history(
        self,
        strategy_name: Optional[str] = None,
        limit: int = 100,
    ) -> list[ParameterUpdate]:
        """Get update history.
        
        Args:
            strategy_name: Optional strategy name filter.
            limit: Maximum number of updates to return.
        
        Returns:
            List of ParameterUpdate objects.
        """
        if strategy_name:
            history = [
                u for u in self.update_history
                if u.strategy_name == strategy_name
            ]
        else:
            history = self.update_history
        
        return history[-limit:]
    
    def reset_strategy(self, strategy_name: str) -> None:
        """Reset online learning state for a strategy.
        
        Args:
            strategy_name: Strategy name.
        """
        if strategy_name in self.trade_buffers:
            del self.trade_buffers[strategy_name]
        if strategy_name in self.performance_history:
            del self.performance_history[strategy_name]
        if strategy_name in self.momentum_buffers:
            del self.momentum_buffers[strategy_name]
        if strategy_name in self.steps:
            del self.steps[strategy_name]
        
        logger.info("online_learning_reset", strategy=strategy_name)
