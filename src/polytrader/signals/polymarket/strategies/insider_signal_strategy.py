"""
Insider Signal Strategy - Trades based on detected insider activity.

This strategy uses the EnhancedInsiderDetector to identify markets where
potential insider trading is detected. It generates signals to follow
the insider's direction with appropriate position sizing and risk management.

**Key Insight**: Fresh wallets making large bets, coordinated wallet clusters,
and volume anomalies often precede major price moves. Following these patterns
can capture significant edge (~85% accuracy target based on Polysights data).

**Risk Management**:
- Conservative position sizing (1-5% of portfolio)
- Strict stop losses (50% of position value)
- Time-based exits (72h default)
- False positive filtering to avoid bots/arbs/MMs
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.models import RiskControl, Signal
from polytrader.core.models_polymarket import Market
from polytrader.core.types import RiskControlStatus, RiskControlType, SignalDirection
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class InsiderSignalStrategy(BaseStrategy):
    """
    Strategy that trades based on insider detection signals.
    
    Signal Logic:
    1. Check for active insider trading signals in the database
    2. Validate signal hasn't expired
    3. Check market liquidity is sufficient
    4. Generate signal in direction of insider activity
    5. Apply conservative position sizing
    
    Parameters:
    - min_signal_strength: Minimum strength for trading (default: 0.6)
    - min_confidence: Minimum confidence level (default: 0.5)
    - max_fp_probability: Maximum acceptable false positive rate (default: 0.25)
    - max_position_pct: Maximum position size as % of portfolio (default: 0.05)
    - min_liquidity_usd: Minimum market liquidity to trade (default: 10000)
    """
    
    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        min_signal_strength: float = 0.6,
        min_confidence: float = 0.5,
        max_fp_probability: float = 0.25,
        max_position_pct: float = 0.05,
        min_liquidity_usd: float = 10000,
    ):
        """Initialize Insider Signal Strategy.
        
        Args:
            session: Database session for querying signals
            min_signal_strength: Minimum signal strength to trade
            min_confidence: Minimum confidence level
            max_fp_probability: Maximum false positive probability
            max_position_pct: Maximum position as % of portfolio
            min_liquidity_usd: Minimum market liquidity
        """
        self._name = "insider_signal"
        self._version = "1.0.0"
        self.description = "Trades based on detected insider activity patterns"
        
        self.session = session
        self.min_signal_strength = min_signal_strength
        self.min_confidence = min_confidence
        self.max_fp_probability = max_fp_probability
        self.max_position_pct = max_position_pct
        self.min_liquidity_usd = min_liquidity_usd
        
        # Cache for active signals (refreshed periodically)
        self._signal_cache: dict = {}
        self._cache_timestamp: Optional[datetime] = None
        self._cache_ttl_seconds = 60  # Refresh every minute
    
    @property
    def name(self) -> str:
        """Strategy name."""
        return self._name
    
    @property
    def version(self) -> str:
        """Strategy version."""
        return self._version
    
    def analyze(
        self,
        market: Market,
        market_data: MarketData,
        context: StrategyContext,
    ) -> StrategyResult:
        """Analyze market for insider signal opportunities.
        
        Args:
            market: Market to analyze.
            market_data: Market data.
            context: Strategy context.
        
        Returns:
            Strategy result with signals.
        """
        # Check if we have an active insider signal for this market
        insider_signal = self._get_insider_signal_for_market(market.id)
        
        if not insider_signal:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="No active insider signal for this market",
            )
        
        # Validate signal parameters
        if insider_signal.get("strength", 0) < self.min_signal_strength:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Signal strength too low: {insider_signal.get('strength')}",
            )
        
        if insider_signal.get("confidence", 0) < self.min_confidence:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Signal confidence too low: {insider_signal.get('confidence')}",
            )
        
        if insider_signal.get("false_positive_probability", 1) > self.max_fp_probability:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"FP probability too high: {insider_signal.get('false_positive_probability')}",
            )
        
        # Check market liquidity
        if market.liquidity and market.liquidity < self.min_liquidity_usd:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason=f"Market liquidity too low: {market.liquidity}",
            )
        
        # Check signal hasn't expired
        expires_at = insider_signal.get("expires_at")
        if expires_at and datetime.utcnow() > expires_at:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="Insider signal has expired",
            )
        
        # Determine direction
        direction_str = insider_signal.get("direction", "BUY")
        direction = SignalDirection.LONG if direction_str == "BUY" else SignalDirection.SHORT
        
        # Find the target outcome
        outcome_id = insider_signal.get("outcome_id")
        target_outcome = None
        
        if outcome_id and market.outcomes:
            for outcome in market.outcomes:
                if outcome.id == outcome_id:
                    target_outcome = outcome
                    break
        
        if not target_outcome and market.outcomes:
            # Default to first outcome for LONG, second for SHORT
            if direction == SignalDirection.LONG:
                target_outcome = market.outcomes[0]
            elif len(market.outcomes) > 1:
                target_outcome = market.outcomes[1]
            else:
                target_outcome = market.outcomes[0]
        
        if not target_outcome:
            return StrategyResult.no_signal(
                strategy_name=self.name,
                market_id=market.id,
                reason="No valid outcome found",
            )
        
        # Calculate confidence based on multiple factors
        base_confidence = insider_signal.get("strength", 0.5) * insider_signal.get("confidence", 0.5)
        
        # Adjust confidence based on signal components
        if insider_signal.get("fresh_wallet_score"):
            base_confidence *= (1 + float(insider_signal.get("fresh_wallet_score", 0)) * 0.2)
        if insider_signal.get("cluster_score"):
            base_confidence *= (1 + float(insider_signal.get("cluster_score", 0)) * 0.1)
        
        # Cap confidence at 1.0
        confidence = min(base_confidence, 1.0)
        
        # Calculate expected edge
        expected_edge = insider_signal.get("expected_edge", 0.05)
        
        # Calculate position size
        position_pct = insider_signal.get("suggested_position_pct", 0.02)
        position_pct = min(float(position_pct), self.max_position_pct)
        
        # Get current price
        current_price = float(target_outcome.price) if target_outcome.price else 0.5
        
        # Create signal
        signal = Signal(
            market_id=market.id,
            outcome_id=target_outcome.id,
            direction=direction,
            confidence=confidence,
            edge=expected_edge,
            entry_price=Decimal(str(current_price)),
            target_price=Decimal(str(insider_signal.get("take_profit_price", current_price + 0.1))),
            stop_price=Decimal(str(insider_signal.get("stop_loss_price", max(current_price - 0.1, 0.05)))),
            strategy=self.name,
            strategy_version=self.version,
            timestamp=datetime.utcnow(),
            ttl=timedelta(hours=insider_signal.get("time_horizon_hours", 72)),
            metadata={
                "source_type": insider_signal.get("source_type"),
                "signal_id": insider_signal.get("id"),
                "fresh_wallet_score": insider_signal.get("fresh_wallet_score"),
                "cluster_score": insider_signal.get("cluster_score"),
                "volume_anomaly_score": insider_signal.get("volume_anomaly_score"),
                "timing_score": insider_signal.get("timing_score"),
                "position_pct": position_pct,
                "insider_strength": insider_signal.get("strength"),
                "insider_confidence": insider_signal.get("confidence"),
            }
        )
        
        # Build result
        return StrategyResult(
            strategy_name=self.name,
            signals=[signal],
            confidence=confidence,
            market_conditions={
                "insider_signal_active": True,
                "signal_strength": insider_signal.get("strength"),
                "signal_confidence": insider_signal.get("confidence"),
                "source_type": insider_signal.get("source_type"),
            },
            metadata={
                "expected_edge": expected_edge,
                "position_pct": position_pct,
                "time_horizon_hours": insider_signal.get("time_horizon_hours", 72),
                "fp_probability": insider_signal.get("false_positive_probability"),
            },
            timestamp=datetime.utcnow(),
        )
    
    def get_risk_controls_for_signal(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
    ) -> List[RiskControl]:
        """Define risk controls for insider signal positions.
        
        Insider signals use:
        - Tighter stop loss (50% of position value, or ~15% price move)
        - Conservative take profit (80% of expected edge)
        - Time-based exit (72h default)
        
        Args:
            signal: The signal that triggered the position.
            position_id: ID of the position.
            entry_price: Entry price.
            
        Returns:
            List of risk controls.
        """
        controls = []
        
        # Get parameters from signal metadata
        time_horizon = signal.metadata.get("time_horizon_hours", 72) if signal.metadata else 72
        
        # Stop loss - tighter than default for insider signals
        # Use 15% price drop as stop (represents ~30-50% position loss)
        stop_loss_pct = -0.50  # 50% loss trigger
        
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.STOP_LOSS,
            trigger_pnl_pct=stop_loss_pct,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": "Insider signal stop loss"
            }
        ))
        
        # Take profit - conservative based on expected edge
        take_profit_pct = 0.80  # 80% gain target (most insider bets win big)
        
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TAKE_PROFIT,
            trigger_pnl_pct=take_profit_pct,
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": "Insider signal take profit"
            }
        ))
        
        # Time-based exit - close position after time_horizon if not resolved
        controls.append(RiskControl(
            control_id=str(uuid.uuid4()),
            position_id=position_id,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            control_type=RiskControlType.TIME_EXIT,
            trigger_time=datetime.utcnow() + timedelta(hours=time_horizon),
            status=RiskControlStatus.ACTIVE,
            created_at=datetime.utcnow(),
            metadata={
                "strategy": self.name,
                "strategy_version": self.version,
                "risk_profile": "insider_conservative",
                "reason": f"Insider signal time exit ({time_horizon}h)"
            }
        ))
        
        return controls
    
    def _get_insider_signal_for_market(self, market_id: str) -> Optional[dict]:
        """Get active insider signal for a market from cache or database.
        
        Args:
            market_id: Market ID
            
        Returns:
            Signal dict or None
        """
        # Check if cache is valid
        if self._cache_timestamp:
            age = (datetime.utcnow() - self._cache_timestamp).total_seconds()
            if age < self._cache_ttl_seconds:
                return self._signal_cache.get(market_id)
        
        # Cache is stale or empty - would need to refresh from DB
        # In production, this would be done asynchronously
        # For now, return cached value if available
        return self._signal_cache.get(market_id)
    
    async def refresh_signal_cache(self) -> None:
        """Refresh the insider signal cache from database.
        
        This should be called periodically by a background task.
        """
        if not self.session:
            logger.warning("no_session_for_signal_cache")
            return
        
        query = text("""
            SELECT 
                id,
                source_type,
                market_id,
                outcome_id,
                market_question,
                direction,
                strength,
                confidence,
                expected_edge,
                fresh_wallet_score,
                cluster_score,
                volume_anomaly_score,
                timing_score,
                category_accuracy_score,
                false_positive_probability,
                liquidity_risk,
                suggested_position_pct,
                entry_price_target,
                take_profit_price,
                stop_loss_price,
                time_horizon_hours,
                expires_at
            FROM insider_trading_signals
            WHERE status = 'active'
              AND (expires_at IS NULL OR expires_at > NOW())
            ORDER BY strength DESC, confidence DESC
        """)
        
        try:
            result = await self.session.execute(query)
            
            new_cache = {}
            for row in result.fetchall():
                new_cache[row.market_id] = {
                    "id": row.id,
                    "source_type": row.source_type,
                    "market_id": row.market_id,
                    "outcome_id": row.outcome_id,
                    "market_question": row.market_question,
                    "direction": row.direction,
                    "strength": float(row.strength) if row.strength else 0,
                    "confidence": float(row.confidence) if row.confidence else 0,
                    "expected_edge": float(row.expected_edge) if row.expected_edge else 0.05,
                    "fresh_wallet_score": float(row.fresh_wallet_score) if row.fresh_wallet_score else None,
                    "cluster_score": float(row.cluster_score) if row.cluster_score else None,
                    "volume_anomaly_score": float(row.volume_anomaly_score) if row.volume_anomaly_score else None,
                    "timing_score": float(row.timing_score) if row.timing_score else None,
                    "category_accuracy_score": float(row.category_accuracy_score) if row.category_accuracy_score else None,
                    "false_positive_probability": float(row.false_positive_probability) if row.false_positive_probability else 0.15,
                    "liquidity_risk": float(row.liquidity_risk) if row.liquidity_risk else 0,
                    "suggested_position_pct": float(row.suggested_position_pct) if row.suggested_position_pct else 0.02,
                    "entry_price_target": float(row.entry_price_target) if row.entry_price_target else None,
                    "take_profit_price": float(row.take_profit_price) if row.take_profit_price else None,
                    "stop_loss_price": float(row.stop_loss_price) if row.stop_loss_price else None,
                    "time_horizon_hours": row.time_horizon_hours or 72,
                    "expires_at": row.expires_at,
                }
            
            self._signal_cache = new_cache
            self._cache_timestamp = datetime.utcnow()
            
            logger.info(
                "insider_signal_cache_refreshed",
                signal_count=len(new_cache)
            )
            
        except Exception as e:
            logger.error("refresh_signal_cache_failed", error=str(e))
    
    def set_signal_cache(self, signals: dict) -> None:
        """Set signal cache directly (for testing or manual updates).
        
        Args:
            signals: Dict mapping market_id to signal dict
        """
        self._signal_cache = signals
        self._cache_timestamp = datetime.utcnow()


# Convenience function to create strategy with database session
def create_insider_signal_strategy(
    session: AsyncSession,
    **kwargs
) -> InsiderSignalStrategy:
    """Create an InsiderSignalStrategy with database session.
    
    Args:
        session: Database session
        **kwargs: Additional strategy parameters
        
    Returns:
        Configured InsiderSignalStrategy
    """
    return InsiderSignalStrategy(session=session, **kwargs)
