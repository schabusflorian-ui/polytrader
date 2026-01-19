"""
Market regime detector.

Detects market regimes (calm, volatile, crisis) and adjusts
Kelly sizing accordingly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


@dataclass
class RegimeMetrics:
    """Market regime metrics."""
    
    regime: str
    """Current regime: 'calm', 'volatile', or 'crisis'."""
    
    volatility: float
    """Current volatility measure."""
    
    correlation_spike: bool
    """Whether correlations have spiked (crisis indicator)."""
    
    price_movement: float
    """Recent price movement magnitude."""
    
    confidence: float
    """Confidence in regime classification [0.0, 1.0]."""


class RegimeDetector:
    """Detect market regimes and adjust Kelly sizing.
    
    Regimes:
    - calm: Normal market conditions, standard Kelly
    - volatile: Increased volatility, reduce Kelly
    - crisis: Extreme conditions, very conservative Kelly
    """
    
    def __init__(self, config: KellyConfig):
        """Initialize regime detector.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config
        self._price_history: dict[str, list[float]] = {}
        self._return_history: dict[str, list[float]] = {}
        self._current_regime: str = "calm"
        self._regime_history: list[tuple[datetime, str]] = []
        self.window_size = 100  # Lookback window for regime detection
    
    def detect_regime(
        self,
        market_returns: dict[str, list[float]],
        current_volatility: Optional[float] = None,
    ) -> RegimeMetrics:
        """Detect current market regime.
        
        Args:
            market_returns: Dictionary of market_id -> returns.
            current_volatility: Optional current volatility measure.
        
        Returns:
            Regime metrics.
        """
        if not market_returns:
            return RegimeMetrics(
                regime="calm",
                volatility=0.0,
                correlation_spike=False,
                price_movement=0.0,
                confidence=0.5,
            )
        
        # Calculate aggregate volatility
        all_returns = []
        for returns in market_returns.values():
            all_returns.extend(returns[-self.window_size:])  # Recent returns
        
        if len(all_returns) < 10:
            return RegimeMetrics(
                regime="calm",
                volatility=0.0,
                correlation_spike=False,
                price_movement=0.0,
                confidence=0.3,
            )
        
        returns_array = np.array(all_returns)
        volatility = float(np.std(returns_array))
        
        # Calculate price movement magnitude
        price_movement = float(np.mean(np.abs(returns_array)))
        
        # Detect correlation spike (crisis indicator)
        # If many markets moving together, likely crisis
        if len(market_returns) >= 3:
            # Calculate average pairwise correlation
            correlations = []
            market_ids = list(market_returns.keys())
            for i, m1 in enumerate(market_ids):
                for m2 in market_ids[i+1:]:
                    r1 = np.array(market_returns[m1][-self.window_size:])
                    r2 = np.array(market_returns[m2][-self.window_size:])
                    min_len = min(len(r1), len(r2))
                    if min_len >= 10:
                        r1_aligned = r1[-min_len:]
                        r2_aligned = r2[-min_len:]
                        if np.std(r1_aligned) > 0 and np.std(r2_aligned) > 0:
                            corr = np.corrcoef(r1_aligned, r2_aligned)[0, 1]
                            if not np.isnan(corr):
                                correlations.append(corr)
            
            avg_correlation = float(np.mean(correlations)) if correlations else 0.0
            correlation_spike = avg_correlation > 0.7  # High correlation = crisis
        else:
            correlation_spike = False
        
        # Classify regime
        if correlation_spike and volatility > 0.3:
            regime = "crisis"
            confidence = 0.8
        elif volatility > 0.2 or price_movement > 0.15:
            regime = "volatile"
            confidence = 0.7
        else:
            regime = "calm"
            confidence = 0.6
        
        # Update current regime
        self._current_regime = regime
        self._regime_history.append((datetime.utcnow(), regime))
        # Keep only recent history
        if len(self._regime_history) > 1000:
            self._regime_history = self._regime_history[-1000:]
        
        metrics = RegimeMetrics(
            regime=regime,
            volatility=volatility,
            correlation_spike=correlation_spike,
            price_movement=price_movement,
            confidence=confidence,
        )
        
        logger.info(
            "regime_detected",
            regime=regime,
            volatility=volatility,
            correlation_spike=correlation_spike,
            price_movement=price_movement,
            confidence=confidence,
        )
        
        return metrics
    
    def get_regime_kelly_adjustment(self, regime: Optional[str] = None) -> float:
        """Get Kelly adjustment factor for current regime.
        
        Args:
            regime: Regime (uses current if None).
        
        Returns:
            Adjustment factor (multiply Kelly by this).
        """
        if regime is None:
            regime = self._current_regime
        
        adjustments = {
            "calm": 1.0,  # No adjustment
            "volatile": 0.7,  # Reduce by 30%
            "crisis": 0.4,  # Reduce by 60%
        }
        
        return adjustments.get(regime, 1.0)
    
    def get_current_regime(self) -> str:
        """Get current market regime.
        
        Returns:
            Current regime.
        """
        return self._current_regime
    
    def update_price_history(
        self, market_id: str, prices: list[float]
    ) -> None:
        """Update price history for a market.
        
        Args:
            market_id: Market identifier.
            prices: Price history.
        """
        self._price_history[market_id] = prices[-self.window_size:]
        
        # Calculate returns
        if len(prices) >= 2:
            returns = np.diff(prices) / prices[:-1]
            self._return_history[market_id] = returns.tolist()[-self.window_size:]
