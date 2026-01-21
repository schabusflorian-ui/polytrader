"""
Adaptive Kelly Bet Sizing Engine with Regime Awareness.

Professional enhancements over base Kelly engine:
- Adjusts Kelly fraction based on recent performance (hot/cold streaks)
- Volatility regime awareness (reduce size in high vol)
- Drawdown-based position sizing (scale down in drawdowns)
- Signal confidence scaling
- Correlation-aware sizing
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, Dict, List
import statistics

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class PerformanceMetrics:
    """Recent performance metrics for adaptive sizing."""
    
    recent_win_rate: float  # Last 20 trades
    recent_sharpe: float  # Recent risk-adjusted returns
    current_drawdown: float  # Current drawdown from peak
    consecutive_wins: int
    consecutive_losses: int
    avg_win_pct: float
    avg_loss_pct: float


@dataclass
class VolatilityMetrics:
    """Market volatility metrics."""
    
    current_volatility: float
    historical_percentile: float  # 0 to 1, where current vol ranks
    regime: str  # 'low', 'normal', 'high', 'extreme'


class AdaptiveKellyEngine(KellyBetSizingEngine):
    """
    Adaptive Kelly engine that adjusts sizing to market conditions.
    
    Professional Features:
    1. Performance-based scaling
       - Scale up during win streaks (with limits)
       - Scale down during loss streaks
       - Momentum detection
    
    2. Volatility adaptation
       - Reduce sizing in high volatility
       - Increase sizing in stable conditions
    
    3. Drawdown protection
       - Quadratic reduction in drawdowns
       - Full stop at 20% drawdown
    
    4. Signal confidence integration
       - High confidence signals = larger positions
       - Low confidence signals = smaller positions
    
    5. Correlation awareness
       - Reduce sizing when portfolio correlation high
       - Independent signals = normal sizing
    """
    
    def __init__(
        self,
        config: KellyConfig,
        risk_manager,
        performance_tracker=None,
        database=None,
        enable_performance_scaling: bool = True,
        enable_volatility_scaling: bool = True,
        enable_drawdown_protection: bool = True,
        enable_confidence_scaling: bool = True,
    ):
        """Initialize adaptive Kelly engine.
        
        Args:
            config: Kelly configuration
            risk_manager: Risk manager instance
            performance_tracker: Performance tracker for historical data
            database: Database for historical analysis
            enable_performance_scaling: Enable performance-based adjustments
            enable_volatility_scaling: Enable volatility-based adjustments
            enable_drawdown_protection: Enable drawdown-based reductions
            enable_confidence_scaling: Enable signal confidence scaling
        """
        super().__init__(config, risk_manager, performance_tracker, database)
        
        self.enable_performance_scaling = enable_performance_scaling
        self.enable_volatility_scaling = enable_volatility_scaling
        self.enable_drawdown_protection = enable_drawdown_protection
        self.enable_confidence_scaling = enable_confidence_scaling
        
        # Track recent trades for performance metrics
        self._recent_trades: List[tuple[datetime, float]] = []
        self._equity_history: List[tuple[datetime, Decimal]] = []
        self._peak_equity: Optional[Decimal] = None
    
    def calculate_position_size(self, request) -> object:
        """
        Calculate adaptive position size.
        
        Overrides base Kelly engine with adaptive adjustments.
        """
        # Get base Kelly sizing
        base_result = super().calculate_position_size(request)
        
        # Calculate adaptive adjustments
        performance_scalar = 1.0
        volatility_scalar = 1.0
        drawdown_scalar = 1.0
        confidence_scalar = 1.0
        
        if self.enable_performance_scaling:
            performance_scalar = self._calculate_performance_scalar()
        
        if self.enable_volatility_scaling:
            volatility_scalar = self._calculate_volatility_scalar()
        
        if self.enable_drawdown_protection:
            drawdown_scalar = self._calculate_drawdown_scalar(
                request.account_equity
            )
        
        if self.enable_confidence_scaling:
            confidence_scalar = self._calculate_confidence_scalar(
                request.strategy_confidence
            )
        
        # Apply all scalars
        combined_scalar = (
            performance_scalar *
            volatility_scalar *
            drawdown_scalar *
            confidence_scalar
        )
        
        # Adjust recommended size
        adjusted_size = base_result.recommended_size * Decimal(str(combined_scalar))
        
        # Update result
        base_result.recommended_size = adjusted_size
        
        # Add adaptive metadata
        if not hasattr(base_result, 'metadata'):
            base_result.metadata = {}
        
        base_result.metadata.update({
            'performance_scalar': performance_scalar,
            'volatility_scalar': volatility_scalar,
            'drawdown_scalar': drawdown_scalar,
            'confidence_scalar': confidence_scalar,
            'combined_scalar': combined_scalar,
            'base_size': float(base_result.recommended_size / Decimal(str(combined_scalar))),
        })
        
        logger.debug(
            "adaptive_kelly_sizing",
            base_size=float(base_result.recommended_size / Decimal(str(combined_scalar))),
            adjusted_size=float(adjusted_size),
            performance_scalar=performance_scalar,
            volatility_scalar=volatility_scalar,
            drawdown_scalar=drawdown_scalar,
            confidence_scalar=confidence_scalar,
            combined_scalar=combined_scalar
        )
        
        return base_result
    
    def _calculate_performance_scalar(self) -> float:
        """
        Calculate performance-based scaling factor.
        
        Logic:
        - Recent win rate > 65% = scale up 1.2x
        - Recent win rate < 45% = scale down 0.6x
        - Consecutive wins (3+) = slight boost 1.1x
        - Consecutive losses (3+) = slight reduction 0.9x
        
        Returns: 0.5 to 1.3
        """
        metrics = self._get_performance_metrics()
        
        scalar = 1.0
        
        # Win rate adjustment
        if metrics.recent_win_rate > 0.65:
            scalar *= 1.2
        elif metrics.recent_win_rate < 0.45:
            scalar *= 0.6
        elif metrics.recent_win_rate > 0.55:
            scalar *= 1.1
        elif metrics.recent_win_rate < 0.50:
            scalar *= 0.85
        
        # Streak adjustment
        if metrics.consecutive_wins >= 3:
            scalar *= 1.05
        elif metrics.consecutive_losses >= 3:
            scalar *= 0.90
        
        # Sharpe ratio adjustment
        if metrics.recent_sharpe > 2.0:
            scalar *= 1.1
        elif metrics.recent_sharpe < 0.5:
            scalar *= 0.8
        
        # Cap at reasonable range
        return max(0.5, min(1.3, scalar))
    
    def _calculate_volatility_scalar(self) -> float:
        """
        Calculate volatility-based scaling factor.
        
        Logic:
        - Low volatility (< 25th percentile) = slight increase 1.1x
        - Normal volatility = no adjustment 1.0x
        - High volatility (> 75th percentile) = reduce 0.7x
        - Extreme volatility (> 90th percentile) = reduce 0.5x
        
        Returns: 0.5 to 1.1
        """
        vol_metrics = self._get_volatility_metrics()
        
        if vol_metrics.historical_percentile > 0.90:
            # Extreme volatility
            return 0.5
        elif vol_metrics.historical_percentile > 0.75:
            # High volatility
            return 0.7
        elif vol_metrics.historical_percentile < 0.25:
            # Low volatility (stable)
            return 1.1
        else:
            # Normal volatility
            return 1.0
    
    def _calculate_drawdown_scalar(self, current_equity: Decimal) -> float:
        """
        Calculate drawdown-based scaling factor.
        
        Logic:
        - No drawdown = normal sizing 1.0x
        - 5% drawdown = slight reduction 0.9x
        - 10% drawdown = moderate reduction 0.75x
        - 15% drawdown = strong reduction 0.5x
        - 20% drawdown = stop trading 0.2x
        
        Returns: 0.2 to 1.0
        """
        # Update peak equity
        if self._peak_equity is None or current_equity > self._peak_equity:
            self._peak_equity = current_equity
            return 1.0
        
        # Calculate current drawdown
        if self._peak_equity == 0:
            return 1.0
        
        drawdown = float((self._peak_equity - current_equity) / self._peak_equity)
        
        if drawdown < 0.05:
            # No significant drawdown
            return 1.0
        elif drawdown < 0.10:
            # Minor drawdown - slight reduction
            return 0.90
        elif drawdown < 0.15:
            # Moderate drawdown - reduce sizing
            return 0.75
        elif drawdown < 0.20:
            # Significant drawdown - strong reduction
            return 0.50
        else:
            # Severe drawdown - minimal sizing
            return 0.20
    
    def _calculate_confidence_scalar(self, signal_confidence: float) -> float:
        """
        Calculate signal confidence-based scaling factor.
        
        Logic:
        - High confidence (0.8+) = increase 1.2x
        - Medium confidence (0.6-0.8) = normal 1.0x
        - Low confidence (<0.6) = reduce 0.7x
        
        Returns: 0.5 to 1.3
        """
        if signal_confidence >= 0.85:
            return 1.3
        elif signal_confidence >= 0.75:
            return 1.15
        elif signal_confidence >= 0.65:
            return 1.0
        elif signal_confidence >= 0.55:
            return 0.85
        else:
            return 0.7
    
    def _get_performance_metrics(self) -> PerformanceMetrics:
        """Calculate recent performance metrics."""
        
        if len(self._recent_trades) < 5:
            # Insufficient data - return neutral metrics
            return PerformanceMetrics(
                recent_win_rate=0.5,
                recent_sharpe=1.0,
                current_drawdown=0.0,
                consecutive_wins=0,
                consecutive_losses=0,
                avg_win_pct=0.0,
                avg_loss_pct=0.0,
            )
        
        # Get last 20 trades
        recent = self._recent_trades[-20:]
        
        # Calculate win rate
        wins = [pnl for _, pnl in recent if pnl > 0]
        losses = [pnl for _, pnl in recent if pnl < 0]
        win_rate = len(wins) / len(recent) if recent else 0.5
        
        # Calculate Sharpe ratio approximation
        returns = [pnl for _, pnl in recent]
        avg_return = statistics.mean(returns) if returns else 0.0
        std_return = statistics.stdev(returns) if len(returns) > 1 else 0.01
        sharpe = avg_return / std_return if std_return > 0 else 0.0
        
        # Calculate consecutive wins/losses
        consecutive_wins = 0
        consecutive_losses = 0
        for _, pnl in reversed(recent):
            if pnl > 0:
                consecutive_wins += 1
                break
            else:
                consecutive_losses += 1
        
        # Average win/loss
        avg_win = statistics.mean(wins) if wins else 0.0
        avg_loss = statistics.mean(losses) if losses else 0.0
        
        return PerformanceMetrics(
            recent_win_rate=win_rate,
            recent_sharpe=sharpe,
            current_drawdown=0.0,  # Calculated separately
            consecutive_wins=consecutive_wins,
            consecutive_losses=consecutive_losses,
            avg_win_pct=avg_win,
            avg_loss_pct=avg_loss,
        )
    
    def _get_volatility_metrics(self) -> VolatilityMetrics:
        """Calculate market volatility metrics."""
        
        if len(self._equity_history) < 20:
            # Insufficient data - return neutral
            return VolatilityMetrics(
                current_volatility=0.02,
                historical_percentile=0.5,
                regime='normal',
            )
        
        # Calculate recent equity changes
        recent = self._equity_history[-20:]
        changes = []
        for i in range(1, len(recent)):
            prev_equity = float(recent[i-1][1])
            curr_equity = float(recent[i][1])
            if prev_equity > 0:
                change = abs(curr_equity - prev_equity) / prev_equity
                changes.append(change)
        
        if not changes:
            return VolatilityMetrics(
                current_volatility=0.02,
                historical_percentile=0.5,
                regime='normal',
            )
        
        current_vol = statistics.mean(changes)
        
        # Calculate historical percentile
        all_changes = []
        for i in range(1, len(self._equity_history)):
            prev_equity = float(self._equity_history[i-1][1])
            curr_equity = float(self._equity_history[i][1])
            if prev_equity > 0:
                change = abs(curr_equity - prev_equity) / prev_equity
                all_changes.append(change)
        
        if not all_changes:
            percentile = 0.5
        else:
            sorted_changes = sorted(all_changes)
            rank = sum(1 for c in sorted_changes if c <= current_vol)
            percentile = rank / len(sorted_changes)
        
        # Determine regime
        if percentile > 0.90:
            regime = 'extreme'
        elif percentile > 0.75:
            regime = 'high'
        elif percentile < 0.25:
            regime = 'low'
        else:
            regime = 'normal'
        
        return VolatilityMetrics(
            current_volatility=current_vol,
            historical_percentile=percentile,
            regime=regime,
        )
    
    def record_trade_result(
        self,
        timestamp: datetime,
        pnl_pct: float,
        equity: Decimal
    ):
        """
        Record trade result for adaptive learning.
        
        Args:
            timestamp: Trade close timestamp
            pnl_pct: P&L as percentage
            equity: Current equity after trade
        """
        self._recent_trades.append((timestamp, pnl_pct))
        self._equity_history.append((timestamp, equity))
        
        # Keep last 100 trades
        if len(self._recent_trades) > 100:
            self._recent_trades = self._recent_trades[-100:]
        
        # Keep last 100 equity snapshots
        if len(self._equity_history) > 100:
            self._equity_history = self._equity_history[-100:]
        
        logger.debug(
            "trade_recorded",
            timestamp=timestamp.isoformat(),
            pnl_pct=pnl_pct,
            equity=float(equity),
            total_trades=len(self._recent_trades)
        )
