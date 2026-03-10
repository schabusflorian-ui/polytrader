"""
Time Decay Strategy for Agent 08 (Time Decay & Convergence Modeling).

Event-driven timing strategy that optimizes entry timing based on convergence
patterns and market expiry.

Features:
- Resolution proximity trading (enter early, exit before settlement)
- Time-decay exploitation using convergence models
- Category-specific timing windows
- Exit before settlement buffer (default: 1 hour)
- Risk controls optimized for timing strategies
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
import uuid

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, RiskControl
from polytrader.core.models_polymarket import Market
from polytrader.core.threshold_config import get_threshold_config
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


class TimeDecayStrategy(BaseStrategy):
    """Agent 08: Event-Driven Time-Decay Strategy.

    Optimizes entry/exit timing based on convergence patterns and resolution proximity.
    Exits before settlement to avoid final convergence phase.
    """
    
    def __init__(
        self,
        min_signal_strength: Optional[float] = None,
        min_time_to_close_hours: Optional[float] = None,
        early_entry_days: float = 90.0,  # Enter up to 90 days before resolution (Polymarket markets resolve over weeks/months)
        exit_before_hours: float = 1.0,  # Exit 1 hour before settlement
        time_decay_threshold: Optional[float] = None,
        use_config_thresholds: bool = True,
    ):
        """Initialize Time Decay Strategy.
        
        Args:
            min_signal_strength: Minimum signal strength to consider
            min_time_to_close_hours: Minimum time remaining to enter
            early_entry_days: Maximum days before resolution to enter
            exit_before_hours: Hours before settlement to exit
            time_decay_threshold: Minimum time-decay signal strength
            
        Note:
            This strategy requires end_date to function - timing IS the core strategy.
            Markets without end_date will be skipped.
        """
        super().__init__()
        
        # Load thresholds from config if enabled
        if use_config_thresholds:
            threshold_config = get_threshold_config()
            
            if min_signal_strength is None:
                min_signal_strength = threshold_config.get_strategy("time_decay_strategy", "min_signal_strength", 0.2)
            if min_time_to_close_hours is None:
                min_time_to_close_hours = threshold_config.get_strategy("time_decay_strategy", "min_time_to_close_hours", 0.5)
            if time_decay_threshold is None:
                time_decay_threshold = threshold_config.get_strategy("time_decay_strategy", "time_decay_threshold", 0.3)
        
        # Use defaults if not provided and not using config
        self.min_signal_strength = min_signal_strength or 0.6
        self.min_time_to_close_hours = min_time_to_close_hours or 1.0
        self.early_entry_days = early_entry_days
        self.exit_before_hours = exit_before_hours
        self.time_decay_threshold = time_decay_threshold or 0.6
        self.time_decay_analyzer = TimeDecayAnalyzer()
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "time_decay_strategy"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.1.0"
    
    def get_metadata(self) -> dict:
        """Get strategy metadata."""
        return {
            "name": self.name,
            "version": self.version,
            "description": "Agent 08: Event-driven time-decay strategy with resolution proximity trading",
            "categories_preferred": ["sports", "crypto", "entertainment"],  # Fast-moving markets
            "categories_excluded": None,
            "min_volume_24h": str(Decimal("2000")),
            "min_liquidity": str(Decimal("500")),  # Reduced from 5000 for more market coverage
            "min_time_to_close_hours": self.min_time_to_close_hours,
            "max_time_to_close_hours": self.early_entry_days * 24,  # Based on early_entry_days
            "parameters": {
                "min_signal_strength": self.min_signal_strength,
                "min_time_to_close_hours": self.min_time_to_close_hours,
                "early_entry_days": self.early_entry_days,
                "exit_before_hours": self.exit_before_hours,
                "time_decay_threshold": self.time_decay_threshold,
            },
        }
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for timing strategy.
        
        Timing strategies need:
        - Tight stop-loss (timing can reverse quickly)
        - Medium take-profit (timing moves are medium-sized)
        - Time-based exit (timing edges are temporary)
        - Trailing stop (can catch extended moves)
        
        Args:
            signal: The signal that generated the position
            position_id: Position ID for the controls
            entry_price: Entry price for the position
        
        Returns:
            List of risk controls
        """
        controls = []
        
        # Stop-loss: -8% (timing can reverse)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.STOP_LOSS,
                trigger_pnl_pct=Decimal("-0.08"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "timing_reversal_protection",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Take-profit: +20% (medium timing moves)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TAKE_PROFIT,
                trigger_pnl_pct=Decimal("0.20"),
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "medium_timing_move",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Time-based exit: Based on expected hold time from signal metadata
        expected_hold_hours = signal.metadata.get("expected_hold_hours", 24)
        exit_time = datetime.now(timezone.utc) + timedelta(hours=float(expected_hold_hours))
        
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
                    "rationale": "timing_edge_temporary",
                    "expected_hold_hours": expected_hold_hours,
                    "risk_profile": "medium",
                },
            )
        )
        
        # Trailing stop: 10% (catch trends)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_price=entry_price * Decimal("0.92"),  # Initial 8% below entry
                trailing_distance=entry_price * Decimal("0.10"),  # 10% trailing distance
                status=RiskControlStatus.ACTIVE,
                created_at=datetime.now(timezone.utc),
                metadata={
                    "strategy": self.name,
                    "strategy_version": self.version,
                    "rationale": "catch_trend_extensions",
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
        """Analyze market for time-decay-optimized trading opportunity.
        
        Args:
            market: Market to analyze
            market_data: Market data including OHLCV, orderbook
            context: Strategy context with account info
        
        Returns:
            StrategyResult with signals or None
        """
        try:
            # This strategy requires end_date - timing IS the core strategy
            if not market.end_date:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=market_data.timestamp,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={
                        "reason": "no_end_date",
                        "market_id": market.id,
                        "note": "Time decay strategy requires end_date - timing is the core signal",
                    },
                )
            
            # Handle both datetime objects and ISO format strings
            if isinstance(market.end_date, str):
                from dateutil.parser import parse
                end_date = parse(market.end_date)
            else:
                end_date = market.end_date

            # Ensure timezone-aware for safe subtraction (backtest timelines are UTC-aware)
            if end_date.tzinfo is None:
                end_date = end_date.replace(tzinfo=timezone.utc)

            # Use market_data.timestamp for backtesting compatibility (not datetime.now(timezone.utc))
            current_time = market_data.timestamp
            if current_time.tzinfo is None:
                current_time = current_time.replace(tzinfo=timezone.utc)

            time_to_close = end_date - current_time
            hours_to_close = time_to_close.total_seconds() / 3600
            days_to_close = hours_to_close / 24
            
            # Skip if too close to expiry (exit buffer)
            if hours_to_close < self.exit_before_hours:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"timing": "too_close_to_expiry"},
                    metadata={
                        "market_id": market.id,
                        "hours_to_close": hours_to_close,
                        "exit_buffer": self.exit_before_hours,
                        "reason": "Within exit buffer - too close to settlement",
                    },
                )
            
            # Skip if too early (outside entry window)
            if days_to_close > self.early_entry_days:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"timing": "too_early"},
                    metadata={
                        "market_id": market.id,
                        "days_to_close": days_to_close,
                        "early_entry_days": self.early_entry_days,
                        "reason": "Too early - outside entry window",
                    },
                )
            
            # Check if in acceleration phase (exit existing positions)
            in_acceleration = self.time_decay_analyzer.detect_acceleration_phase(market, as_of_time=current_time)
            if in_acceleration:
                logger.info(
                    "acceleration_phase_detected",
                    market_id=market.id,
                    hours_to_close=hours_to_close,
                )
                # In acceleration phase, we should exit, not enter
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"timing": "in_exit_window"},
                    metadata={
                        "market_id": market.id,
                        "hours_to_close": hours_to_close,
                        "in_acceleration_phase": True,
                        "reason": "In final convergence phase - exit window",
                    },
                )
            
            # Check if we have outcomes
            if not market_data.all_outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"error": "No outcomes available", "market_id": market.id},
                )
            
            # Need OHLCV data for signal
            if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 5:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"error": "Insufficient OHLCV data", "market_id": market.id},
                )
            
            # Get current price
            latest_bar = market_data.ohlcv_bars[-1]
            current_price = latest_bar.close
            
            # Calculate simple trend (for demonstration)
            if len(market_data.ohlcv_bars) >= 10:
                old_price = market_data.ohlcv_bars[-10].close
                price_change = float((current_price - old_price) / old_price)
            else:
                old_price = market_data.ohlcv_bars[0].close
                price_change = float((current_price - old_price) / old_price)
            
            # Calculate resolution proximity score
            # Markets closer to resolution have higher urgency/opportunity
            proximity_score = self._calculate_proximity_score(hours_to_close)
            
            # Generate signal strength based on trend and time to close
            # Stronger trends + optimal timing = higher signal strength
            base_signal_strength = min(0.9, abs(price_change) * 10)  # Scale price change
            
            # Adjust by proximity score
            base_signal_strength = base_signal_strength * proximity_score
            
            # Check if we're in optimal entry window
            optimal_timing = self.time_decay_analyzer.estimate_optimal_entry_time(
                market=market,
                signal_strength=base_signal_strength,
                market_data=market_data,
                as_of_time=current_time,
            )

            # Adjust signal strength based on timing
            time_until_entry = (optimal_timing.recommended_entry - current_time).total_seconds()
            if time_until_entry > 0:
                # Not yet in optimal window - defer
                timing_decision = TimingDecision(
                    action="WAIT",
                    confidence=optimal_timing.confidence,
                    reason=optimal_timing.entry_rationale,
                    recommended_time=optimal_timing.recommended_entry,
                )
                
                logger.info(
                    "timing_decision_wait",
                    market_id=market.id,
                    wait_until=optimal_timing.recommended_entry.isoformat(),
                    reason=timing_decision.reason,
                )
                
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"timing": "wait_for_optimal"},
                    metadata={
                        "market_id": market.id,
                        "timing_decision": timing_decision.action,
                        "wait_until": optimal_timing.recommended_entry.isoformat(),
                        "reason": timing_decision.reason,
                        "hours_to_close": hours_to_close,
                    },
                )
            
            # We're in the optimal window - generate signal
            signal_strength = min(0.9, base_signal_strength * optimal_timing.confidence)
            
            if signal_strength < self.min_signal_strength:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=current_time,
                    signals=[],
                    confidence=0.0,
                    market_conditions={"signal_quality": "weak"},
                    metadata={
                        "market_id": market.id,
                        "signal_strength": signal_strength,
                        "min_required": self.min_signal_strength,
                        "reason": "Signal too weak",
                    },
                )
            
            # Determine side based on trend direction
            side = OrderSide.BUY if price_change > 0 else OrderSide.SELL
            
            _direction = SignalDirection.LONG if side == OrderSide.BUY else SignalDirection.SHORT
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.all_outcomes[0].id,
                direction=_direction,
                strength=signal_strength,
                source=self.name,
                timestamp=current_time,
                metadata={
                    "hours_to_close": hours_to_close,
                    "price_change": price_change,
                    "optimal_entry": optimal_timing.recommended_entry.isoformat(),
                    "optimal_exit": optimal_timing.recommended_exit.isoformat(),
                    "expected_hold_hours": optimal_timing.expected_hold_time.total_seconds() / 3600,
                    "expected_return": optimal_timing.expected_return,
                    "timing_confidence": optimal_timing.confidence,
                    "proximity_score": proximity_score,
                    "days_to_close": days_to_close,
                    "price": current_price,
                    "reasoning": f"Optimal timing window (entry: {optimal_timing.entry_rationale}). Expected hold: {optimal_timing.expected_hold_time}. Price trend: {price_change:.2%}",
                    "strategy": "time_decay",
                    "agent": "agent_05_timing_master",
                    "fair_value": str(self.estimate_fair_value(float(current_price), _direction, signal_strength)),
                },
            )
            
            logger.info(
                "time_decay_signal_generated",
                market_id=market.id,
                side=side,
                confidence=signal_strength,
                hours_to_close=hours_to_close,
                expected_hold_hours=optimal_timing.expected_hold_time.total_seconds() / 3600,
            )
            
            return StrategyResult(
                strategy_name=self.name,
                timestamp=current_time,
                signals=[signal],
                confidence=float(signal_strength),
                market_conditions={"timing": "optimal", "liquidity": "sufficient"},
                metadata={
                    "market_id": market.id,
                    "hours_to_close": hours_to_close,
                    "in_optimal_window": True,
                    "signal_strength": signal_strength,
                    "price_change": price_change,
                    "expected_hold_hours": optimal_timing.expected_hold_time.total_seconds() / 3600,
                    "optimal_exit": optimal_timing.recommended_exit.isoformat(),
                    "proximity_score": proximity_score,
                    "days_to_close": days_to_close,
                },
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
                timestamp=market_data.timestamp,
                signals=[],
                confidence=0.0,
                market_conditions={},
                metadata={"error": str(e), "market_id": market.id},
            )
    
    def _calculate_proximity_score(self, hours_to_close: float) -> float:
        """Calculate resolution proximity score.
        
        Markets closer to resolution have higher scores (more urgent).
        Score ranges from 0.5 (very early) to 1.0 (near resolution).
        
        Args:
            hours_to_close: Hours until market resolution
        
        Returns:
            Proximity score (0.5 to 1.0)
        """
        days_to_close = hours_to_close / 24
        
        # Proximity score: closer to resolution = higher urgency
        if days_to_close <= 1:
            # Very close to resolution - highest score
            return 1.0
        elif days_to_close <= 3:
            # Sweet spot - high score
            return 0.95
        elif days_to_close <= 7:
            # Good timing - medium-high score
            return 0.85
        elif days_to_close <= 30:
            # Medium timing - decent score
            return 0.70
        elif days_to_close <= 60:
            # Early entry - lower score
            return 0.60
        else:
            # Very early - lowest score
            return 0.50
