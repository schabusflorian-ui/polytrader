"""
Microstructure-based trading strategies.

Strategies that exploit orderbook microstructure signals:
- Imbalance reversion
- Informed flow following
- Liquidity provision
- Quote stuffing detection
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.types import SignalDirection
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.signals.polymarket.orderbook_analyzer import (
    OrderbookAnalyzer,
    OrderbookSignals,
    LiquidityEvent,
    FlowToxicity,
    HiddenOrderSignal,
)
from polytrader.signals.polymarket.orderbook_proxy import (
    OHLCVOrderbookProxy,
    ProxiedOrderbookMetrics,
)
from polytrader.signals.polymarket.strategies.base_strategy import (
    BaseStrategy,
    Signal,
    StrategyResult,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

logger = get_logger(__name__)


@dataclass
class MicrostructureSignal:
    """Microstructure-based signal with detailed reasoning."""
    
    signal: Signal
    microstructure_signals: Optional[OrderbookSignals]
    liquidity_events: list[LiquidityEvent]
    toxicity: Optional[FlowToxicity]
    hidden_orders: list[HiddenOrderSignal]
    reasoning: list[str]


class ImbalanceReversionStrategy(BaseStrategy):
    """
    Trade against extreme order imbalances (mean reversion).
    
    Core Thesis:
    - Extreme orderbook imbalances often revert to balance
    - Large one-sided depth suggests temporary mispricing
    - Works best in liquid markets with no new information
    
    Entry Signals:
    - Extreme imbalance (>3:1 ratio) on one side
    - No recent large liquidity events (avoid manipulation)
    - Low flow toxicity (no informed trading)
    - Stable spread (not widening)
    
    Edge Requirements:
    - Orderbook imbalance > 3:1
    - Flow toxicity < 0.4 (mostly uninformed flow)
    - Spread < 3%
    - No large liquidity removals in last 5 minutes
    - Time to close: 6-48 hours
    
    Exit Signals:
    - Imbalance normalizes (<1.5:1)
    - Liquidity event on our side (support/resistance)
    - Toxicity spikes (informed traders entering)
    - Target profit reached (0.5-2%)
    - Stop loss (0.3%)
    
    OHLCV Proxy Support:
    - Uses OHLCV bars when real orderbook unavailable
    - Buy pressure from price+volume → imbalance proxy
    - Volume spikes → liquidity events
    - Confidence scoring adjusts position sizing
    """
    
    def __init__(self):
        """Initialize strategy with OHLCV proxy."""
        super().__init__()
        self.ohlcv_proxy = OHLCVOrderbookProxy(
            min_bars=20,
            volume_spike_threshold=2.5,
        )
    
    @property
    def name(self) -> str:
        return "imbalance_reversion"
    
    @property
    def version(self) -> str:
        return "1.1.0"  # Updated with OHLCV proxy support
    
    # Thresholds
    MIN_IMBALANCE_RATIO = 3.0  # Minimum for entry (3:1)
    NORMALIZE_IMBALANCE_RATIO = 1.5  # Exit when imbalance normalizes
    MAX_TOXICITY_SCORE = 0.4  # Maximum flow toxicity for entry
    MAX_SPREAD_PCT = 3.0  # Maximum spread (3%)
    MIN_TIME_TO_CLOSE_HOURS = 6
    MAX_TIME_TO_CLOSE_HOURS = 48
    
    # P&L targets
    TARGET_PROFIT_MIN = 0.005  # 0.5%
    TARGET_PROFIT_MAX = 0.02  # 2%
    STOP_LOSS = 0.003  # 0.3%
    
    def __init__(
        self,
        orderbook_analyzer: Optional[OrderbookAnalyzer] = None,
        streaming_service: Optional[OrderbookStreamingService] = None,
        use_ohlcv_proxy: bool = True,
    ):
        """Initialize strategy.
        
        Args:
            orderbook_analyzer: Real orderbook analyzer (optional).
            streaming_service: Orderbook streaming service (optional).
            use_ohlcv_proxy: Enable OHLCV proxy fallback (default: True).
        """
        self.orderbook_analyzer = orderbook_analyzer or OrderbookAnalyzer(
            streaming_service=streaming_service
        )
        self.streaming_service = streaming_service
        self.use_ohlcv_proxy = use_ohlcv_proxy
        
        # Track active positions
        self.active_positions: dict[tuple[str, str], MicrostructureSignal] = {}
    
    def _get_orderbook_signals_with_fallback(
        self,
        market_id: str,
        outcome_id: str,
        ohlcv_bars: Optional[list] = None,
        snapshot_override: Optional["OrderbookSnapshot"] = None,
    ) -> tuple[Optional[OrderbookSignals], bool]:
        """Get orderbook signals with OHLCV proxy fallback.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            ohlcv_bars: OHLCV bars for proxy (required if using proxy).
            snapshot_override: Optional point-in-time snapshot for backtesting.

        Returns:
            (orderbook_signals, is_proxy) tuple.
        """
        # Try real orderbook first (with backtest snapshot override if provided)
        try:
            ob_signals = self.orderbook_analyzer.analyze_order_book(
                market_id,
                outcome_id,
                snapshot_override=snapshot_override  # Point-in-time snapshot for backtest
            )
            if ob_signals:
                return ob_signals, False
        except Exception as e:
            logger.debug("orderbook_unavailable", error=str(e))
        
        # Fall back to OHLCV proxy
        if self.use_ohlcv_proxy and ohlcv_bars and self.ohlcv_proxy:
            try:
                proxy_metrics = self.ohlcv_proxy.get_metrics(market_id, outcome_id, ohlcv_bars)
                if proxy_metrics and proxy_metrics.confidence > 0.3:
                    # Convert proxy metrics to OrderbookSignals format
                    ob_signals = self._proxy_to_orderbook_signals(proxy_metrics)
                    logger.info(
                        "using_ohlcv_proxy",
                        market_id=market_id[:16],
                        confidence=f"{proxy_metrics.confidence:.0%}"
                    )
                    return ob_signals, True
            except Exception as e:
                logger.warning("ohlcv_proxy_failed", error=str(e))
        
        return None, False
    
    def _proxy_to_orderbook_signals(self, metrics: ProxiedOrderbookMetrics) -> OrderbookSignals:
        """Convert OHLCV proxy metrics to OrderbookSignals format.
        
        Args:
            metrics: Proxied orderbook metrics.
            
        Returns:
            OrderbookSignals compatible object.
        """
        # Calculate imbalance ratio from buy pressure
        # buy_pressure of 0.7 = 70% buying = 7:3 ratio = 2.33
        imbalance_ratio = metrics.estimated_buy_pressure / (1 - metrics.estimated_buy_pressure) if metrics.estimated_buy_pressure < 0.999 else 999.0
        
        return OrderbookSignals(
            market_id=metrics.market_id,
            outcome_id=metrics.outcome_id,
            timestamp=metrics.timestamp,
            spread_pct=metrics.spread_percentage,
            imbalance_ratio=imbalance_ratio,
            total_depth=metrics.volume_ma * Decimal("2"),  # Rough estimate
            buy_pressure=metrics.estimated_buy_pressure,
            sell_pressure=1 - metrics.estimated_buy_pressure,
            net_flow=metrics.estimated_buy_pressure * 2 - 1,  # Scale to -1 to 1
            informed_score=0.5,  # Unknown from OHLCV
            large_order_count=1 if metrics.liquidity_event else 0,
            signal_strength=metrics.estimated_buy_pressure * 2 - 1,  # -1 to 1
            confidence=metrics.confidence,
        )
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Generate mean reversion signals from orderbook imbalances."""
        
        signals = []
        reasoning = []
        
        try:
            market_id = market.id
            # Get all outcomes to analyze
            outcomes = market_data.all_outcomes or []
            if not outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reasoning": ["No outcomes available"]},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Analyze primary outcome (or iterate over all)
            outcome = outcomes[0]
            outcome_id = outcome.id
            key = (market_id, outcome_id)
            
            # Get comprehensive microstructure analysis (with OHLCV fallback)
            ohlcv_bars = market_data.ohlcv_data if hasattr(market_data, 'ohlcv_data') else None
            ob_signals, is_proxy = self._get_orderbook_signals_with_fallback(
                market_id,
                outcome_id,
                ohlcv_bars,
                snapshot_override=market_data.orderbook_snapshot  # Point-in-time snapshot for backtest
            )
            
            if not ob_signals:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reasoning": ["No orderbook or OHLCV data"]},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Add proxy indicator to reasoning
            if is_proxy:
                reasoning.append(f"Using OHLCV proxy (confidence: {ob_signals.confidence:.0%})")
            
            # Check if we have an active position
            if key in self.active_positions:
                exit_signal = self._check_exit_conditions(
                    market, outcome, context, market_data, ob_signals
                )
                if exit_signal:
                    signals.append(exit_signal.signal)
                    reasoning.extend(exit_signal.reasoning)
                    del self.active_positions[key]
                
                # Calculate confidence based on signal count and strength
                confidence = sum(s.strength for s in signals) / len(signals) if signals else 0.0
                
                return StrategyResult(
                    strategy_name=self.name,
                    signals=signals,
                    confidence=confidence,
                    market_conditions={"imbalance": ob_signals.imbalance_ratio, "spread": ob_signals.spread_pct},
                    metadata={"reasoning": reasoning},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Check entry conditions
            entry_signal = self._check_entry_conditions(
                market, outcome, context, market_data, ob_signals
            )
            
            if entry_signal:
                signals.append(entry_signal.signal)
                reasoning.extend(entry_signal.reasoning)
                self.active_positions[key] = entry_signal
            
        except Exception as e:
            logger.error(
                "imbalance_reversion_failed",
                market_id=market.id,
                error=str(e)
            )
            reasoning.append(f"Error: {str(e)}")
        
        # Calculate confidence based on signal count and strength
        confidence = sum(s.strength for s in signals) / len(signals) if signals else 0.0
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={"imbalance": ob_signals.imbalance_ratio if 'ob_signals' in locals() else 0.0,
                             "spread": ob_signals.spread_pct if 'ob_signals' in locals() else 0.0},
            metadata={"reasoning": reasoning},
            timestamp=datetime.now(timezone.utc)
        )
    
    def _check_entry_conditions(
        self,
        market,
        outcome,
        context: StrategyContext,
        market_data: MarketData,
        ob_signals: OrderbookSignals,
    ) -> Optional[MicrostructureSignal]:
        """Check if entry conditions are met."""
        
        reasoning = []
        market_id = market.id
        outcome_id = outcome.id
        
        # 0. Market quality filters (Priority 3)
        # Filter out illiquid/stale markets with suspicious characteristics
        MIN_LIQUIDITY = 1000  # $1k minimum (reduced from $10k - data provider already filters)
        MAX_SPREAD_QUALITY_PCT = 10.0  # 10% maximum spread
        MAX_IMBALANCE_RATIO = 20.0  # Flag suspicious ratios > 20:1
        
        # Check minimum liquidity
        if hasattr(market, 'liquidity') and market.liquidity is not None:
            if float(market.liquidity) < MIN_LIQUIDITY:
                reasoning.append(f"Liquidity too low (${float(market.liquidity):.0f} < ${MIN_LIQUIDITY})")
                return None
        
        # Check spread is not absurdly wide (likely illiquid/stale)
        if ob_signals.spread_pct > MAX_SPREAD_QUALITY_PCT:
            reasoning.append(f"Spread absurdly wide ({ob_signals.spread_pct:.1f}% > {MAX_SPREAD_QUALITY_PCT}%) - likely stale market")
            return None
        
        # Check for suspicious imbalance ratios (>20:1 suggests stale/broken orderbook)
        if ob_signals.imbalance_ratio > MAX_IMBALANCE_RATIO:
            reasoning.append(f"Suspicious imbalance ratio ({ob_signals.imbalance_ratio:.1f}:1 > {MAX_IMBALANCE_RATIO}:1) - likely stale orderbook")
            return None
        
        # 1. Check time to close (skip if end_date not set)
        from datetime import datetime
        if market.end_date:
            reference_time = getattr(market_data, 'timestamp', None) or datetime.now(timezone.utc)
            hours_to_close = (market.end_date - reference_time).total_seconds() / 3600
            
            if hours_to_close < self.MIN_TIME_TO_CLOSE_HOURS:
                reasoning.append(f"Too close to resolution ({hours_to_close:.1f}h)")
                return None
            
            if hours_to_close > self.MAX_TIME_TO_CLOSE_HOURS:
                reasoning.append(f"Too far from resolution ({hours_to_close:.1f}h)")
                return None
        # If no end_date, skip time filter (market may not have resolution date set)
        
        # 2. Check imbalance (must be extreme)
        imbalance = ob_signals.imbalance_ratio
        
        if imbalance < self.MIN_IMBALANCE_RATIO and imbalance > (1.0 / self.MIN_IMBALANCE_RATIO):
            reasoning.append(f"Imbalance not extreme enough ({imbalance:.2f})")
            return None
        
        # 3. Check spread (must be reasonable)
        if ob_signals.spread_pct > self.MAX_SPREAD_PCT:
            reasoning.append(f"Spread too wide ({ob_signals.spread_pct:.2f}%)")
            return None
        
        # 4. Check flow toxicity (want uninformed flow only)
        toxicity = self.orderbook_analyzer.calculate_flow_toxicity(market_id, outcome_id)
        if toxicity and toxicity.toxicity_score > self.MAX_TOXICITY_SCORE:
            reasoning.append(f"Flow too toxic ({toxicity.toxicity_score:.2f})")
            return None
        
        # 5. Check for recent liquidity events (avoid manipulation)
        liquidity_events = self.orderbook_analyzer.detect_liquidity_events(
            market_id, outcome_id, lookback_window=5
        )
        
        recent_removals = [
            e for e in liquidity_events
            if e.event_type == "REMOVE" and
               (datetime.now(timezone.utc) - e.timestamp).total_seconds() < 300
        ]
        
        if recent_removals:
            reasoning.append(f"Recent liquidity removal detected ({len(recent_removals)})")
            return None
        
        # Determine direction (fade the imbalance)
        if imbalance > self.MIN_IMBALANCE_RATIO:
            # Too much bid depth -> SELL (SHORT)
            direction = SignalDirection.SHORT
            confidence = min((imbalance - self.MIN_IMBALANCE_RATIO) / 2.0, 1.0)
            reasoning.append(f"Extreme bid imbalance ({imbalance:.2f}:1) -> SELL")
        else:
            # Too much ask depth -> BUY (LONG)
            direction = SignalDirection.LONG
            confidence = min((1.0/imbalance - self.MIN_IMBALANCE_RATIO) / 2.0, 1.0)
            reasoning.append(f"Extreme ask imbalance (1:{1.0/imbalance:.2f}) -> BUY")
        
        # Adjust confidence based on other factors
        if toxicity:
            confidence *= (1.0 - toxicity.toxicity_score * 0.5)
            reasoning.append(f"Toxicity adjustment: {toxicity.toxicity_score:.2f}")
        
        if ob_signals.spread_pct > 1.0:
            confidence *= (1.0 - ob_signals.spread_pct / 100.0)
            reasoning.append(f"Spread adjustment: {ob_signals.spread_pct:.2f}%")
        
        confidence = max(0.4, min(confidence, 0.9))
        
        # Create signal
        _price = float(getattr(outcome, 'price', None) or 0.5)
        signal = Signal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            strength=confidence,
            source=self.name,
            timestamp=datetime.now(timezone.utc),
            metadata={
                "imbalance_ratio": str(imbalance),
                "spread_pct": str(ob_signals.spread_pct),
                "toxicity_score": str(toxicity.toxicity_score) if toxicity else "None",
                "signal_type": "ENTRY",
                "fair_value": str(self.estimate_fair_value(_price, direction, confidence)),
            }
        )
        
        reasoning.append(f"✓ Entry signal: {direction} @ {confidence:.2f} confidence")
        
        return MicrostructureSignal(
            signal=signal,
            microstructure_signals=ob_signals,
            liquidity_events=liquidity_events,
            toxicity=toxicity,
            hidden_orders=[],
            reasoning=reasoning
        )
    
    def _check_exit_conditions(
        self,
        market,
        outcome,
        context: StrategyContext,
        market_data: MarketData,
        ob_signals: OrderbookSignals,
    ) -> Optional[MicrostructureSignal]:
        """Check if exit conditions are met."""
        
        reasoning = []
        market_id = market.id
        outcome_id = outcome.id
        key = (market_id, outcome_id)
        
        entry_signal = self.active_positions.get(key)
        if not entry_signal:
            return None
        
        # 1. Check if imbalance normalized
        imbalance = ob_signals.imbalance_ratio
        
        if (1.0 / self.NORMALIZE_IMBALANCE_RATIO) < imbalance < self.NORMALIZE_IMBALANCE_RATIO:
            reasoning.append(f"✓ Imbalance normalized ({imbalance:.2f})")
            
            # Exit with opposite direction
            exit_direction = SignalDirection.LONG if entry_signal.signal.direction == SignalDirection.SHORT else SignalDirection.SHORT
            _price = float(getattr(outcome, 'price', None) or 0.5)

            signal = Signal(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=exit_direction,
                strength=0.8,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "EXIT",
                    "exit_reason": "imbalance_normalized",
                    "fair_value": str(self.estimate_fair_value(_price, exit_direction, 0.8)),
                }
            )
            
            return MicrostructureSignal(
                signal=signal,
                microstructure_signals=ob_signals,
                liquidity_events=[],
                toxicity=None,
                hidden_orders=[],
                reasoning=reasoning
            )
        
        # 2. Check toxicity spike
        toxicity = self.orderbook_analyzer.calculate_flow_toxicity(market_id, outcome_id)
        if toxicity and toxicity.toxicity_score > 0.7:
            reasoning.append(f"✓ Toxicity spike ({toxicity.toxicity_score:.2f}) - exit")
            
            exit_direction = SignalDirection.LONG if entry_signal.signal.direction == SignalDirection.SHORT else SignalDirection.SHORT
            _price = float(getattr(outcome, 'price', None) or 0.5)

            signal = Signal(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=exit_direction,
                strength=0.9,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "EXIT",
                    "exit_reason": "toxicity_spike",
                    "fair_value": str(self.estimate_fair_value(_price, exit_direction, 0.9)),
                }
            )
            
            return MicrostructureSignal(
                signal=signal,
                microstructure_signals=ob_signals,
                liquidity_events=[],
                toxicity=toxicity,
                hidden_orders=[],
                reasoning=reasoning
            )
        
        # 3. Check for large liquidity events
        liquidity_events = self.orderbook_analyzer.detect_liquidity_events(
            market_id, outcome_id, lookback_window=3
        )
        
        large_events = [
            e for e in liquidity_events
            if abs(e.pct_change) > 20.0 and
               (datetime.now(timezone.utc) - e.timestamp).total_seconds() < 60
        ]
        
        if large_events:
            reasoning.append(f"✓ Large liquidity event ({large_events[0].event_type})")
            
            exit_direction = SignalDirection.LONG if entry_signal.signal.direction == SignalDirection.SHORT else SignalDirection.SHORT
            _price = float(getattr(outcome, 'price', None) or 0.5)

            signal = Signal(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=exit_direction,
                strength=0.7,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "EXIT",
                    "exit_reason": "liquidity_event",
                    "fair_value": str(self.estimate_fair_value(_price, exit_direction, 0.7)),
                }
            )
            
            return MicrostructureSignal(
                signal=signal,
                microstructure_signals=ob_signals,
                liquidity_events=liquidity_events,
                toxicity=toxicity,
                hidden_orders=[],
                reasoning=reasoning
            )
        
        return None


