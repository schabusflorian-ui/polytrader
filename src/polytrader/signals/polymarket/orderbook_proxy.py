"""
OHLCV-based Orderbook Proxy

Provides orderbook-like metrics derived from OHLCV data when real orderbook data
is unavailable (e.g., CLOB REST API issues).

This is a pragmatic workaround that allows microstructure strategies to function
with ~70% of their intended capability using only OHLCV bars.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar

logger = get_logger(__name__)


@dataclass
class ProxiedOrderbookMetrics:
    """Orderbook-like metrics derived from OHLCV data."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Spread metrics (derived from high-low range)
    estimated_spread: Decimal
    spread_percentage: float
    spread_volatility: float  # How much spread varies
    
    # Liquidity metrics (derived from volume)
    volume_ma: Decimal  # Moving average
    volume_ratio: float  # Current vs MA
    liquidity_event: bool  # Volume spike detected
    
    # Price impact estimation
    estimated_price_impact_bps: float  # Basis points per $100 trade
    
    # Orderbook imbalance proxy (from price movement + volume)
    estimated_buy_pressure: float  # 0-1, >0.5 means more buying
    
    # Data quality
    bars_used: int
    confidence: float  # 0-1, based on data quality
    method: str = "ohlcv_proxy"


class OHLCVOrderbookProxy:
    """
    Derives orderbook-like metrics from OHLCV data.
    
    Use when real orderbook snapshots are unavailable.
    """
    
    def __init__(
        self,
        min_bars: int = 20,
        volume_spike_threshold: float = 2.5,
        spread_percentile: float = 0.5,
    ):
        """Initialize proxy.
        
        Args:
            min_bars: Minimum bars needed for reliable estimates.
            volume_spike_threshold: Volume ratio to consider a liquidity event.
            spread_percentile: Percentile of high-low to use as spread (0.5 = median).
        """
        self.min_bars = min_bars
        self.volume_spike_threshold = volume_spike_threshold
        self.spread_percentile = spread_percentile
    
    def get_metrics(
        self,
        market_id: str,
        outcome_id: str,
        ohlcv_bars: List[OHLCVBar],
    ) -> Optional[ProxiedOrderbookMetrics]:
        """Get orderbook-like metrics from OHLCV bars.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            ohlcv_bars: OHLCV bars (sorted by timestamp, most recent last).
            
        Returns:
            ProxiedOrderbookMetrics or None if insufficient data.
        """
        if not ohlcv_bars or len(ohlcv_bars) < self.min_bars:
            logger.debug(
                "insufficient_ohlcv_data",
                market_id=market_id,
                bars=len(ohlcv_bars) if ohlcv_bars else 0,
                required=self.min_bars,
            )
            return None
        
        # Use recent bars
        recent_bars = ohlcv_bars[-self.min_bars:]
        current_bar = recent_bars[-1]
        
        # Calculate spread estimate
        spread_estimate, spread_pct, spread_vol = self._estimate_spread(recent_bars)
        
        # Calculate volume metrics
        volume_ma, volume_ratio, liquidity_event = self._analyze_volume(recent_bars)
        
        # Estimate price impact
        price_impact = self._estimate_price_impact(recent_bars)
        
        # Estimate buy pressure
        buy_pressure = self._estimate_buy_pressure(recent_bars)
        
        # Calculate confidence based on data quality
        confidence = self._calculate_confidence(recent_bars)
        
        return ProxiedOrderbookMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=current_bar.timestamp,
            estimated_spread=spread_estimate,
            spread_percentage=spread_pct,
            spread_volatility=spread_vol,
            volume_ma=volume_ma,
            volume_ratio=volume_ratio,
            liquidity_event=liquidity_event,
            estimated_price_impact_bps=price_impact,
            estimated_buy_pressure=buy_pressure,
            bars_used=len(recent_bars),
            confidence=confidence,
        )
    
    def _estimate_spread(self, bars: List[OHLCVBar]) -> tuple[Decimal, float, float]:
        """Estimate bid-ask spread from high-low ranges.
        
        Returns:
            (spread_estimate, spread_percentage, spread_volatility)
        """
        # Calculate spreads from each bar's range
        spreads = [float(bar.high - bar.low) for bar in bars]
        
        # Use percentile (median by default) as spread estimate
        spreads_sorted = sorted(spreads)
        idx = int(len(spreads_sorted) * self.spread_percentile)
        spread_estimate = Decimal(str(spreads_sorted[idx]))
        
        # Calculate spread as percentage of price
        avg_close = sum(float(bar.close) for bar in bars) / len(bars)
        spread_pct = (float(spread_estimate) / avg_close) * 100 if avg_close > 0 else 0
        
        # Calculate spread volatility (how much it varies)
        mean_spread = sum(spreads) / len(spreads)
        variance = sum((s - mean_spread) ** 2 for s in spreads) / len(spreads)
        spread_vol = variance ** 0.5
        
        return spread_estimate, spread_pct, spread_vol
    
    def _analyze_volume(self, bars: List[OHLCVBar]) -> tuple[Decimal, float, bool]:
        """Analyze volume patterns.
        
        Returns:
            (volume_ma, volume_ratio, liquidity_event)
        """
        volumes = [float(bar.volume) for bar in bars]
        
        # Moving average
        volume_ma = Decimal(str(sum(volumes) / len(volumes)))
        
        # Current volume ratio
        current_volume = float(bars[-1].volume)
        volume_ratio = current_volume / float(volume_ma) if float(volume_ma) > 0 else 1.0
        
        # Liquidity event = volume spike
        liquidity_event = volume_ratio >= self.volume_spike_threshold
        
        return volume_ma, volume_ratio, liquidity_event
    
    def _estimate_price_impact(self, bars: List[OHLCVBar]) -> float:
        """Estimate price impact in basis points per $100 trade.
        
        Uses historical relationship between volume and price movement.
        """
        if len(bars) < 2:
            return 0.0
        
        # Calculate average price movement per unit volume
        impacts = []
        for bar in bars:
            if float(bar.volume) > 0:
                price_move = float(bar.high - bar.low)
                avg_price = float(bar.close)
                volume = float(bar.volume)
                
                if avg_price > 0:
                    # Price move (%) per dollar of volume
                    impact = (price_move / avg_price) / volume
                    impacts.append(impact)
        
        if not impacts:
            return 0.0
        
        # Average impact, scaled to $100 trade, in basis points
        avg_impact = sum(impacts) / len(impacts)
        impact_per_100 = avg_impact * 100 * 10000  # Scale to bps per $100
        
        return max(0.0, min(impact_per_100, 1000.0))  # Cap at 10% (1000 bps)
    
    def _estimate_buy_pressure(self, bars: List[OHLCVBar]) -> float:
        """Estimate buy pressure (orderbook imbalance proxy).
        
        Uses price movement direction weighted by volume.
        Returns value 0-1 where >0.5 indicates buying pressure.
        """
        if len(bars) < 2:
            return 0.5
        
        # Calculate weighted price movements
        buy_volume = 0.0
        sell_volume = 0.0
        
        for i in range(1, len(bars)):
            prev_close = float(bars[i-1].close)
            curr_close = float(bars[i].close)
            curr_volume = float(bars[i].volume)
            
            if curr_close > prev_close:
                # Price went up = buying pressure
                weight = (curr_close - prev_close) / prev_close if prev_close > 0 else 0
                buy_volume += curr_volume * weight
            elif curr_close < prev_close:
                # Price went down = selling pressure
                weight = (prev_close - curr_close) / prev_close if prev_close > 0 else 0
                sell_volume += curr_volume * weight
        
        total = buy_volume + sell_volume
        if total == 0:
            return 0.5
        
        buy_pressure = buy_volume / total
        return max(0.0, min(buy_pressure, 1.0))
    
    def _calculate_confidence(self, bars: List[OHLCVBar]) -> float:
        """Calculate confidence in proxy metrics based on data quality.
        
        Returns value 0-1 where 1 is highest confidence.
        """
        # More bars = higher confidence
        bar_confidence = min(len(bars) / 50, 1.0)  # Full confidence at 50 bars
        
        # More volume = higher confidence
        volumes = [float(bar.volume) for bar in bars]
        avg_volume = sum(volumes) / len(volumes)
        volume_confidence = min(avg_volume / 100, 1.0)  # Full confidence at $100 avg volume
        
        # Less volatility in spreads = higher confidence
        spreads = [float(bar.high - bar.low) for bar in bars]
        mean_spread = sum(spreads) / len(spreads)
        if mean_spread > 0:
            cv = (sum((s - mean_spread) ** 2 for s in spreads) / len(spreads)) ** 0.5 / mean_spread
            volatility_confidence = max(0, 1.0 - cv)  # Lower CV = higher confidence
        else:
            volatility_confidence = 0.5
        
        # Combined confidence (weighted average)
        confidence = (
            bar_confidence * 0.4 +
            volume_confidence * 0.3 +
            volatility_confidence * 0.3
        )
        
        return max(0.0, min(confidence, 1.0))
    
    def detect_liquidity_events(
        self,
        market_id: str,
        outcome_id: str,
        ohlcv_bars: List[OHLCVBar],
        lookback_periods: int = 5,
    ) -> List[tuple[datetime, str]]:
        """Detect liquidity events from volume and spread changes.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            ohlcv_bars: OHLCV bars.
            lookback_periods: How many recent bars to check.
            
        Returns:
            List of (timestamp, event_type) tuples.
        """
        if len(ohlcv_bars) < self.min_bars:
            return []
        
        events = []
        recent_bars = ohlcv_bars[-lookback_periods:]
        
        # Calculate baseline metrics
        baseline_bars = ohlcv_bars[-(self.min_bars + lookback_periods):-lookback_periods]
        baseline_volume = sum(float(b.volume) for b in baseline_bars) / len(baseline_bars)
        baseline_spread = sum(float(b.high - b.low) for b in baseline_bars) / len(baseline_bars)
        
        # Check each recent bar for events
        for bar in recent_bars:
            volume_ratio = float(bar.volume) / baseline_volume if baseline_volume > 0 else 1.0
            spread = float(bar.high - bar.low)
            spread_ratio = spread / baseline_spread if baseline_spread > 0 else 1.0
            
            # Volume spike
            if volume_ratio >= self.volume_spike_threshold:
                events.append((bar.timestamp, "volume_spike"))
            
            # Spread widening (liquidity decrease)
            if spread_ratio >= 2.0:
                events.append((bar.timestamp, "spread_widening"))
            
            # Spread tightening (liquidity increase)
            if spread_ratio <= 0.5 and spread_ratio > 0:
                events.append((bar.timestamp, "spread_tightening"))
        
        return events


