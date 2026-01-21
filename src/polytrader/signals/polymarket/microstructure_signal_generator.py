"""
Microstructure Signal Generator with Risk Controls

Generates trading signals from OHLCV data with built-in risk management:
- Stop-loss and take-profit levels
- Position sizing based on confidence
- Signal filtering and quality checks
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.orderbook_proxy import OHLCVOrderbookProxy

logger = get_logger(__name__)


@dataclass
class RiskParameters:
    """Risk management parameters for a signal."""
    
    stop_loss_pct: float  # Stop loss as % of entry price
    take_profit_pct: float  # Take profit as % of entry price
    max_position_size: Decimal  # Maximum $ size
    time_horizon_hours: int  # Expected holding period


@dataclass
class MicrostructureSignal:
    """Trading signal with risk controls."""
    
    # Identity
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Signal
    direction: SignalDirection  # LONG or SHORT
    signal_type: str  # "reversion" or "momentum"
    confidence: float  # 0-1
    
    # Entry
    entry_price: float
    position_size: Decimal  # $ amount to trade
    
    # Risk controls
    stop_loss_price: float
    take_profit_price: float
    time_horizon_hours: int
    
    # Context
    reasoning: str
    metrics: dict  # Proxy metrics that generated this


class MicrostructureSignalGenerator:
    """Generates microstructure trading signals with risk controls."""
    
    def __init__(
        self,
        max_position_pct: float = 0.10,  # Max 10% of capital per trade
        min_confidence: float = 0.40,  # Minimum confidence to trade
        max_spread_pct: float = 5.0,  # Maximum spread to trade
        min_volume: float = 50.0,  # Minimum $ volume
    ):
        """Initialize signal generator.
        
        Args:
            max_position_pct: Maximum position size as % of capital.
            min_confidence: Minimum confidence threshold.
            max_spread_pct: Maximum spread to trade through.
            min_volume: Minimum volume requirement.
        """
        self.proxy = OHLCVOrderbookProxy(
            min_bars=20,
            volume_spike_threshold=2.5,
        )
        
        self.max_position_pct = max_position_pct
        self.min_confidence = min_confidence
        self.max_spread_pct = max_spread_pct
        self.min_volume = min_volume
        
        # Risk parameters by signal type
        self.risk_params = {
            "reversion": RiskParameters(
                stop_loss_pct=0.3,  # 0.3% stop loss
                take_profit_pct=1.0,  # 1% take profit (conservative)
                max_position_size=Decimal("500"),  # Max $500 per trade
                time_horizon_hours=24,  # 24 hour hold
            ),
            "momentum": RiskParameters(
                stop_loss_pct=0.5,  # 0.5% stop loss (wider)
                take_profit_pct=2.0,  # 2% take profit (more aggressive)
                max_position_size=Decimal("300"),  # Max $300 per trade
                time_horizon_hours=12,  # 12 hour hold (faster)
            ),
        }
    
    def generate_signals(
        self,
        market_id: str,
        outcome_id: str,
        ohlcv_bars: List[OHLCVBar],
        current_capital: Decimal,
    ) -> List[MicrostructureSignal]:
        """Generate trading signals with risk controls.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            ohlcv_bars: OHLCV bars.
            current_capital: Current account capital.
            
        Returns:
            List of trading signals (may be empty).
        """
        signals = []
        
        # Get proxy metrics
        metrics = self.proxy.get_metrics(market_id, outcome_id, ohlcv_bars)
        if not metrics:
            return signals
        
        # Quality filters
        if not self._passes_quality_checks(metrics):
            logger.debug(
                "signal_filtered",
                market_id=market_id[:16],
                reason="quality_checks",
                confidence=f"{metrics.confidence:.0%}",
                spread=f"{metrics.spread_percentage:.2f}%",
            )
            return signals
        
        # Get current price
        current_price = float(ohlcv_bars[-1].close)
        
        # Check for reversion signals
        reversion_signal = self._check_reversion_signal(
            market_id, outcome_id, metrics, current_price, current_capital
        )
        if reversion_signal:
            signals.append(reversion_signal)
        
        # Check for momentum signals
        momentum_signal = self._check_momentum_signal(
            market_id, outcome_id, metrics, current_price, current_capital
        )
        if momentum_signal:
            signals.append(momentum_signal)
        
        return signals
    
    def _passes_quality_checks(self, metrics) -> bool:
        """Check if metrics pass quality filters.
        
        Args:
            metrics: Proxy metrics.
            
        Returns:
            True if passes all checks.
        """
        # Confidence check
        if metrics.confidence < self.min_confidence:
            return False
        
        # Spread check
        if metrics.spread_percentage > self.max_spread_pct:
            return False
        
        # Volume check
        if float(metrics.volume_ma) < self.min_volume:
            return False
        
        return True
    
    def _check_reversion_signal(
        self,
        market_id: str,
        outcome_id: str,
        metrics,
        current_price: float,
        current_capital: Decimal,
    ) -> Optional[MicrostructureSignal]:
        """Check for mean reversion signal.
        
        Logic: Extreme one-sided pressure → fade it
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            metrics: Proxy metrics.
            current_price: Current price.
            current_capital: Current capital.
            
        Returns:
            Signal if conditions met, None otherwise.
        """
        # Calculate imbalance ratio
        buy_pressure = metrics.estimated_buy_pressure
        imbalance = buy_pressure / (1 - buy_pressure) if buy_pressure < 0.999 else 999.0
        
        # Thresholds
        EXTREME_BUY = 3.0  # 3:1 buy/sell ratio
        EXTREME_SELL = 0.33  # 1:3 buy/sell ratio
        
        direction = None
        reasoning = ""
        
        if imbalance > EXTREME_BUY:
            direction = SignalDirection.SHORT
            reasoning = f"Extreme buy imbalance ({imbalance:.1f}:1) - expect reversion"
        elif imbalance < EXTREME_SELL:
            direction = SignalDirection.LONG
            reasoning = f"Extreme sell imbalance (1:{1/imbalance:.1f}) - expect reversion"
        
        if not direction:
            return None
        
        # Calculate position size and risk levels
        return self._create_signal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            signal_type="reversion",
            confidence=metrics.confidence,
            entry_price=current_price,
            current_capital=current_capital,
            reasoning=reasoning,
            metrics=metrics,
        )
    
    def _check_momentum_signal(
        self,
        market_id: str,
        outcome_id: str,
        metrics,
        current_price: float,
        current_capital: Decimal,
    ) -> Optional[MicrostructureSignal]:
        """Check for momentum signal.
        
        Logic: Large volume + strong direction → follow it
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            metrics: Proxy metrics.
            current_price: Current price.
            current_capital: Current capital.
            
        Returns:
            Signal if conditions met, None otherwise.
        """
        # Require liquidity event (volume spike)
        if not metrics.liquidity_event:
            return None
        
        # Require strong directional move
        buy_pressure = metrics.estimated_buy_pressure
        
        direction = None
        reasoning = ""
        
        if buy_pressure > 0.70 and metrics.volume_ratio > 3.0:
            direction = SignalDirection.LONG
            reasoning = f"Strong buying ({buy_pressure:.0%}) + {metrics.volume_ratio:.1f}x volume spike"
        elif buy_pressure < 0.30 and metrics.volume_ratio > 3.0:
            direction = SignalDirection.SHORT
            reasoning = f"Strong selling ({1-buy_pressure:.0%}) + {metrics.volume_ratio:.1f}x volume spike"
        
        if not direction:
            return None
        
        # Calculate position size and risk levels
        return self._create_signal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            signal_type="momentum",
            confidence=metrics.confidence,
            entry_price=current_price,
            current_capital=current_capital,
            reasoning=reasoning,
            metrics=metrics,
        )
    
    def _create_signal(
        self,
        market_id: str,
        outcome_id: str,
        direction: SignalDirection,
        signal_type: str,
        confidence: float,
        entry_price: float,
        current_capital: Decimal,
        reasoning: str,
        metrics,
    ) -> MicrostructureSignal:
        """Create a trading signal with risk controls.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            direction: Signal direction.
            signal_type: "reversion" or "momentum".
            confidence: Signal confidence.
            entry_price: Entry price.
            current_capital: Current capital.
            reasoning: Signal reasoning.
            metrics: Proxy metrics.
            
        Returns:
            Complete trading signal.
        """
        # Get risk parameters for this signal type
        risk_params = self.risk_params[signal_type]
        
        # Calculate position size
        # Base size = % of capital * confidence
        base_size = current_capital * Decimal(str(self.max_position_pct * confidence))
        position_size = min(base_size, risk_params.max_position_size)
        
        # Calculate stop loss and take profit
        if direction == SignalDirection.LONG:
            stop_loss_price = entry_price * (1 - risk_params.stop_loss_pct / 100)
            take_profit_price = entry_price * (1 + risk_params.take_profit_pct / 100)
        else:  # SHORT
            stop_loss_price = entry_price * (1 + risk_params.stop_loss_pct / 100)
            take_profit_price = entry_price * (1 - risk_params.take_profit_pct / 100)
        
        return MicrostructureSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=metrics.timestamp,
            direction=direction,
            signal_type=signal_type,
            confidence=confidence,
            entry_price=entry_price,
            position_size=position_size,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            time_horizon_hours=risk_params.time_horizon_hours,
            reasoning=reasoning,
            metrics={
                'spread_pct': metrics.spread_percentage,
                'buy_pressure': metrics.estimated_buy_pressure,
                'volume_ratio': metrics.volume_ratio,
                'liquidity_event': metrics.liquidity_event,
                'confidence': metrics.confidence,
            },
        )
    
    def update_risk_parameters(
        self,
        signal_type: str,
        stop_loss_pct: Optional[float] = None,
        take_profit_pct: Optional[float] = None,
        max_position_size: Optional[Decimal] = None,
        time_horizon_hours: Optional[int] = None,
    ):
        """Update risk parameters for a signal type.
        
        Args:
            signal_type: "reversion" or "momentum".
            stop_loss_pct: New stop loss %.
            take_profit_pct: New take profit %.
            max_position_size: New max position size.
            time_horizon_hours: New time horizon.
        """
        if signal_type not in self.risk_params:
            raise ValueError(f"Unknown signal type: {signal_type}")
        
        params = self.risk_params[signal_type]
        
        if stop_loss_pct is not None:
            params.stop_loss_pct = stop_loss_pct
        if take_profit_pct is not None:
            params.take_profit_pct = take_profit_pct
        if max_position_size is not None:
            params.max_position_size = max_position_size
        if time_horizon_hours is not None:
            params.time_horizon_hours = time_horizon_hours
        
        logger.info(
            "risk_parameters_updated",
            signal_type=signal_type,
            stop_loss=f"{params.stop_loss_pct}%",
            take_profit=f"{params.take_profit_pct}%",
            max_size=f"${params.max_position_size}",
        )
