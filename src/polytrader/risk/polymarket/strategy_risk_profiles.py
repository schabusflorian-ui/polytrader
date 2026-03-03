"""
Strategy-type-specific risk profiles.

Extends EdgeDecayModel patterns to all strategy types (not just arbitrage).
Each strategy type has optimal risk controls matching its trading characteristics.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class StrategyType(Enum):
    """Strategy types with different risk characteristics."""

    # Arbitrage types (leverage existing EdgeDecayModel)
    ARBITRAGE_MICROSTRUCTURE = "arbitrage_microstructure"
    ARBITRAGE_STATISTICAL = "arbitrage_statistical"
    ARBITRAGE_CORRELATION = "arbitrage_correlation"

    # Directional types
    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    VALUE = "value"

    # Following types
    WHALE_FOLLOWING = "whale_following"
    SENTIMENT_FOLLOWING = "sentiment_following"

    # Event-driven types
    TAIL_RISK = "tail_risk"
    NEWS_EVENT = "news_event"

    # Default
    DEFAULT = "default"


@dataclass
class StrategyRiskProfile:
    """Risk profile for a strategy type."""

    strategy_type: StrategyType
    stop_loss_pct: Optional[Decimal]  # None for custom/event-driven
    take_profit_pct: Optional[Decimal]  # None for resolution-based
    max_hold_hours: Optional[int]  # None for open-ended
    urgency: str  # "HIGH", "MEDIUM", "LOW"
    description: str
    edge_based: bool = False  # True if stop/TP calculated from edge
    trailing_stop_enabled: bool = False  # Enable trailing stop for trends


@dataclass
class RiskControls:
    """Calculated risk controls for a position."""

    stop_loss_pct: Decimal
    take_profit_pct: Optional[Decimal]  # None = hold to resolution
    time_exit_at: Optional[datetime]  # None = no time exit
    trailing_stop_pct: Optional[Decimal] = None
    urgency: str = "MEDIUM"
    hold_to_resolution: bool = False  # True for value strategies


class StrategyRiskProfileModel:
    """
    Model for strategy-type-specific risk controls.

    Extends EdgeDecayModel patterns to ALL strategy types, not just arbitrage.
    Each strategy type has optimal risk controls matching its characteristics.

    Strategy Type Profiles:

    1. Momentum:
       - Stop loss: -7% (avoid false breakouts)
       - Take profit: +15% (ride trends)
       - Max hold: 7 days
       - Trailing stop: Enabled (protect gains)

    2. Mean Reversion:
       - Stop loss: -12% (allow drawdown for mean reversion)
       - Take profit: +8% (quick profits on reversion)
       - Max hold: 3 days
       - Urgency: MEDIUM

    3. Value:
       - Stop loss: -15% (conviction-based, wide stops)
       - Take profit: Resolution (hold to outcome)
       - Max hold: 30 days
       - Urgency: LOW

    4. Whale Following:
       - Stop loss: -8% (follow smart money)
       - Take profit: +12% (exit before crowd)
       - Max hold: 5 days
       - Urgency: MEDIUM

    5. Tail Risk:
       - Stop loss: Custom event-driven
       - Take profit: Event-driven
       - Hold to resolution: True
       - Urgency: CUSTOM

    Example:
        ```python
        model = StrategyRiskProfileModel()

        # Get optimal risk controls
        controls = model.calculate_risk_controls(
            strategy_type="momentum",
            entry_price=Decimal("0.65"),
            signal_strength=0.75,
        )

        # controls.stop_loss_pct = -0.07 (7% stop)
        # controls.take_profit_pct = 0.15 (15% profit)
        # controls.trailing_stop_pct = 0.08 (8% trailing)
        ```
    """

    # Strategy risk profiles
    RISK_PROFILES = {
        StrategyType.MOMENTUM: StrategyRiskProfile(
            strategy_type=StrategyType.MOMENTUM,
            stop_loss_pct=Decimal("-0.07"),  # -7%
            take_profit_pct=Decimal("0.20"),  # +20% (widened from 15% to let winners run)
            max_hold_hours=168,  # 7 days
            urgency="MEDIUM",
            description="Trend-following with moderate stops and wide trailing profit",
            trailing_stop_enabled=True,
        ),
        StrategyType.MEAN_REVERSION: StrategyRiskProfile(
            strategy_type=StrategyType.MEAN_REVERSION,
            stop_loss_pct=Decimal("-0.12"),  # -12%
            take_profit_pct=Decimal("0.08"),  # +8%
            max_hold_hours=72,  # 3 days
            urgency="MEDIUM",
            description="Mean reversion with wider stops, quick profits",
        ),
        StrategyType.VALUE: StrategyRiskProfile(
            strategy_type=StrategyType.VALUE,
            stop_loss_pct=Decimal("-0.15"),  # -15%
            take_profit_pct=None,  # Hold to resolution
            max_hold_hours=720,  # 30 days
            urgency="LOW",
            description="Value investing with wide stops, hold to resolution",
        ),
        StrategyType.WHALE_FOLLOWING: StrategyRiskProfile(
            strategy_type=StrategyType.WHALE_FOLLOWING,
            stop_loss_pct=Decimal("-0.08"),  # -8%
            take_profit_pct=Decimal("0.12"),  # +12%
            max_hold_hours=120,  # 5 days
            urgency="MEDIUM",
            description="Follow smart money with moderate risk controls",
        ),
        StrategyType.SENTIMENT_FOLLOWING: StrategyRiskProfile(
            strategy_type=StrategyType.SENTIMENT_FOLLOWING,
            stop_loss_pct=Decimal("-0.10"),  # -10%
            take_profit_pct=Decimal("0.10"),  # +10%
            max_hold_hours=48,  # 2 days
            urgency="MEDIUM",
            description="Sentiment-driven with balanced risk/reward",
        ),
        StrategyType.TAIL_RISK: StrategyRiskProfile(
            strategy_type=StrategyType.TAIL_RISK,
            stop_loss_pct=None,  # Event-driven
            take_profit_pct=None,  # Event-driven
            max_hold_hours=None,  # Hold to resolution
            urgency="CUSTOM",
            description="Tail risk optionality with event-driven exits",
        ),
        StrategyType.NEWS_EVENT: StrategyRiskProfile(
            strategy_type=StrategyType.NEWS_EVENT,
            stop_loss_pct=Decimal("-0.05"),  # -5%
            take_profit_pct=Decimal("0.20"),  # +20%
            max_hold_hours=24,  # 1 day
            urgency="HIGH",
            description="News-driven with tight stops, large targets",
        ),
        StrategyType.DEFAULT: StrategyRiskProfile(
            strategy_type=StrategyType.DEFAULT,
            stop_loss_pct=Decimal("-0.10"),  # -10%
            take_profit_pct=Decimal("0.20"),  # +20%
            max_hold_hours=168,  # 7 days
            urgency="MEDIUM",
            description="Default conservative profile",
        ),
    }

    # Arbitrage types use EdgeDecayModel (map to that system)
    ARBITRAGE_TYPES_TO_EDGE_DECAY = {
        StrategyType.ARBITRAGE_MICROSTRUCTURE: "microstructure",
        StrategyType.ARBITRAGE_STATISTICAL: "statistical",
        StrategyType.ARBITRAGE_CORRELATION: "correlation",
    }

    def __init__(
        self,
        min_stop_loss: Decimal = Decimal("-0.20"),  # -20% maximum loss
        max_stop_loss: Decimal = Decimal("-0.02"),  # -2% minimum loss
        min_take_profit: Decimal = Decimal("0.02"),  # 2% minimum profit
        max_take_profit: Decimal = Decimal("0.50"),  # 50% maximum profit
    ):
        """
        Initialize strategy risk profile model.

        Args:
            min_stop_loss: Minimum stop loss percentage (most negative).
            max_stop_loss: Maximum stop loss percentage (least negative).
            min_take_profit: Minimum take profit percentage.
            max_take_profit: Maximum take profit percentage.
        """
        self.min_stop_loss = min_stop_loss
        self.max_stop_loss = max_stop_loss
        self.min_take_profit = min_take_profit
        self.max_take_profit = max_take_profit

    def calculate_risk_controls(
        self,
        strategy_type: str,
        entry_price: Optional[Decimal] = None,
        signal_strength: Optional[float] = None,
        market_volatility: Optional[Decimal] = None,
        entry_edge: Optional[Decimal] = None,  # For arbitrage strategies
    ) -> RiskControls:
        """
        Calculate optimal risk controls based on strategy type.

        Args:
            strategy_type: Type of strategy (e.g., "momentum", "mean_reversion").
            entry_price: Entry price for position.
            signal_strength: Signal strength/confidence (0.0-1.0).
            market_volatility: Market volatility (optional).
            entry_edge: Entry edge for arbitrage strategies (optional).

        Returns:
            RiskControls with optimal stops and exits.
        """
        # Map string to enum
        try:
            strategy_type_enum = StrategyType(strategy_type)
        except ValueError:
            logger.warning(
                "unknown_strategy_type",
                strategy_type=strategy_type,
                defaulting_to="default",
            )
            strategy_type_enum = StrategyType.DEFAULT

        # For arbitrage types, delegate to EdgeDecayModel
        if strategy_type_enum in self.ARBITRAGE_TYPES_TO_EDGE_DECAY:
            return self._calculate_arbitrage_controls(
                strategy_type_enum, entry_edge, market_volatility
            )

        # Get risk profile
        profile = self.RISK_PROFILES.get(
            strategy_type_enum, self.RISK_PROFILES[StrategyType.DEFAULT]
        )

        # Custom/event-driven strategies (Tail Risk)
        if profile.stop_loss_pct is None or profile.take_profit_pct is None:
            return RiskControls(
                stop_loss_pct=Decimal("-0.20"),  # Conservative fallback
                take_profit_pct=None,  # Event-driven
                time_exit_at=None,  # Hold to resolution
                urgency=profile.urgency,
                hold_to_resolution=True,
            )

        # Calculate stop loss
        stop_loss = profile.stop_loss_pct

        # Adjust for signal strength (stronger signal = tighter stop)
        if signal_strength is not None:
            # High confidence → tighter stop (less room for error)
            confidence_adjustment = (1.0 - signal_strength) * 0.3
            stop_loss = stop_loss * Decimal(str(1.0 + confidence_adjustment))

        # Adjust for volatility (higher vol = wider stop)
        if market_volatility:
            volatility_adjustment = market_volatility * Decimal("1.5")
            stop_loss = min(stop_loss, -(volatility_adjustment))  # More negative

        # Apply bounds
        stop_loss = max(self.min_stop_loss, min(stop_loss, self.max_stop_loss))

        # Calculate take profit
        take_profit = profile.take_profit_pct

        if take_profit is not None:
            # Adjust for signal strength (stronger signal = higher target)
            if signal_strength is not None:
                confidence_adjustment = signal_strength * 0.2
                take_profit = take_profit * Decimal(str(1.0 + confidence_adjustment))

            # Apply bounds
            take_profit = max(self.min_take_profit, min(take_profit, self.max_take_profit))

            # Ensure take profit > stop loss (risk/reward ratio)
            min_reward = abs(stop_loss) * Decimal("1.5")  # At least 1.5:1 R/R
            take_profit = max(take_profit, min_reward)

        # Calculate time exit
        time_exit_at = None
        if profile.max_hold_hours is not None:
            time_exit_at = datetime.now(timezone.utc) + timedelta(hours=profile.max_hold_hours)

        # Trailing stop for momentum strategies (wider to let trends breathe)
        trailing_stop = None
        if profile.trailing_stop_enabled:
            trailing_stop = abs(stop_loss) * Decimal("1.5")  # 150% of stop loss (~10.5%)

        controls = RiskControls(
            stop_loss_pct=stop_loss,
            take_profit_pct=take_profit,
            time_exit_at=time_exit_at,
            trailing_stop_pct=trailing_stop,
            urgency=profile.urgency,
            hold_to_resolution=(take_profit is None),
        )

        logger.debug(
            "strategy_risk_controls_calculated",
            strategy_type=strategy_type,
            stop_loss_pct=str(stop_loss),
            take_profit_pct=str(take_profit) if take_profit else "resolution",
            time_exit_hours=profile.max_hold_hours,
            trailing_stop=trailing_stop is not None,
            urgency=profile.urgency,
        )

        return controls

    def _calculate_arbitrage_controls(
        self,
        strategy_type_enum: StrategyType,
        entry_edge: Optional[Decimal],
        market_volatility: Optional[Decimal],
    ) -> RiskControls:
        """
        Calculate risk controls for arbitrage strategies using EdgeDecayModel.

        Args:
            strategy_type_enum: Arbitrage strategy type.
            entry_edge: Entry edge (required for arbitrage).
            market_volatility: Market volatility.

        Returns:
            RiskControls from EdgeDecayModel.
        """
        from polytrader.risk.polymarket.edge_decay_model import EdgeDecayModel

        # Default edge if not provided
        if entry_edge is None:
            entry_edge = Decimal("0.02")  # 2% default

        # Map to EdgeDecayModel arbitrage type
        arbitrage_type_str = self.ARBITRAGE_TYPES_TO_EDGE_DECAY.get(
            strategy_type_enum, "statistical"
        )

        # Use EdgeDecayModel
        edge_model = EdgeDecayModel()
        edge_controls = edge_model.calculate_optimal_risk_controls(
            arbitrage_type=arbitrage_type_str,
            entry_edge=entry_edge,
            market_volatility=market_volatility,
        )

        # Convert to StrategyRiskControls format
        return RiskControls(
            stop_loss_pct=-edge_controls.stop_loss_pct,  # Negate for consistency
            take_profit_pct=edge_controls.take_profit_pct,
            time_exit_at=edge_controls.time_exit_at,
            trailing_stop_pct=edge_controls.trailing_stop_pct,
            urgency=edge_controls.urgency,
        )

    def get_profile(self, strategy_type: str) -> Optional[StrategyRiskProfile]:
        """
        Get risk profile for a strategy type.

        Args:
            strategy_type: Strategy type string.

        Returns:
            StrategyRiskProfile or None if not found.
        """
        try:
            strategy_type_enum = StrategyType(strategy_type)
            return self.RISK_PROFILES.get(strategy_type_enum)
        except ValueError:
            return None