def create_orderbook_snapshot_from_ohlcv(
    market_id: str,
    outcome_id: str,
    ohlcv_bars: List[OHLCVBar],
    proxy: Optional[OHLCVOrderbookProxy] = None,
) -> Optional[dict]:
    """Create a pseudo-orderbook snapshot from OHLCV data.
    
    This provides a dict with similar structure to real orderbook snapshots
    for compatibility with existing code.
    
    Args:
        market_id: Market ID.
        outcome_id: Outcome ID.
        ohlcv_bars: OHLCV bars.
        proxy: OHLCVOrderbookProxy instance (creates if None).
        
    Returns:
        Dict with orderbook-like structure, or None if insufficient data.
    """
    if not proxy:
        proxy = OHLCVOrderbookProxy()
    
    metrics = proxy.get_metrics(market_id, outcome_id, ohlcv_bars)
    if not metrics:
        return None
    
    current_bar = ohlcv_bars[-1]
    
    # Estimate bid and ask from current price and spread
    mid_price = float(current_bar.close)
    spread = float(metrics.estimated_spread)
    
    bid_price = mid_price - (spread / 2)
    ask_price = mid_price + (spread / 2)
    
    # Estimate depths from volume
    estimated_depth = float(metrics.volume_ma) / 10  # Rough proxy
    
    return {
        "market_id": market_id,
        "outcome_id": outcome_id,
        "timestamp": metrics.timestamp,
        "bids": [{"price": bid_price, "size": estimated_depth}],
        "asks": [{"price": ask_price, "size": estimated_depth}],
        "spread": float(metrics.estimated_spread),
        "midpoint": mid_price,
        "best_bid": bid_price,
        "best_ask": ask_price,
        "bid_depth": estimated_depth,
        "ask_depth": estimated_depth,
        "imbalance_ratio": metrics.estimated_buy_pressure / (1 - metrics.estimated_buy_pressure) if metrics.estimated_buy_pressure < 1 else 999,
        "is_proxy": True,
        "proxy_confidence": metrics.confidence,
        "proxy_method": "ohlcv_derived",
    }
