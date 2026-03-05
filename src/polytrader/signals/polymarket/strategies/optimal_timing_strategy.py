"""
Optimal Timing Strategy for Agent 5 (Timing Master).

Calculates optimal entry/exit timing windows using convergence models.
Leverages TimeDecayAnalyzer to find the best timing for trades.

Features:
- Optimal entry window calculation based on convergence models
- Dynamic hold period optimization (balance edge vs time decay)
- Category-specific timing parameters
- Expected return estimation
- Timing quality scoring
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, RiskControl
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide, RiskControlType, RiskControlStatus, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    TradeOutcome,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.signals.polymarket.time_decay_analyzer import TimeDecayAnalyzer, TimingDecision

logger = get_logger(__name__)


class OptimalTimingStrategy(BaseStrategy):
    """Agent 5: Optimal Entry/Exit Timing Strategy.
    
    Uses convergence models to calculate optimal timing windows and
    maximize edge capture while minimizing time decay.
    """
    
    def __init__(
        self,
        min_signal_strength: float = 0.65,
        min_timing_quality: float = 0.60,  # Minimum timing quality score
        min_expected_return: float = 0.05,  # Minimum 5% expected return
        max_hold_days: float = 5.0,         # Maximum hold period
    ):
        """Initialize Optimal Timing Strategy.
        
        Args:
            min_signal_strength: Minimum signal strength to trade
            min_timing_quality: Minimum timing quality score (0-1)
            min_expected_return: Minimum expected return threshold
            max_hold_days: Maximum hold period in days
            
        Note:
            This strategy requires end_date to function - timing optimization IS the core strategy.
            Markets without end_date will be skipped.
        """
        super().__init__()
        self.min_signal_strength = min_signal_strength
        self.min_timing_quality = min_timing_quality
        self.min_expected_return = min_expected_return
        self.max_hold_days = max_hold_days
        self.time_decay_analyzer = TimeDecayAnalyzer()
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "optimal_timing_strategy"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    def get_metadata(self) -> dict:
        """Get strategy metadata."""
        return {
            "name": self.name,
            "version": self.version,
            "description": "Agent 5: Optimal timing strategy using convergence models for entry/exit optimization",
            "categories_preferred": ["sports", "crypto", "entertainment", "politics"],
            "categories_excluded": None,
            "min_volume_24h": str(Decimal("2000")),
            "min_liquidity": str(Decimal("500")),  # Reduced from 5000 for more market coverage
            "min_time_to_close_hours": 2.0,
            "max_time_to_close_hours": 720,  # 30 days
            "parameters": {
                "min_signal_strength": self.min_signal_strength,
                "min_timing_quality": self.min_timing_quality,
                "min_expected_return": self.min_expected_return,
                "max_hold_days": self.max_hold_days,
            },
        }
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for optimal timing strategy.
        
        Args:
            signal: The signal that generated the position
            position_id: Position ID for the controls
            entry_price: Entry price for the position
        
        Returns:
            List of risk controls
        """
        controls = []
        
        # Stop-loss: -7% (timing optimization errors)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.07"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "timing_optimization_error",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Take-profit: +18% (optimal window captured)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.18"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "optimal_target_reached",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Time-based exit: Variable based on optimal timing
        expected_hold_hours = signal.metadata.get("expected_hold_hours", 48)
        exit_time = datetime.now(timezone.utc) + timedelta(hours=float(expected_hold_hours))
        
        # Cap at max_hold_days
        max_exit_time = datetime.now(timezone.utc) + timedelta(days=self.max_hold_days)
        if exit_time > max_exit_time:
            exit_time = max_exit_time
        
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=exit_time,
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "optimal_window_expiry",
                    "expected_hold_hours": expected_hold_hours,
                    "risk_profile": "medium",
                },
            )
        )
        
        # Trailing stop: 10% (catch trend extensions)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_price=entry_price * Decimal("0.93"),  # Initial 7% below entry
                trailing_distance=entry_price * Decimal("0.10"),  # 10% trailing distance
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "capture_extended_moves",
                    "risk_profile": "medium",
                },
            )
        )
        
        return controls
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for optimal timing opportunities.
        
        Args:
            market: Market to analyze
            market_data: Market data including OHLCV
            context: Strategy context with account info
        
        Returns:
            StrategyResult with signals or empty
        """
        try:
            # This strategy requires end_date - timing optimization IS the core strategy
            if not market.end_date:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "reason": "no_end_date",
                        "market_id": market.id,
                        "note": "Optimal timing strategy requires end_date - timing is the core signal",
                    }
                )
            
            # Calculate time to close
            reference_time = context.current_time or market_data.timestamp or datetime.now(timezone.utc)
            time_to_close = market.end_date - reference_time
            hours_to_close = time_to_close.total_seconds() / 3600
            
            # Skip if too close (< 2 hours)
            if hours_to_close < 2.0:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "hours_to_close": hours_to_close,
                        "reason": "Too close to expiry",
                    }
                )
            
            # Check if we have OHLCV data
            if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 5:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={"error": "Insufficient OHLCV data"}
                )
            
            # Check if we have outcomes
            if not market_data.all_outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={"error": "No outcomes available"}
                )
            
            # Get current price
            latest_bar = market_data.ohlcv_bars[-1]
            current_price = latest_bar.close
            
            # Calculate price trend
            if len(market_data.ohlcv_bars) >= 10:
                old_price = market_data.ohlcv_bars[-10].close
                price_change = float((current_price - old_price) / old_price)
            else:
                old_price = market_data.ohlcv_bars[0].close
                price_change = float((current_price - old_price) / old_price)
            
            # Get optimal timing from analyzer
            base_signal_strength = min(0.9, abs(price_change) * 10)
            
            optimal_timing = self.time_decay_analyzer.estimate_optimal_entry_time(
                market=market,
                signal_strength=base_signal_strength,
                market_data=market_data,
            )
            
            # Check timing quality
            timing_quality = optimal_timing.confidence
            
            if timing_quality < self.min_timing_quality:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "timing_quality": timing_quality,
                        "min_required": self.min_timing_quality,
                        "reason": "Timing quality too low",
                    }
                )
            
            # Check expected return
            expected_return = optimal_timing.expected_return
            
            if expected_return < self.min_expected_return:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "expected_return": expected_return,
                        "min_required": self.min_expected_return,
                        "reason": "Expected return too low",
                    }
                )
            
            # Check if we should enter now or wait
            now = context.current_time or datetime.now(timezone.utc)
            time_until_entry = (optimal_timing.recommended_entry - now).total_seconds()
            
            if time_until_entry > 3600:  # More than 1 hour wait
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "timing_decision": "WAIT",
                        "wait_until": optimal_timing.recommended_entry.isoformat(),
                        "wait_hours": time_until_entry / 3600,
                        "reason": optimal_timing.entry_rationale,
                    }
                )
            
            # We're in optimal window - generate signal
            signal_strength = base_signal_strength * timing_quality
            
            if signal_strength < self.min_signal_strength:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "signal_strength": signal_strength,
                        "min_required": self.min_signal_strength,
                        "reason": "Signal too weak",
                    }
                )
            
            # Determine side based on trend
            side = OrderSide.BUY if price_change > 0 else OrderSide.SELL
            
            # Calculate expected hold time
            expected_hold_time = optimal_timing.expected_hold_time
            expected_hold_hours = expected_hold_time.total_seconds() / 3600
            
            _direction = SignalDirection.LONG if side == OrderSide.BUY else SignalDirection.SHORT
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.all_outcomes[0].id,
                direction=_direction,
                strength=signal_strength,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "timing_quality": timing_quality,
                    "expected_return": expected_return,
                    "expected_hold_hours": expected_hold_hours,
                    "optimal_entry": optimal_timing.recommended_entry.isoformat(),
                    "optimal_exit": optimal_timing.recommended_exit.isoformat(),
                    "entry_rationale": optimal_timing.entry_rationale,
                    "early_entry_ev": optimal_timing.early_entry_ev,
                    "on_time_entry_ev": optimal_timing.on_time_entry_ev,
                    "late_entry_ev": optimal_timing.late_entry_ev,
                    "hours_to_close": hours_to_close,
                    "price_change": price_change,
                    "price": current_price,
                    "reasoning": f"Optimal timing window detected. Entry: {optimal_timing.entry_rationale}. Expected hold: {expected_hold_time}. Expected return: {expected_return:.2%}. Timing quality: {timing_quality:.2f}",
                    "strategy": "optimal_timing",
                    "agent": "agent_05_timing_master",
                    "fair_value": str(self.estimate_fair_value(float(current_price), _direction, signal_strength)),
                },
            )
            
            logger.info(
                "optimal_timing_signal",
                market_id=market.id,
                side=side,
                confidence=signal_strength,
                timing_quality=timing_quality,
                expected_return=expected_return,
                expected_hold_hours=expected_hold_hours,
            )
            
            return StrategyResult(
                strategy_name=self.name,
                timestamp=datetime.now(timezone.utc),
                confidence=0.0,
                market_conditions={},
                signals=[signal],
                metadata={
                    "market_id": market.id,
                    "timing_quality": timing_quality,
                    "expected_return": expected_return,
                    "expected_hold_hours": expected_hold_hours,
                    "signal_strength": signal_strength,
                    "in_optimal_window": True,
                }
            )
            
        except Exception as e:
            logger.error(
                "strategy_error",
                strategy=self.name,
                market_id=market.id,
                error=str(e),
                exc_info=True,
            )
            return StrategyResult(
                strategy_name=self.name,
                timestamp=datetime.now(timezone.utc),
                confidence=0.0,
                market_conditions={},
                signals=[],
                metadata={"error": str(e)}
            )
