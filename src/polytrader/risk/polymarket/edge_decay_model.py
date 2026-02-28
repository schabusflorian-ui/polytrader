"""
Edge decay modeling for dynamic risk controls.

Models how quickly arbitrage edges decay to determine optimal:
- Stop loss levels
- Take profit targets
- Time-based exits
- Position sizing adjustments
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ArbitrageType(Enum):
    """Types of arbitrage with different decay characteristics."""
    
    MICROSTRUCTURE = "microstructure"  # Order book imbalance
    STATISTICAL = "statistical"  # Probability sum deviation
    CORRELATION = "correlation"  # Correlation-based
    CROSS_PLATFORM = "cross_platform"  # Cross-exchange
    TRIANGULAR = "triangular"  # Multi-leg logical
    TEMPORAL = "temporal"  # Time-based


@dataclass
class EdgeDecayProfile:
    """Edge decay profile for an arbitrage type."""
    
    arbitrage_type: ArbitrageType
    half_life_seconds: int  # Time for edge to decay to 50%
    stop_loss_pct: Decimal  # Optimal stop loss (% of edge)
    take_profit_multiplier: Decimal  # Take profit as multiple of edge
    time_exit_seconds: int  # Optimal time exit
    urgency: str  # "HIGH", "MEDIUM", "LOW"
    description: str


@dataclass
class RiskControls:
    """Calculated risk controls for a position."""
    
    stop_loss_pct: Decimal
    take_profit_pct: Decimal
    time_exit_at: datetime
    trailing_stop_pct: Optional[Decimal] = None
    urgency: str = "MEDIUM"


class EdgeDecayModel:
    """
    Model arbitrage edge half-life for dynamic risk management.
    
    Key insight: Different arbitrage types decay at different rates.
    Static risk controls (fixed 1.5% stop) are wrong. Optimal stops should
    match edge decay characteristics.
    
    Arbitrage Type Profiles:
    
    1. Microstructure (Order Book Imbalance):
       - Half-life: 30-90 seconds
       - Stop loss: 20% of edge or 0.3% min (tight)
       - Time exit: 2 minutes (fast decay)
       - Urgency: HIGH
    
    2. Statistical (Probability Sum):
       - Half-life: 3-15 minutes
       - Stop loss: 40% of edge or 1.0% min (moderate)
       - Time exit: 10 minutes (medium decay)
       - Urgency: MEDIUM
    
    3. Correlation:
       - Half-life: 2-24 hours
       - Stop loss: 60% of edge or 2.5% min (wide)
       - Time exit: 48 hours (slow decay)
       - Urgency: LOW
    
    Example:
        ```python
        model = EdgeDecayModel()
        
        # Get optimal risk controls
        controls = model.calculate_optimal_risk_controls(
            arbitrage_type="statistical",
            entry_edge=Decimal("0.025"),  # 2.5% edge
            market_volatility=Decimal("0.01"),
        )
        
        # controls.stop_loss_pct = 1.0%
        # controls.take_profit_pct = 3.0%
        # controls.time_exit_at = now + 10 minutes
        ```
    """
    
    # Edge decay profiles by arbitrage type
    DECAY_PROFILES = {
        ArbitrageType.MICROSTRUCTURE: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.MICROSTRUCTURE,
            half_life_seconds=60,  # 1 minute
            stop_loss_pct=Decimal("0.20"),  # 20% of edge
            take_profit_multiplier=Decimal("0.8"),  # 80% of edge
            time_exit_seconds=120,  # 2 minutes
            urgency="HIGH",
            description="Fast-decaying microstructure edge",
        ),
        ArbitrageType.STATISTICAL: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.STATISTICAL,
            half_life_seconds=420,  # 7 minutes
            stop_loss_pct=Decimal("0.40"),  # 40% of edge
            take_profit_multiplier=Decimal("1.2"),  # 120% of edge
            time_exit_seconds=600,  # 10 minutes
            urgency="MEDIUM",
            description="Medium-decaying statistical arbitrage",
        ),
        ArbitrageType.CORRELATION: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.CORRELATION,
            half_life_seconds=28800,  # 8 hours
            stop_loss_pct=Decimal("0.60"),  # 60% of edge
            take_profit_multiplier=Decimal("1.5"),  # 150% of edge
            time_exit_seconds=172800,  # 48 hours
            urgency="LOW",
            description="Slow-decaying correlation arbitrage",
        ),
        ArbitrageType.CROSS_PLATFORM: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.CROSS_PLATFORM,
            half_life_seconds=300,  # 5 minutes
            stop_loss_pct=Decimal("0.35"),  # 35% of edge
            take_profit_multiplier=Decimal("1.0"),  # 100% of edge
            time_exit_seconds=900,  # 15 minutes
            urgency="MEDIUM",
            description="Medium-fast cross-platform arbitrage",
        ),
        ArbitrageType.TRIANGULAR: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.TRIANGULAR,
            half_life_seconds=7200,  # 2 hours
            stop_loss_pct=Decimal("0.55"),  # 55% of edge
            take_profit_multiplier=Decimal("1.4"),  # 140% of edge
            time_exit_seconds=86400,  # 24 hours
            urgency="LOW",
            description="Slow-decaying triangular arbitrage",
        ),
        ArbitrageType.TEMPORAL: EdgeDecayProfile(
            arbitrage_type=ArbitrageType.TEMPORAL,
            half_life_seconds=1800,  # 30 minutes
            stop_loss_pct=Decimal("0.45"),  # 45% of edge
            take_profit_multiplier=Decimal("1.3"),  # 130% of edge
            time_exit_seconds=3600,  # 1 hour
            urgency="MEDIUM",
            description="Medium-decaying temporal arbitrage",
        ),
    }
    
    def __init__(
        self,
        min_stop_loss: Decimal = Decimal("0.003"),  # 0.3% minimum
        max_stop_loss: Decimal = Decimal("0.05"),  # 5% maximum
        min_time_exit_seconds: int = 60,  # 1 minute minimum
        max_time_exit_seconds: int = 259200,  # 72 hours maximum
    ):
        """
        Initialize edge decay model.
        
        Args:
            min_stop_loss: Minimum stop loss percentage.
            max_stop_loss: Maximum stop loss percentage.
            min_time_exit_seconds: Minimum time exit in seconds.
            max_time_exit_seconds: Maximum time exit in seconds.
        """
        self.min_stop_loss = min_stop_loss
        self.max_stop_loss = max_stop_loss
        self.min_time_exit_seconds = min_time_exit_seconds
        self.max_time_exit_seconds = max_time_exit_seconds
    
    def calculate_optimal_risk_controls(
        self,
        arbitrage_type: str,
        entry_edge: Decimal,
        market_volatility: Optional[Decimal] = None,
        signal_metadata: Optional[dict] = None,
    ) -> RiskControls:
        """
        Calculate optimal risk controls based on edge decay.
        
        Args:
            arbitrage_type: Type of arbitrage ("statistical", "correlation", etc.).
            entry_edge: Entry edge (e.g., 0.025 for 2.5%).
            market_volatility: Market volatility (optional).
            signal_metadata: Additional signal metadata (optional).
        
        Returns:
            RiskControls with optimal stops and exits.
        """
        # Map string to enum
        try:
            arb_type_enum = ArbitrageType(arbitrage_type)
        except ValueError:
            # Default to statistical if unknown
            logger.warning(
                "unknown_arbitrage_type",
                arbitrage_type=arbitrage_type,
                defaulting_to="statistical",
            )
            arb_type_enum = ArbitrageType.STATISTICAL
        
        # Get decay profile
        profile = self.DECAY_PROFILES.get(arb_type_enum, self.DECAY_PROFILES[ArbitrageType.STATISTICAL])
        
        # Calculate stop loss
        # Base: percentage of edge
        stop_loss_base = entry_edge * profile.stop_loss_pct
        
        # Adjust for volatility (wider stops in higher volatility)
        if market_volatility:
            volatility_adjustment = market_volatility * Decimal("1.5")
            stop_loss_volatility_adjusted = max(stop_loss_base, volatility_adjustment)
        else:
            stop_loss_volatility_adjusted = stop_loss_base
        
        # Apply minimum stop based on arbitrage type
        type_specific_minimums = {
            ArbitrageType.MICROSTRUCTURE: Decimal("0.003"),  # 0.3%
            ArbitrageType.STATISTICAL: Decimal("0.010"),  # 1.0%
            ArbitrageType.CORRELATION: Decimal("0.025"),  # 2.5%
            ArbitrageType.CROSS_PLATFORM: Decimal("0.008"),  # 0.8%
            ArbitrageType.TRIANGULAR: Decimal("0.020"),  # 2.0%
            ArbitrageType.TEMPORAL: Decimal("0.015"),  # 1.5%
        }
        
        type_min = type_specific_minimums.get(arb_type_enum, Decimal("0.010"))
        
        # Final stop loss
        stop_loss = max(
            stop_loss_volatility_adjusted,
            type_min,
            self.min_stop_loss,
        )
        stop_loss = min(stop_loss, self.max_stop_loss)
        
        # Calculate take profit
        take_profit = entry_edge * profile.take_profit_multiplier
        take_profit = max(take_profit, stop_loss * Decimal("1.5"))  # At least 1.5x stop
        
        # Calculate time exit
        time_exit_seconds = profile.time_exit_seconds
        time_exit_seconds = max(self.min_time_exit_seconds, min(time_exit_seconds, self.max_time_exit_seconds))
        time_exit_at = datetime.now(timezone.utc) + timedelta(seconds=time_exit_seconds)
        
        # Trailing stop for high-edge opportunities
        trailing_stop = None
        if entry_edge > Decimal("0.05"):  # 5%+ edge
            trailing_stop = stop_loss * Decimal("1.2")  # 20% wider trailing stop
        
        controls = RiskControls(
            stop_loss_pct=stop_loss,
            take_profit_pct=take_profit,
            time_exit_at=time_exit_at,
            trailing_stop_pct=trailing_stop,
            urgency=profile.urgency,
        )
        
        logger.debug(
            "optimal_risk_controls_calculated",
            arbitrage_type=arbitrage_type,
            entry_edge=str(entry_edge),
            stop_loss_pct=str(stop_loss),
            take_profit_pct=str(take_profit),
            time_exit_seconds=time_exit_seconds,
            urgency=profile.urgency,
            half_life_seconds=profile.half_life_seconds,
        )
        
        return controls
    
    def get_edge_decay_rate(self, arbitrage_type: str) -> float:
        """
        Get edge decay rate (lambda) for exponential decay model.
        
        Edge decays exponentially: E(t) = E(0) * exp(-λt)
        Half-life: t_half = ln(2) / λ
        
        Args:
            arbitrage_type: Type of arbitrage.
        
        Returns:
            Decay rate lambda (per second).
        """
        try:
            arb_type_enum = ArbitrageType(arbitrage_type)
        except ValueError:
            arb_type_enum = ArbitrageType.STATISTICAL
        
        profile = self.DECAY_PROFILES.get(arb_type_enum, self.DECAY_PROFILES[ArbitrageType.STATISTICAL])
        
        # λ = ln(2) / t_half
        decay_rate = 0.693147 / profile.half_life_seconds
        
        return decay_rate
    
    def estimate_remaining_edge(
        self,
        arbitrage_type: str,
        entry_edge: Decimal,
        elapsed_seconds: float,
    ) -> Decimal:
        """
        Estimate remaining edge after elapsed time.
        
        Uses exponential decay model: E(t) = E(0) * exp(-λt)
        
        Args:
            arbitrage_type: Type of arbitrage.
            entry_edge: Initial edge at entry.
            elapsed_seconds: Time elapsed since entry.
        
        Returns:
            Estimated remaining edge.
        """
        import math
        
        decay_rate = self.get_edge_decay_rate(arbitrage_type)
        
        # E(t) = E(0) * exp(-λt)
        remaining_edge_float = float(entry_edge) * math.exp(-decay_rate * elapsed_seconds)
        remaining_edge = Decimal(str(remaining_edge_float))
        
        return max(Decimal("0"), remaining_edge)
