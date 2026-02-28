"""
Smart Money Consensus Signal Generator

Generates trading signals based on whale/smart money consensus across markets.
Integrates with the whale monitoring system to provide actionable intelligence.

Features:
- Aggregate whale positions into consensus signals
- Calculate signal strength based on whale quality
- Generate buy/sell recommendations
- Track signal performance over time
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel

from polytrader.analytics.whale_monitor import WhaleAlert, WhaleConsensus
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.data.storage import Database, SignalRepository

logger = get_logger(__name__)


# ============================================================================
# Data Models
# ============================================================================


class SmartMoneySignal(BaseModel):
    """Smart money consensus signal for a market."""
    
    market_id: str
    timestamp: datetime
    signal_type: str  # "BUY", "SELL", "HOLD"
    signal_strength: float  # 0.0 to 1.0
    confidence: float  # 0.0 to 1.0
    
    # Whale metrics
    num_whales: int
    total_whale_size: Decimal
    avg_whale_quality: float
    whale_consensus_direction: str  # "BULLISH", "BEARISH", "NEUTRAL"
    
    # Recent activity
    recent_opens: int
    recent_closes: int
    recent_increases: int
    recent_decreases: int
    
    # Price context
    current_price: Optional[Decimal] = None
    avg_whale_entry: Optional[Decimal] = None
    
    # Metadata
    expires_at: datetime
    reason: str  # Human-readable explanation


# ============================================================================
# Signal Generator
# ============================================================================


class SmartMoneySignalGenerator:
    """Generate trading signals from whale consensus data."""
    
    def __init__(
        self,
        database: Database,
        min_whales_for_signal: int = 3,
        min_whale_quality: float = 0.6,
        signal_ttl_minutes: int = 60,
    ):
        """Initialize signal generator.
        
        Args:
            database: Database instance.
            min_whales_for_signal: Minimum whales required for signal.
            min_whale_quality: Minimum average whale quality score.
            signal_ttl_minutes: How long signals remain valid.
        """
        self.database = database
        self.min_whales = min_whales_for_signal
        self.min_quality = min_whale_quality
        self.signal_ttl = timedelta(minutes=signal_ttl_minutes)
        
        # Track recent alerts for signal generation
        self.recent_alerts: dict[str, list[WhaleAlert]] = {}  # market_id -> alerts
        self.alert_window = timedelta(hours=24)
        
        logger.info(
            "smart_money_signal_generator_initialized",
            min_whales=min_whales_for_signal,
            min_quality=min_whale_quality,
            signal_ttl_minutes=signal_ttl_minutes,
        )
    
    def on_whale_alert(self, alert: WhaleAlert):
        """Process incoming whale alert.
        
        Args:
            alert: Whale position alert.
        """
        market_id = alert.market_id
        
        # Add to recent alerts
        if market_id not in self.recent_alerts:
            self.recent_alerts[market_id] = []
        
        self.recent_alerts[market_id].append(alert)
        
        # Clean old alerts
        cutoff = datetime.now(timezone.utc) - self.alert_window
        self.recent_alerts[market_id] = [
            a for a in self.recent_alerts[market_id]
            if a.timestamp > cutoff
        ]
        
        logger.debug(
            "whale_alert_processed",
            market=market_id,
            change_type=alert.change_type,
            recent_alerts=len(self.recent_alerts[market_id])
        )
    
    def on_whale_consensus(self, consensus: WhaleConsensus) -> Optional[SmartMoneySignal]:
        """Process whale consensus and generate signal if appropriate.
        
        Args:
            consensus: Whale consensus data.
            
        Returns:
            Smart money signal or None if criteria not met.
        """
        market_id = consensus.market_id
        
        # Check minimum whale count
        total_whales = consensus.bullish_whales + consensus.bearish_whales
        if total_whales < self.min_whales:
            logger.debug(
                "insufficient_whales_for_signal",
                market=market_id,
                whales=total_whales,
                required=self.min_whales
            )
            return None
        
        # Get whale quality scores
        whale_qualities = self._get_whale_qualities(consensus.top_whales)
        if not whale_qualities:
            logger.warning("no_whale_quality_data", market=market_id)
            return None
        
        avg_quality = sum(whale_qualities) / len(whale_qualities)
        
        # Check minimum quality
        if avg_quality < self.min_quality:
            logger.debug(
                "insufficient_whale_quality",
                market=market_id,
                avg_quality=f"{avg_quality:.2f}",
                required=self.min_quality
            )
            return None
        
        # Get recent alert statistics
        recent_alerts = self.recent_alerts.get(market_id, [])
        opens = sum(1 for a in recent_alerts if a.change_type == "OPEN")
        closes = sum(1 for a in recent_alerts if a.change_type == "CLOSE")
        increases = sum(1 for a in recent_alerts if a.change_type == "INCREASE")
        decreases = sum(1 for a in recent_alerts if a.change_type == "DECREASE")
        
        # Determine signal type
        if consensus.consensus_direction == "BULLISH":
            signal_type = "BUY"
            signal_strength = consensus.consensus_strength
            reason = f"{consensus.bullish_whales} whales bullish (avg quality: {avg_quality:.2f})"
        elif consensus.consensus_direction == "BEARISH":
            signal_type = "SELL"
            signal_strength = consensus.consensus_strength
            reason = f"{consensus.bearish_whales} whales bearish (avg quality: {avg_quality:.2f})"
        else:
            signal_type = "HOLD"
            signal_strength = 0.5
            reason = "No clear whale consensus"
        
        # Calculate confidence (based on whale quality and consensus strength)
        confidence = (avg_quality * 0.6) + (consensus.consensus_strength * 0.4)
        
        # Create signal
        signal = SmartMoneySignal(
            market_id=market_id,
            timestamp=datetime.now(timezone.utc),
            signal_type=signal_type,
            signal_strength=signal_strength,
            confidence=confidence,
            num_whales=total_whales,
            total_whale_size=consensus.total_bullish_size + consensus.total_bearish_size,
            avg_whale_quality=avg_quality,
            whale_consensus_direction=consensus.consensus_direction,
            recent_opens=opens,
            recent_closes=closes,
            recent_increases=increases,
            recent_decreases=decreases,
            expires_at=datetime.now(timezone.utc) + self.signal_ttl,
            reason=reason,
        )
        
        logger.info(
            "smart_money_signal_generated",
            market=market_id,
            signal_type=signal_type,
            strength=f"{signal_strength:.2f}",
            confidence=f"{confidence:.2f}",
            whales=total_whales
        )
        
        # Save to database
        self._save_signal(signal)
        
        return signal
    
    def _get_whale_qualities(self, whale_addresses: list[str]) -> list[float]:
        """Get quality scores for whale addresses.
        
        Args:
            whale_addresses: List of wallet addresses.
            
        Returns:
            List of quality scores.
        """
        if not whale_addresses:
            return []
        
        try:
            with self.database.session() as session:
                placeholders = ",".join([f":addr{i}" for i in range(len(whale_addresses))])
                params = {f"addr{i}": addr for i, addr in enumerate(whale_addresses)}
                
                result = session.execute(
                    f"""
                    SELECT quality_score 
                    FROM trader_profiles 
                    WHERE trader_id IN ({placeholders})
                    AND quality_score IS NOT NULL
                    """,
                    params
                )
                
                scores = [float(row[0]) for row in result.fetchall()]
                return scores
                
        except Exception as e:
            logger.error("whale_quality_fetch_failed", error=str(e))
            return []
    
    def _save_signal(self, signal: SmartMoneySignal):
        """Save signal to database.
        
        Args:
            signal: Smart money signal to save.
        """
        try:
            with self.database.session() as session:
                signal_repo = SignalRepository(session)
                
                # Convert to Signal model expected by repository
                db_signal = Signal(
                    market_id=signal.market_id,
                    strategy_name="smart_money_consensus",
                    signal_type=signal.signal_type.lower(),  # "buy", "sell", "hold"
                    signal_strength=signal.signal_strength,
                    confidence=signal.confidence,
                    timestamp=signal.timestamp,
                    metadata={
                        "num_whales": signal.num_whales,
                        "total_whale_size": str(signal.total_whale_size),
                        "avg_whale_quality": signal.avg_whale_quality,
                        "whale_consensus_direction": signal.whale_consensus_direction,
                        "recent_opens": signal.recent_opens,
                        "recent_closes": signal.recent_closes,
                        "recent_increases": signal.recent_increases,
                        "recent_decreases": signal.recent_decreases,
                        "reason": signal.reason,
                        "expires_at": signal.expires_at.isoformat(),
                    }
                )
                
                signal_repo.create(db_signal)
                session.commit()
                
                logger.debug("signal_saved_to_db", market=signal.market_id)
                
        except Exception as e:
            logger.error("signal_save_failed", market=signal.market_id, error=str(e))
    
    def get_active_signals(
        self,
        market_ids: Optional[list[str]] = None,
        min_confidence: float = 0.6
    ) -> list[SmartMoneySignal]:
        """Get currently active smart money signals.
        
        Args:
            market_ids: Filter by specific markets (None = all).
            min_confidence: Minimum confidence threshold.
            
        Returns:
            List of active signals.
        """
        try:
            with self.database.session() as session:
                signal_repo = SignalRepository(session)
                
                # Build query
                cutoff = datetime.now(timezone.utc)
                
                # Get recent signals
                db_signals = signal_repo.list_by_strategy(
                    strategy_name="smart_money_consensus",
                    limit=1000
                )
                
                # Filter and convert
                active_signals = []
                for db_sig in db_signals:
                    metadata = db_sig.metadata or {}
                    expires_at_str = metadata.get("expires_at")
                    
                    if expires_at_str:
                        expires_at = datetime.fromisoformat(expires_at_str)
                        if expires_at < cutoff:
                            continue  # Expired
                    
                    if db_sig.confidence < min_confidence:
                        continue  # Below confidence threshold
                    
                    if market_ids and db_sig.market_id not in market_ids:
                        continue  # Not in requested markets
                    
                    # Convert to SmartMoneySignal
                    signal = SmartMoneySignal(
                        market_id=db_sig.market_id,
                        timestamp=db_sig.timestamp,
                        signal_type=db_sig.signal_type.upper(),
                        signal_strength=db_sig.signal_strength,
                        confidence=db_sig.confidence,
                        num_whales=metadata.get("num_whales", 0),
                        total_whale_size=Decimal(metadata.get("total_whale_size", "0")),
                        avg_whale_quality=metadata.get("avg_whale_quality", 0.0),
                        whale_consensus_direction=metadata.get("whale_consensus_direction", "NEUTRAL"),
                        recent_opens=metadata.get("recent_opens", 0),
                        recent_closes=metadata.get("recent_closes", 0),
                        recent_increases=metadata.get("recent_increases", 0),
                        recent_decreases=metadata.get("recent_decreases", 0),
                        expires_at=datetime.fromisoformat(expires_at_str) if expires_at_str else cutoff,
                        reason=metadata.get("reason", ""),
                    )
                    active_signals.append(signal)
                
                return active_signals
                
        except Exception as e:
            logger.error("active_signals_fetch_failed", error=str(e))
            return []