class InformedFlowFollowingStrategy(BaseStrategy):
    """
    Follow direction of informed/whale orders.
    
    Core Thesis:
    - Informed traders (whales, insiders) have edge
    - Following their flow can be profitable
    - Must distinguish informed from noise
    
    Entry Signals:
    - High informed trading score (>0.7)
    - Consistent directional flow
    - Large orders detected
    - Low flow toxicity initially, then spike (informed entering)
    - Hidden orders detected on one side
    
    Edge Requirements:
    - Informed score > 0.7
    - Net flow in consistent direction
    - Large order activity (>$1000)
    - Time to close: 12-72 hours (enough time for thesis to play out)
    
    Exit Signals:
    - Informed score drops
    - Flow reverses direction
    - Target profit reached (1-5%)
    - Stop loss (0.5%)
    """
    
    @property
    def name(self) -> str:
        return "informed_flow_following"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    # Thresholds
    MIN_INFORMED_SCORE = 0.7
    MIN_NET_FLOW = 0.3  # 30% directional bias
    MIN_LARGE_ORDERS = 2
    MIN_TIME_TO_CLOSE_HOURS = 12
    MAX_TIME_TO_CLOSE_HOURS = 72
    
    # P&L targets
    TARGET_PROFIT_MIN = 0.01  # 1%
    TARGET_PROFIT_MAX = 0.05  # 5%
    STOP_LOSS = 0.005  # 0.5%
    
    def __init__(
        self,
        orderbook_analyzer: Optional[OrderbookAnalyzer] = None,
        streaming_service: Optional[OrderbookStreamingService] = None,
    ):
        """Initialize strategy."""
        self.orderbook_analyzer = orderbook_analyzer or OrderbookAnalyzer(
            streaming_service=streaming_service
        )
        self.streaming_service = streaming_service
        self.active_positions: dict[tuple[str, str], MicrostructureSignal] = {}
    
    def analyze(
        self,
        market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Generate signals following informed order flow."""
        
        signals = []
        reasoning = []
        
        try:
            market_id = market.id
            # Get all outcomes to analyze
            outcomes = market_data.all_outcomes or []
            if not outcomes:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reasoning": ["No outcomes available"]},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Analyze primary outcome (or iterate over all)
            outcome = outcomes[0]
            outcome_id = outcome.id
            key = (market_id, outcome_id)
            
            # Get microstructure analysis (pass snapshot from market_data for backtest correctness)
            ob_signals = self.orderbook_analyzer.analyze_order_book(
                market_id,
                outcome_id,
                snapshot_override=market_data.orderbook_snapshot  # Point-in-time snapshot for backtest
            )
            if not ob_signals:
                return StrategyResult(
                    strategy_name=self.name,
                    signals=[],
                    confidence=0.0,
                    market_conditions={},
                    metadata={"reasoning": ["No orderbook data"]},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Check if we have active position
            if key in self.active_positions:
                exit_signal = self._check_exit_conditions_informed(
                    market, outcome, context, market_data, ob_signals
                )
                if exit_signal:
                    signals.append(exit_signal.signal)
                    reasoning.extend(exit_signal.reasoning)
                    del self.active_positions[key]
                
                # Calculate confidence based on signal count and strength
                confidence = sum(s.strength for s in signals) / len(signals) if signals else 0.0
                
                return StrategyResult(
                    strategy_name=self.name,
                    signals=signals,
                    confidence=confidence,
                    market_conditions={"informed_score": ob_signals.informed_score},
                    metadata={"reasoning": reasoning},
                    timestamp=datetime.now(timezone.utc)
                )
            
            # Check entry conditions
            entry_signal = self._check_entry_conditions_informed(
                market, outcome, context, market_data, ob_signals
            )
            
            if entry_signal:
                signals.append(entry_signal.signal)
                reasoning.extend(entry_signal.reasoning)
                self.active_positions[key] = entry_signal
            
        except Exception as e:
            logger.error(
                "informed_flow_failed",
                market_id=market.id,
                error=str(e)
            )
            reasoning.append(f"Error: {str(e)}")
        
        # Calculate confidence based on signal count and strength
        confidence = sum(s.strength for s in signals) / len(signals) if signals else 0.0
        
        return StrategyResult(
            strategy_name=self.name,
            signals=signals,
            confidence=confidence,
            market_conditions={"informed_score": ob_signals.informed_score if 'ob_signals' in locals() else 0.0},
            metadata={"reasoning": reasoning},
            timestamp=datetime.now(timezone.utc)
        )
    
    def _check_entry_conditions_informed(
        self,
        market,
        outcome,
        context: StrategyContext,
        market_data: MarketData,
        ob_signals: OrderbookSignals,
    ) -> Optional[MicrostructureSignal]:
        """Check if informed flow entry conditions are met."""
        
        reasoning = []
        market_id = market.id
        outcome_id = outcome.id
        
        # 0. Market quality filters (Priority 3)
        MIN_LIQUIDITY = 1000  # $1k minimum (reduced from $10k - data provider already filters)
        MAX_SPREAD_QUALITY_PCT = 10.0  # 10% maximum spread
        MAX_IMBALANCE_RATIO = 20.0  # Flag suspicious ratios > 20:1
        
        # Check minimum liquidity
        if hasattr(market, 'liquidity') and market.liquidity is not None:
            if float(market.liquidity) < MIN_LIQUIDITY:
                reasoning.append(f"Liquidity too low (${float(market.liquidity):.0f} < ${MIN_LIQUIDITY})")
                return None
        
        # Check spread is not absurdly wide
        if ob_signals.spread_pct > MAX_SPREAD_QUALITY_PCT:
            reasoning.append(f"Spread absurdly wide ({ob_signals.spread_pct:.1f}% > {MAX_SPREAD_QUALITY_PCT}%)")
            return None
        
        # Check for suspicious imbalance ratios
        if ob_signals.imbalance_ratio > MAX_IMBALANCE_RATIO:
            reasoning.append(f"Suspicious imbalance ratio ({ob_signals.imbalance_ratio:.1f}:1 > {MAX_IMBALANCE_RATIO}:1)")
            return None
        
        # 1. Check time to close (skip if end_date not set)
        from datetime import datetime
        if market.end_date:
            reference_time = getattr(market_data, 'timestamp', None) or datetime.now(timezone.utc)
            hours_to_close = (market.end_date - reference_time).total_seconds() / 3600
            
            if hours_to_close < self.MIN_TIME_TO_CLOSE_HOURS:
                reasoning.append(f"Too close to resolution ({hours_to_close:.1f}h)")
                return None
            
            if hours_to_close > self.MAX_TIME_TO_CLOSE_HOURS:
                reasoning.append(f"Too far from resolution ({hours_to_close:.1f}h)")
                return None
        # If no end_date, skip time filter (market may not have resolution date set)
        
        # 2. Check informed trading score
        if ob_signals.informed_score < self.MIN_INFORMED_SCORE:
            reasoning.append(f"Informed score too low ({ob_signals.informed_score:.2f})")
            return None
        
        # 3. Check net flow (must be directional)
        if abs(ob_signals.net_flow) < self.MIN_NET_FLOW:
            reasoning.append(f"Flow not directional enough ({ob_signals.net_flow:.2f})")
            return None
        
        # 4. Check large order activity
        if ob_signals.large_order_count < self.MIN_LARGE_ORDERS:
            reasoning.append(f"Insufficient large orders ({ob_signals.large_order_count})")
            return None
        
        # 5. Detect hidden orders (additional confirmation)
        hidden_orders = self.orderbook_analyzer.detect_hidden_orders(market_id, outcome_id)
        
        # Determine direction (follow the flow)
        direction = SignalDirection.LONG if ob_signals.net_flow > 0 else SignalDirection.SHORT
        direction_str = "BUY" if direction == SignalDirection.LONG else "SELL"
        
        # Calculate confidence
        confidence = (
            ob_signals.informed_score * 0.5 +
            abs(ob_signals.net_flow) * 0.3 +
            min(ob_signals.large_order_count / 5.0, 1.0) * 0.2
        )
        
        # Boost confidence if hidden orders align
        if hidden_orders:
            aligned_hidden = [
                h for h in hidden_orders
                if (h.side == "BID" and direction == SignalDirection.LONG) or
                   (h.side == "ASK" and direction == SignalDirection.SHORT)
            ]
            if aligned_hidden:
                confidence = min(confidence * 1.2, 0.95)
                reasoning.append(f"Hidden orders detected on {direction_str} side")
        
        confidence = max(0.5, min(confidence, 0.95))
        
        reasoning.append(f"✓ Informed flow detected: {direction_str}")
        reasoning.append(f"  - Informed score: {ob_signals.informed_score:.2f}")
        reasoning.append(f"  - Net flow: {ob_signals.net_flow:.2f}")
        reasoning.append(f"  - Large orders: {ob_signals.large_order_count}")
        reasoning.append(f"  - Confidence: {confidence:.2f}")
        
        # Create signal
        _price = float(getattr(outcome, 'price', None) or 0.5)
        signal = Signal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            strength=confidence,
            source=self.name,
            timestamp=datetime.now(timezone.utc),
            metadata={
                "informed_score": str(ob_signals.informed_score),
                "net_flow": str(ob_signals.net_flow),
                "large_orders": str(ob_signals.large_order_count),
                "hidden_orders": str(len(hidden_orders)),
                "signal_type": "ENTRY",
                "fair_value": str(self.estimate_fair_value(_price, direction, confidence)),
            }
        )
        
        return MicrostructureSignal(
            signal=signal,
            microstructure_signals=ob_signals,
            liquidity_events=[],
            toxicity=None,
            hidden_orders=hidden_orders,
            reasoning=reasoning
        )
    
    def _check_exit_conditions_informed(
        self,
        market,
        outcome,
        context: StrategyContext,
        market_data: MarketData,
        ob_signals: OrderbookSignals,
    ) -> Optional[MicrostructureSignal]:
        """Check if informed flow exit conditions are met."""
        
        reasoning = []
        market_id = market.id
        outcome_id = outcome.id
        key = (market_id, outcome_id)
        
        entry_signal = self.active_positions.get(key)
        if not entry_signal:
            return None
        
        # 1. Check if informed score dropped
        if ob_signals.informed_score < 0.5:
            reasoning.append(f"✓ Informed score dropped ({ob_signals.informed_score:.2f})")
            
            exit_direction = SignalDirection.LONG if entry_signal.signal.direction == SignalDirection.SHORT else SignalDirection.SHORT
            _price = float(getattr(outcome, 'price', None) or 0.5)

            signal = Signal(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=exit_direction,
                strength=0.8,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "EXIT",
                    "exit_reason": "informed_score_dropped",
                    "fair_value": str(self.estimate_fair_value(_price, exit_direction, 0.8)),
                }
            )
            
            return MicrostructureSignal(
                signal=signal,
                microstructure_signals=ob_signals,
                liquidity_events=[],
                toxicity=None,
                hidden_orders=[],
                reasoning=reasoning
            )
        
        # 2. Check if flow reversed
        entry_direction = entry_signal.signal.direction
        current_flow_direction = SignalDirection.LONG if ob_signals.net_flow > 0 else SignalDirection.SHORT
        
        if entry_direction != current_flow_direction and abs(ob_signals.net_flow) > 0.2:
            reasoning.append(f"✓ Flow reversed ({ob_signals.net_flow:.2f})")
            
            exit_direction = SignalDirection.LONG if entry_direction == SignalDirection.SHORT else SignalDirection.SHORT
            _price = float(getattr(outcome, 'price', None) or 0.5)

            signal = Signal(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=exit_direction,
                strength=0.9,
                source=self.name,
                timestamp=datetime.now(timezone.utc),
                metadata={
                    "signal_type": "EXIT",
                    "exit_reason": "flow_reversed",
                    "fair_value": str(self.estimate_fair_value(_price, exit_direction, 0.9)),
                }
            )
            
            return MicrostructureSignal(
                signal=signal,
                microstructure_signals=ob_signals,
                liquidity_events=[],
                toxicity=None,
                hidden_orders=[],
                reasoning=reasoning
            )
        
        return None
