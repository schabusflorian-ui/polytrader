"""
Type aliases and enumerations for the polytrader domain.

This module defines the core types used throughout the system for
trading operations, orders, positions, and signals.
"""

from __future__ import annotations

from enum import Enum, IntEnum
# StrEnum is only available in Python 3.11+, provide backward compatibility
try:
    from enum import StrEnum
except ImportError:
    # Python 3.9/3.10 compatibility
    class StrEnum(str, Enum):
        """String Enum for Python < 3.11"""
        pass
from typing import Literal, Union

# Type aliases for common trading concepts
Symbol = str  # Trading symbol (e.g., "BTCUSD", "AAPL") - legacy, use MarketID + OutcomeID for Polymarket
MarketID = str  # Polymarket market ID
OutcomeID = str  # Polymarket outcome ID
Timestamp = str  # ISO 8601 timestamp string (UTC)
Decimal = str  # Decimal values as strings to avoid floating point issues


class OrderSide(IntEnum):
    """Order side: buy or sell."""

    BUY = 1
    SELL = -1

    def __str__(self) -> str:
        """Return human-readable string representation."""
        return "BUY" if self == OrderSide.BUY else "SELL"


class OrderType(Enum):
    """Order type: market, limit, stop, etc."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class OrderStatus(Enum):
    """Order status in the lifecycle."""

    PENDING = "PENDING"  # Created but not yet submitted
    SUBMITTED = "SUBMITTED"  # Sent to broker, awaiting acknowledgment
    ACKNOWLEDGED = "ACKNOWLEDGED"  # Broker confirmed receipt
    PARTIALLY_FILLED = "PARTIALLY_FILLED"  # Some quantity filled
    FILLED = "FILLED"  # Fully executed
    CANCELLED = "CANCELLED"  # Cancelled before fill
    REJECTED = "REJECTED"  # Broker rejected the order
    EXPIRED = "EXPIRED"  # Order expired (time-based)

    def __str__(self) -> str:
        """Return string representation."""
        return self.value

    def is_terminal(self) -> bool:
        """Check if this status is terminal (no further transitions possible)."""
        return self in (
            OrderStatus.FILLED,
            OrderStatus.CANCELLED,
            OrderStatus.REJECTED,
            OrderStatus.EXPIRED,
        )

    def is_active(self) -> bool:
        """Check if order is still active (can be filled or cancelled)."""
        return self in (
            OrderStatus.SUBMITTED,
            OrderStatus.ACKNOWLEDGED,
            OrderStatus.PARTIALLY_FILLED,
        )


class PositionDirection(Enum):
    """Position direction: long, short, or flat."""

    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value

    @classmethod
    def from_quantity(cls, quantity: float) -> PositionDirection:
        """Determine direction from quantity.

        Args:
            quantity: Position quantity (positive = long, negative = short, zero = flat).

        Returns:
            Position direction.
        """
        if quantity > 0:
            return PositionDirection.LONG
        elif quantity < 0:
            return PositionDirection.SHORT
        else:
            return PositionDirection.FLAT


class Timeframe(Enum):
    """Candlestick/bar timeframe."""

    TICK = "TICK"
    SECOND_1 = "1s"
    SECOND_5 = "5s"
    SECOND_15 = "15s"
    SECOND_30 = "30s"
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    MINUTE_30 = "30m"
    HOUR_1 = "1h"
    HOUR_4 = "4h"
    HOUR_12 = "12h"
    DAY_1 = "1d"
    WEEK_1 = "1w"
    MONTH_1 = "1M"

    def __str__(self) -> str:
        """Return string representation."""
        return self.value


class SignalDirection(IntEnum):
    """Trading signal direction."""

    LONG = 1  # Buy signal
    SHORT = -1  # Sell signal
    NEUTRAL = 0  # No signal

    def __str__(self) -> str:
        """Return human-readable string representation."""
        if self == SignalDirection.LONG:
            return "LONG"
        elif self == SignalDirection.SHORT:
            return "SHORT"
        else:
            return "NEUTRAL"


# Type aliases for signal strength (0.0 to 1.0)
SignalStrength = float  # Range: [0.0, 1.0], where 1.0 is maximum confidence

# Type alias for price (use Decimal in practice, but type hint as float for now)
Price = float

# Type alias for quantity
Quantity = float

# Type alias for JSON-serializable metadata values
# Supports primitives that can be stored in JSONB and serialized to JSON
MetadataValue = Union[str, int, float, bool, None]


class RiskControlType(StrEnum):
    """Risk control types for automated position management."""

    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TRAILING_STOP = "trailing_stop"
    TIME_BASED_EXIT = "time_based_exit"
    PORTFOLIO_STOP = "portfolio_stop"


class RiskControlStatus(StrEnum):
    """Risk control status in lifecycle."""

    ACTIVE = "active"
    TRIGGERED = "triggered"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


# =============================================================================
# Market Regime Types (Unified)
# =============================================================================


class MarketRegime(StrEnum):
    """
    Unified market regime classification for strategy adaptation.
    
    Consolidates regime definitions from:
    - signals/polymarket/regime_detector.py
    - analytics/factors/regime_detector.py
    - backtest/regime_detector.py
    - analytics/regime/markov_regime_model.py
    
    Categories:
    - Volatility-based: CALM, VOLATILE, HIGH_VOLATILITY, LOW_VOLATILITY, STABLE
    - Trend-based: TRENDING, TRENDING_UP, TRENDING_DOWN, MEAN_REVERTING
    - Market efficiency: EFFICIENT, INEFFICIENT
    - Risk states: CRISIS, STRESS, BREAKOUT
    - Default: NORMAL, UNKNOWN
    """
    # Volatility regimes
    CALM = "calm"
    VOLATILE = "volatile"
    HIGH_VOLATILITY = "high_volatility"
    LOW_VOLATILITY = "low_volatility"
    STABLE = "stable"
    
    # Trend regimes
    TRENDING = "trending"
    TRENDING_UP = "trending_up"
    TRENDING_DOWN = "trending_down"
    MEAN_REVERTING = "mean_reverting"
    TRENDING_VOLATILE = "trending_volatile"
    
    # Market efficiency regimes
    EFFICIENT = "efficient"
    INEFFICIENT = "inefficient"
    
    # Risk regimes
    CRISIS = "crisis"
    STRESS = "stress"
    BREAKOUT = "breakout"
    
    # Default/unknown
    NORMAL = "normal"
    UNKNOWN = "unknown"
    
    @classmethod
    def from_legacy_string(cls, value: str) -> "MarketRegime":
        """Convert legacy string regime to MarketRegime enum.
        
        Handles various string formats from different implementations.
        
        Args:
            value: Legacy string regime value.
            
        Returns:
            Corresponding MarketRegime enum value.
        """
        # Normalize to lowercase
        normalized = value.lower().strip()
        
        # Direct mapping
        try:
            return cls(normalized)
        except ValueError:
            pass
        
        # Legacy mappings
        legacy_map = {
            "high_vol": cls.HIGH_VOLATILITY,
            "low_vol": cls.LOW_VOLATILITY,
            "default": cls.NORMAL,
        }
        
        return legacy_map.get(normalized, cls.UNKNOWN)


class RiskRegime(StrEnum):
    """
    Risk-focused regime for dynamic limit adjustment.
    
    Used by DynamicLimitAdjuster to scale position limits based on
    market stress conditions.
    
    Scaling factors:
    - NORMAL: 100% of base limits
    - ELEVATED: 85% of base limits
    - VOLATILE: 75% of base limits
    - STRESS: 50% of base limits
    - CRISIS: 25% of base limits
    """
    NORMAL = "normal"
    ELEVATED = "elevated"
    VOLATILE = "volatile"
    STRESS = "stress"
    CRISIS = "crisis"
    
    def get_limit_multiplier(self) -> float:
        """Get position limit multiplier for this regime.
        
        Returns:
            Multiplier to apply to base position limits (0.25 to 1.0).
        """
        multipliers = {
            RiskRegime.NORMAL: 1.0,
            RiskRegime.ELEVATED: 0.85,
            RiskRegime.VOLATILE: 0.75,
            RiskRegime.STRESS: 0.5,
            RiskRegime.CRISIS: 0.25,
        }
        return multipliers.get(self, 1.0)
    
    @classmethod
    def from_volatility(cls, volatility: float) -> "RiskRegime":
        """Determine risk regime from volatility measure.
        
        Args:
            volatility: Volatility measure (0.0 to 1.0+).
            
        Returns:
            Appropriate RiskRegime based on volatility thresholds.
        """
        if volatility >= 0.6:
            return cls.CRISIS
        elif volatility >= 0.4:
            return cls.STRESS
        elif volatility >= 0.25:
            return cls.VOLATILE
        elif volatility >= 0.15:
            return cls.ELEVATED
        else:
            return cls.NORMAL


class KellyRegime(StrEnum):
    """
    Kelly sizing regime for bet size adjustment.
    
    Used by Kelly engine to scale position sizes based on market conditions.
    
    Scaling factors:
    - CALM: 100% of calculated Kelly fraction
    - VOLATILE: 70% of calculated Kelly fraction
    - CRISIS: 40% of calculated Kelly fraction
    """
    CALM = "calm"
    VOLATILE = "volatile"
    CRISIS = "crisis"
    
    def get_kelly_multiplier(self) -> float:
        """Get Kelly fraction multiplier for this regime.
        
        Returns:
            Multiplier to apply to calculated Kelly fraction (0.4 to 1.0).
        """
        multipliers = {
            KellyRegime.CALM: 1.0,
            KellyRegime.VOLATILE: 0.7,
            KellyRegime.CRISIS: 0.4,
        }
        return multipliers.get(self, 1.0)
    
    @classmethod
    def from_market_regime(cls, regime: MarketRegime) -> "KellyRegime":
        """Convert MarketRegime to KellyRegime.
        
        Args:
            regime: MarketRegime to convert.
            
        Returns:
            Corresponding KellyRegime.
        """
        # Crisis indicators
        if regime in (MarketRegime.CRISIS, MarketRegime.STRESS):
            return cls.CRISIS
        
        # Volatile indicators
        if regime in (
            MarketRegime.VOLATILE,
            MarketRegime.HIGH_VOLATILITY,
            MarketRegime.TRENDING_VOLATILE,
            MarketRegime.BREAKOUT,
        ):
            return cls.VOLATILE
        
        # Calm indicators (default)
        return cls.CALM
