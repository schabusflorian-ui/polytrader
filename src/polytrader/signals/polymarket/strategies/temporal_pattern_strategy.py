"""
Temporal Pattern Recognition Strategy for Agent 5 (Timing Master).

Detects and exploits time-of-day and day-of-week patterns in prediction markets.
This strategy identifies intraday timing patterns and weekly cycles.

Features:
- Time-of-day pattern analysis (market open/close effects)
- Day-of-week behavior detection (weekend vs weekday)
- Intraday volume/volatility patterns
- Category-specific timing behaviors
- Conservative approach (limited historical data)
"""

from __future__ import annotations

from datetime import datetime, timedelta, time, timezone
from decimal import Decimal
from typing import Optional
from collections import defaultdict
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

logger = get_logger(__name__)


class TemporalPatternStrategy(BaseStrategy):
    """Agent 5: Temporal Pattern Recognition Strategy.
    
    Identifies and trades based on time-of-day and day-of-week patterns.
    Uses both empirical data and theoretical timing windows.
    """
    
    def __init__(
        self,
        min_signal_strength: float = 0.65,
        min_pattern_confidence: float = 0.60,
        high_volatility_hours: list[int] = None,  # UTC hours with high volatility
        low_volatility_hours: list[int] = None,   # UTC hours with low volatility
        preferred_days: list[str] = None,          # Preferred days of week
    ):
        """Initialize Temporal Pattern Strategy.
        
        Args:
            min_signal_strength: Minimum signal strength to trade
            min_pattern_confidence: Minimum pattern confidence score
            high_volatility_hours: Hours (UTC) with typically high volatility
            low_volatility_hours: Hours (UTC) with typically low volatility
            preferred_days: Days of week to prefer trading
        """
        super().__init__()
        self.min_signal_strength = min_signal_strength
        self.min_pattern_confidence = min_pattern_confidence
        
        # Default timing windows (based on market behavior theory)
        # Market open hours: 13:00-15:00 UTC (8-10 AM EST) - high volume
        # Market close hours: 20:00-22:00 UTC (3-5 PM EST) - high volume
        self.high_volatility_hours = high_volatility_hours or [13, 14, 15, 20, 21, 22]
        self.low_volatility_hours = low_volatility_hours or [0, 1, 2, 3, 4, 5, 6]
        
        # Prefer weekdays for most markets (more activity)
        self.preferred_days = preferred_days or ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return "temporal_pattern_strategy"
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return "1.0.0"
    
    def get_metadata(self) -> dict:
        """Get strategy metadata."""
        return {
            "name": self.name,
            "version": self.version,
            "description": "Agent 5: Temporal pattern recognition using time-of-day and day-of-week signals",
            "categories_preferred": ["sports", "crypto", "entertainment", "politics"],
            "categories_excluded": None,
            "min_volume_24h": str(Decimal("1000")),
            "min_liquidity": str(Decimal("3000")),
            "min_time_to_close_hours": 2.0,  # Need some time for patterns to play out
            "max_time_to_close_hours": 720,  # 30 days
            "parameters": {
                "min_signal_strength": self.min_signal_strength,
                "min_pattern_confidence": self.min_pattern_confidence,
                "high_volatility_hours": self.high_volatility_hours,
                "low_volatility_hours": self.low_volatility_hours,
                "preferred_days": self.preferred_days,
            },
        }
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> list[RiskControl]:
        """Get risk controls for temporal pattern strategy.
        
        Pattern strategies need:
        - Medium stop-loss (patterns can fail)
        - Medium take-profit (patterns have defined targets)
        - Time-based exit (patterns are short-term)
        
        Args:
            signal: The signal that generated the position
            position_id: Position ID for the controls
            entry_price: Entry price for the position
        
        Returns:
            List of risk controls
        """
        controls = []
        
        # Stop-loss: -8% (pattern failures)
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
                    "rationale": "pattern_failure_protection",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Take-profit: +20% (pattern plays out)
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
                    "rationale": "pattern_target_reached",
                    "risk_profile": "medium",
                },
            )
        )
        
        # Time-based exit: 2-3 days (patterns are short-term)
        exit_time = datetime.now(timezone.utc) + timedelta(days=2.5)
        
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
                    "rationale": "short_term_patterns",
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
        """Analyze market for temporal pattern opportunities.
        
        Args:
            market: Market to analyze
            market_data: Market data including OHLCV with timestamps
            context: Strategy context with account info
        
        Returns:
            StrategyResult with signals or empty
        """
        try:
            # Check if we have OHLCV data
            if not market_data.ohlcv_bars or len(market_data.ohlcv_bars) < 10:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={"error": "Insufficient OHLCV data for pattern analysis"}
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
            
            # Get current time (use simulation time for backtest compat)
            now = context.current_time or datetime.now(timezone.utc)
            current_hour = now.hour
            current_day = now.strftime("%A")
            
            # Analyze time-of-day pattern
            tod_score, tod_reason = self._analyze_time_of_day(current_hour, market.category)
            
            # Analyze day-of-week pattern
            dow_score, dow_reason = self._analyze_day_of_week(current_day, market.category)
            
            # Analyze intraday volatility from OHLCV data
            volatility_score, volatility_reason = self._analyze_intraday_volatility(market_data.ohlcv_bars)
            
            # Combined pattern confidence
            pattern_confidence = (tod_score + dow_score + volatility_score) / 3.0
            
            # Check minimum confidence
            if pattern_confidence < self.min_pattern_confidence:
                return StrategyResult(
                    strategy_name=self.name,
                    timestamp=datetime.now(timezone.utc),
                    confidence=0.0,
                    market_conditions={},
                    signals=[],
                    metadata={
                        "market_id": market.id,
                        "pattern_confidence": pattern_confidence,
                        "min_required": self.min_pattern_confidence,
                        "tod_score": tod_score,
                        "dow_score": dow_score,
                        "volatility_score": volatility_score,
                        "reason": "Pattern confidence too low",
                    }
                )
            
            # Calculate price trend
            latest_bar = market_data.ohlcv_bars[-1]
            current_price = latest_bar.close
            
            if len(market_data.ohlcv_bars) >= 20:
                old_price = market_data.ohlcv_bars[-20].close
                price_change = float((current_price - old_price) / old_price)
            else:
                old_price = market_data.ohlcv_bars[0].close
                price_change = float((current_price - old_price) / old_price)
            
            # Generate signal strength based on pattern + trend
            base_signal_strength = min(0.9, abs(price_change) * 8)  # Base on price movement
            signal_strength = base_signal_strength * pattern_confidence
            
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
                        "pattern_confidence": pattern_confidence,
                        "reason": "Signal too weak",
                    }
                )
            
            # Determine side based on pattern + trend
            # High volatility periods favor trend continuation
            # Low volatility periods favor mean reversion
            if tod_score > 0.7:  # High volatility window
                side = OrderSide.BUY if price_change > 0 else OrderSide.SELL
                reasoning_type = "trend_continuation"
            else:  # Low volatility window
                side = OrderSide.SELL if price_change > 0 else OrderSide.BUY
                reasoning_type = "mean_reversion"
            
            _direction = SignalDirection.LONG if side == OrderSide.BUY else SignalDirection.SHORT
            signal = Signal(
                market_id=market.id,
                outcome_id=market_data.all_outcomes[0].id,
                direction=_direction,
                strength=signal_strength,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "pattern_confidence": pattern_confidence,
                    "tod_score": tod_score,
                    "tod_reason": tod_reason,
                    "dow_score": dow_score,
                    "dow_reason": dow_reason,
                    "volatility_score": volatility_score,
                    "volatility_reason": volatility_reason,
                    "current_hour": current_hour,
                    "current_day": current_day,
                    "price_change": price_change,
                    "reasoning_type": reasoning_type,
                    "price": current_price,
                    "reasoning": f"Temporal pattern detected ({reasoning_type}). ToD: {tod_reason}. DoW: {dow_reason}. Volatility: {volatility_reason}. Price trend: {price_change:.2%}",
                    "strategy": "temporal_pattern",
                    "agent": "agent_05_timing_master",
                    "fair_value": str(self.estimate_fair_value(float(current_price), _direction, signal_strength)),
                },
            )
            
            logger.info(
                "temporal_pattern_signal",
                market_id=market.id,
                side=side,
                confidence=signal_strength,
                pattern_confidence=pattern_confidence,
                current_hour=current_hour,
                current_day=current_day,
            )
            
            return StrategyResult(
                strategy_name=self.name,
                timestamp=datetime.now(timezone.utc),
                confidence=0.0,
                market_conditions={},
                signals=[signal],
                metadata={
                    "market_id": market.id,
                    "pattern_confidence": pattern_confidence,
                    "tod_score": tod_score,
                    "dow_score": dow_score,
                    "volatility_score": volatility_score,
                    "signal_strength": signal_strength,
                    "reasoning_type": reasoning_type,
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
    
    def _analyze_time_of_day(self, current_hour: int, category: Optional[str]) -> tuple[float, str]:
        """Analyze time-of-day pattern.
        
        Args:
            current_hour: Current hour (UTC)
            category: Market category
        
        Returns:
            Tuple of (score 0.0-1.0, reasoning string)
        """
        # High volatility hours (market open/close in US)
        if current_hour in self.high_volatility_hours:
            return (0.85, f"High activity hour ({current_hour}:00 UTC)")
        
        # Low volatility hours (overnight)
        elif current_hour in self.low_volatility_hours:
            return (0.50, f"Low activity hour ({current_hour}:00 UTC)")
        
        # Normal hours
        else:
            return (0.65, f"Normal activity hour ({current_hour}:00 UTC)")
    
    def _analyze_day_of_week(self, current_day: str, category: Optional[str]) -> tuple[float, str]:
        """Analyze day-of-week pattern.
        
        Args:
            current_day: Current day name
            category: Market category
        
        Returns:
            Tuple of (score 0.0-1.0, reasoning string)
        """
        cat = (category or "").lower()
        
        # Sports markets: Weekends are prime time
        if "sport" in cat:
            if current_day in ["Saturday", "Sunday"]:
                return (0.90, f"Weekend sports activity ({current_day})")
            else:
                return (0.60, f"Weekday sports ({current_day})")
        
        # Crypto markets: 24/7 but weekdays have more volume
        elif "crypto" in cat:
            if current_day in self.preferred_days:
                return (0.75, f"Weekday crypto volume ({current_day})")
            else:
                return (0.65, f"Weekend crypto ({current_day})")
        
        # Politics/General: Weekdays preferred
        else:
            if current_day in self.preferred_days:
                return (0.80, f"Weekday activity ({current_day})")
            else:
                return (0.60, f"Weekend activity ({current_day})")
    
    def _analyze_intraday_volatility(self, ohlcv_bars: list) -> tuple[float, str]:
        """Analyze intraday volatility from recent bars.
        
        Args:
            ohlcv_bars: List of OHLCV bars
        
        Returns:
            Tuple of (score 0.0-1.0, reasoning string)
        """
        if len(ohlcv_bars) < 5:
            return (0.65, "Insufficient data for volatility analysis")
        
        # Calculate recent volatility (last 10 bars)
        recent_bars = ohlcv_bars[-10:]
        volatility_sum = 0.0
        
        for bar in recent_bars:
            # High-low range as % of close
            bar_volatility = float((bar.high - bar.low) / bar.close)
            volatility_sum += bar_volatility
        
        avg_volatility = volatility_sum / len(recent_bars)
        
        # Score based on volatility
        if avg_volatility > 0.05:  # High volatility
            return (0.85, f"High intraday volatility ({avg_volatility:.2%})")
        elif avg_volatility > 0.02:  # Medium volatility
            return (0.70, f"Medium intraday volatility ({avg_volatility:.2%})")
        else:  # Low volatility
            return (0.55, f"Low intraday volatility ({avg_volatility:.2%})")
