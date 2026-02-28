"""
Arbitrage Signal Generation.

Generate trading signals by comparing Kalshi and Polymarket prices.
Execute only on Polymarket (one-sided arbitrage).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, List
from enum import Enum

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SignalType(Enum):
    """Type of trading signal."""
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"


class SignalStrength(Enum):
    """Confidence level of signal."""
    STRONG = "strong"      # >10% edge
    MEDIUM = "medium"      # 5-10% edge
    WEAK = "weak"          # 2-5% edge
    NONE = "none"          # <2% edge


@dataclass
class ArbitrageSignal:
    """Trading signal for one-sided arbitrage."""
    
    # Identification
    market_match_id: str
    polymarket_market_id: str
    kalshi_ticker: str
    
    # Signal details
    signal_type: SignalType
    signal_strength: SignalStrength
    
    # Prices
    kalshi_price: Decimal
    polymarket_price: Decimal
    spread: Decimal  # Kalshi - Polymarket
    spread_pct: Decimal  # As percentage
    
    # Metadata
    timestamp: datetime
    reason: str
    confidence_score: float  # 0.0 to 1.0
    
    # Market info
    polymarket_liquidity: Optional[Decimal] = None
    time_to_close: Optional[int] = None  # seconds
    
    # Risk metrics
    estimated_edge: Decimal = Decimal('0')
    max_position_size: Optional[Decimal] = None


class ArbitrageSignalGenerator:
    """
    Generate trading signals from cross-platform price discrepancies.
    
    Strategy:
    - Compare Kalshi and Polymarket prices
    - When significant spread exists, generate signal
    - Trade on Polymarket only (can't access Kalshi)
    - Use Kalshi as "fair value" reference
    """
    
    def __init__(
        self,
        min_spread_pct: float = 5.0,          # Minimum 5% spread
        min_edge_after_fees: float = 2.0,     # Minimum 2% after fees
        polymarket_fee_pct: float = 2.0,      # Polymarket fees
        min_confidence: float = 0.6,          # Minimum confidence
        min_liquidity: float = 1000.0,        # Minimum $1000 liquidity
    ):
        """
        Initialize signal generator.
        
        Args:
            min_spread_pct: Minimum spread percentage to consider
            min_edge_after_fees: Minimum edge after fees
            polymarket_fee_pct: Polymarket trading fees
            min_confidence: Minimum confidence score
            min_liquidity: Minimum market liquidity
        """
        self.min_spread_pct = Decimal(str(min_spread_pct))
        self.min_edge_after_fees = Decimal(str(min_edge_after_fees))
        self.polymarket_fee_pct = Decimal(str(polymarket_fee_pct))
        self.min_confidence = min_confidence
        self.min_liquidity = Decimal(str(min_liquidity))
        
        logger.info(
            "signal_generator_initialized",
            min_spread_pct=min_spread_pct,
            min_edge=min_edge_after_fees,
        )
    
    def generate_signal(
        self,
        market_match_id: str,
        polymarket_market_id: str,
        kalshi_ticker: str,
        kalshi_price: Decimal,
        polymarket_bid: Decimal,
        polymarket_ask: Decimal,
        polymarket_liquidity: Optional[Decimal] = None,
        time_to_close: Optional[int] = None,
    ) -> Optional[ArbitrageSignal]:
        """
        Generate trading signal from price comparison.
        
        Args:
            market_match_id: ID of market match
            polymarket_market_id: Polymarket market ID
            kalshi_ticker: Kalshi ticker
            kalshi_price: Last Kalshi price (from DeltaBase)
            polymarket_bid: Polymarket best bid
            polymarket_ask: Polymarket best ask
            polymarket_liquidity: Available liquidity
            time_to_close: Seconds until market closes
        
        Returns:
            ArbitrageSignal if opportunity exists, None otherwise
        """
        
        # Use mid price for Polymarket
        polymarket_mid = (polymarket_bid + polymarket_ask) / Decimal('2')
        
        # Calculate spread
        spread = kalshi_price - polymarket_mid
        spread_pct = (spread / polymarket_mid) * Decimal('100')
        
        # Determine signal type
        if spread > self.min_spread_pct / 100:
            # Kalshi higher → Polymarket underpriced → BUY Polymarket
            signal_type = SignalType.BUY
            execution_price = polymarket_ask  # We pay the ask
        elif spread < -self.min_spread_pct / 100:
            # Polymarket higher → Polymarket overpriced → SELL Polymarket
            signal_type = SignalType.SELL
            execution_price = polymarket_bid  # We hit the bid
        else:
            # No signal
            return None
        
        # Calculate edge after fees
        edge_before_fees = abs(spread_pct)
        edge_after_fees = edge_before_fees - self.polymarket_fee_pct
        
        if edge_after_fees < self.min_edge_after_fees:
            logger.debug(
                "insufficient_edge",
                ticker=kalshi_ticker,
                edge=float(edge_after_fees),
                min_edge=float(self.min_edge_after_fees),
            )
            return None
        
        # Check liquidity
        if polymarket_liquidity and polymarket_liquidity < self.min_liquidity:
            logger.debug(
                "insufficient_liquidity",
                ticker=kalshi_ticker,
                liquidity=float(polymarket_liquidity),
            )
            return None
        
        # Calculate confidence score
        confidence = self._calculate_confidence(
            spread_pct=abs(spread_pct),
            liquidity=polymarket_liquidity,
            time_to_close=time_to_close,
        )
        
        if confidence < self.min_confidence:
            logger.debug(
                "low_confidence",
                ticker=kalshi_ticker,
                confidence=confidence,
            )
            return None
        
        # Determine signal strength
        if edge_after_fees >= Decimal('10'):
            strength = SignalStrength.STRONG
        elif edge_after_fees >= Decimal('5'):
            strength = SignalStrength.MEDIUM
        else:
            strength = SignalStrength.WEAK
        
        # Generate reason
        if signal_type == SignalType.BUY:
            reason = f"Polymarket {float(spread_pct):.1f}% below Kalshi - undervalued"
        else:
            reason = f"Polymarket {float(abs(spread_pct)):.1f}% above Kalshi - overvalued"
        
        # Calculate position size
        max_position = self._calculate_max_position(
            edge_after_fees=edge_after_fees,
            liquidity=polymarket_liquidity,
            confidence=confidence,
        )
        
        signal = ArbitrageSignal(
            market_match_id=market_match_id,
            polymarket_market_id=polymarket_market_id,
            kalshi_ticker=kalshi_ticker,
            signal_type=signal_type,
            signal_strength=strength,
            kalshi_price=kalshi_price,
            polymarket_price=polymarket_mid,
            spread=spread,
            spread_pct=spread_pct,
            timestamp=datetime.now(timezone.utc),
            reason=reason,
            confidence_score=confidence,
            polymarket_liquidity=polymarket_liquidity,
            time_to_close=time_to_close,
            estimated_edge=edge_after_fees,
            max_position_size=max_position,
        )
        
        logger.info(
            "signal_generated",
            ticker=kalshi_ticker,
            signal_type=signal_type.value,
            strength=strength.value,
            edge=float(edge_after_fees),
            confidence=confidence,
        )
        
        return signal
    
    def _calculate_confidence(
        self,
        spread_pct: Decimal,
        liquidity: Optional[Decimal],
        time_to_close: Optional[int],
    ) -> float:
        """
        Calculate confidence score for signal.
        
        Factors:
        - Larger spread → higher confidence
        - More liquidity → higher confidence
        - More time to close → lower confidence (more can change)
        
        Returns:
            Confidence score 0.0 to 1.0
        """
        confidence = 0.5  # Base confidence
        
        # Spread factor (larger spread = more confidence)
        if spread_pct >= Decimal('15'):
            confidence += 0.3
        elif spread_pct >= Decimal('10'):
            confidence += 0.2
        elif spread_pct >= Decimal('7'):
            confidence += 0.1
        
        # Liquidity factor
        if liquidity:
            if liquidity >= Decimal('10000'):
                confidence += 0.15
            elif liquidity >= Decimal('5000'):
                confidence += 0.1
            elif liquidity >= Decimal('2000'):
                confidence += 0.05
        
        # Time factor (sooner close = more confidence)
        if time_to_close:
            days_to_close = time_to_close / (24 * 3600)
            if days_to_close <= 1:
                confidence += 0.1
            elif days_to_close <= 3:
                confidence += 0.05
            elif days_to_close > 30:
                confidence -= 0.1  # Too far out, less confident
        
        return min(1.0, max(0.0, confidence))
    
    def _calculate_max_position(
        self,
        edge_after_fees: Decimal,
        liquidity: Optional[Decimal],
        confidence: float,
    ) -> Decimal:
        """
        Calculate maximum recommended position size.
        
        Kelly Criterion with conservative scaling:
        f = (edge * confidence) / variance
        
        But we use simple heuristics for now:
        - Larger edge → larger position
        - More liquidity → larger position
        - Higher confidence → larger position
        """
        # Base position (in dollars)
        base_position = Decimal('100')
        
        # Edge multiplier (1x to 3x)
        edge_multiplier = min(
            Decimal('3'),
            Decimal('1') + (edge_after_fees / Decimal('10'))
        )
        
        # Liquidity multiplier (1x to 2x)
        if liquidity:
            liquidity_multiplier = min(
                Decimal('2'),
                Decimal('1') + (liquidity / Decimal('10000'))
            )
        else:
            liquidity_multiplier = Decimal('1')
        
        # Confidence multiplier (0.5x to 1.5x)
        confidence_multiplier = Decimal(str(0.5 + confidence))
        
        max_position = (
            base_position 
            * edge_multiplier 
            * liquidity_multiplier 
            * confidence_multiplier
        )
        
        # Cap at reasonable max
        return min(max_position, Decimal('1000'))
    
    def filter_signals(
        self,
        signals: List[ArbitrageSignal],
        min_strength: Optional[SignalStrength] = None,
        min_confidence: Optional[float] = None,
    ) -> List[ArbitrageSignal]:
        """
        Filter signals by strength and confidence.
        
        Args:
            signals: List of signals to filter
            min_strength: Minimum signal strength
            min_confidence: Minimum confidence score
        
        Returns:
            Filtered list of signals
        """
        filtered = signals
        
        if min_strength:
            strength_order = {
                SignalStrength.STRONG: 3,
                SignalStrength.MEDIUM: 2,
                SignalStrength.WEAK: 1,
                SignalStrength.NONE: 0,
            }
            min_value = strength_order[min_strength]
            filtered = [
                s for s in filtered 
                if strength_order[s.signal_strength] >= min_value
            ]
        
        if min_confidence:
            filtered = [
                s for s in filtered 
                if s.confidence_score >= min_confidence
            ]
        
        # Sort by edge (best opportunities first)
        filtered.sort(key=lambda s: s.estimated_edge, reverse=True)
        
        return filtered
