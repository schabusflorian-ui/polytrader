"""
Information Cascade Detector - Detect Sequential Herding Behavior.

An information cascade occurs when:
1. Traders ignore their private information
2. They copy the actions of previous traders
3. This creates a self-reinforcing pattern that may be wrong

Different from simple herding:
- Herding = correlated trading at the same time
- Cascade = sequential copying (A follows B follows C)

Cascade Detection:
1. Sequential Trade Analysis - Do trades follow each other in time?
2. Price Impact Patterns - Does each trade push price in same direction?
3. Trader Behavior - Are traders following previous trades blindly?
4. Information Decay - Is private information being discarded?

Trading Implications:
- Cascades often end with sharp reversals
- Early detection allows contrarian positioning
- Late cascades are dangerous (momentum exhaustion)

Inspired by:
- Banerjee (1992) "A Simple Model of Herd Behavior"
- Bikhchandani et al. (1992) "A Theory of Fads, Fashion, Custom, and Cultural Change"
- Poker: "Monkey see, monkey do" at loose tables
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class CascadeSignal:
    """Detected information cascade signal."""
    
    # Required fields (no defaults)
    market_id: str
    outcome_id: str
    cascade_direction: Literal["BUY", "SELL"]  # Direction of the cascade
    cascade_strength: float  # 0-1, how strong is the cascade
    cascade_duration_minutes: float  # How long has it been going
    cascade_depth: int  # Number of sequential trades in cascade
    price_at_start: float
    current_price: float
    total_price_move: float  # Total price move during cascade
    stage: Literal["EARLY", "MIDDLE", "LATE", "EXHAUSTED"]
    estimated_remaining_momentum: float  # 0-1, how much momentum left
    reversal_probability: float  # Probability of reversal
    recommended_action: Literal["FOLLOW", "FADE", "WAIT"]
    confidence: float
    squeeze_risk: float  # Risk of cascade acceleration
    reversal_velocity: float  # Expected speed of reversal
    
    # Optional fields (with defaults)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict:
        return {
            "market_id": self.market_id,
            "outcome_id": self.outcome_id,
            "timestamp": self.timestamp.isoformat(),
            "cascade_direction": self.cascade_direction,
            "cascade_strength": self.cascade_strength,
            "cascade_duration_minutes": self.cascade_duration_minutes,
            "cascade_depth": self.cascade_depth,
            "price_at_start": self.price_at_start,
            "current_price": self.current_price,
            "total_price_move": self.total_price_move,
            "stage": self.stage,
            "recommended_action": self.recommended_action,
            "reversal_probability": self.reversal_probability,
            "confidence": self.confidence,
        }


@dataclass
class TradeSequence:
    """A sequence of trades for cascade analysis."""
    trader_id: str
    timestamp: datetime
    side: str  # "BUY" or "SELL"
    price: float
    size: float
    time_since_previous: float  # seconds


class InformationCascadeDetector:
    """
    Detect information cascades in prediction markets.
    
    A cascade is identified by:
    1. Sequential trades in same direction
    2. Short time intervals between trades
    3. Price moving consistently in one direction
    4. Lack of counter-trading (no opposition)
    
    Cascade Stages:
    - EARLY: Just starting, high momentum potential
    - MIDDLE: Established, still has momentum
    - LATE: Momentum slowing, reversal risk increasing
    - EXHAUSTED: Cascade ending, high reversal probability
    
    Trading Strategy:
    - EARLY cascade: Consider following (momentum)
    - LATE cascade: Consider fading (mean reversion)
    - EXHAUSTED cascade: High-conviction fade
    
    Example:
        detector = InformationCascadeDetector(session)
        
        # Check for cascade
        signal = await detector.detect_cascade(market_id, outcome_id)
        
        if signal and signal.stage == "EXHAUSTED":
            # High-probability fade opportunity
            fade_direction = "SELL" if signal.cascade_direction == "BUY" else "BUY"
    """
    
    # Cascade detection parameters
    MIN_SEQUENCE_LENGTH = 5  # Minimum trades to consider a cascade
    MAX_INTER_TRADE_SECONDS = 300  # 5 minutes max between trades
    MIN_DIRECTION_RATIO = 0.75  # 75%+ trades in same direction
    
    def __init__(
        self,
        session: AsyncSession,
        lookback_minutes: int = 60,
        min_price_move: float = 0.02,
    ):
        """
        Initialize the Information Cascade Detector.
        
        Args:
            session: Database session
            lookback_minutes: How far back to look for cascades
            min_price_move: Minimum price move to consider significant
        """
        self.session = session
        self.lookback_minutes = lookback_minutes
        self.min_price_move = min_price_move
        self.logger = logger
    
    async def detect_cascade(
        self,
        market_id: str,
        outcome_id: str,
    ) -> Optional[CascadeSignal]:
        """
        Detect if there's an information cascade in progress.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            CascadeSignal if cascade detected, None otherwise
        """
        self.logger.debug("detecting_cascade", market_id=market_id, outcome_id=outcome_id)
        
        # Get recent trade sequence
        trades = await self._get_trade_sequence(market_id, outcome_id)
        
        if len(trades) < self.MIN_SEQUENCE_LENGTH:
            return None
        
        # Analyze sequence for cascade patterns
        cascade_analysis = self._analyze_sequence(trades)
        
        if not cascade_analysis["is_cascade"]:
            return None
        
        # Determine cascade stage
        stage = self._determine_cascade_stage(cascade_analysis, trades)
        
        # Calculate reversal probability
        reversal_prob = self._calculate_reversal_probability(cascade_analysis, stage)
        
        # Determine recommended action
        action = self._recommend_action(stage, reversal_prob, cascade_analysis)
        
        # Calculate confidence
        confidence = self._calculate_confidence(cascade_analysis, len(trades))
        
        return CascadeSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            cascade_direction=cascade_analysis["direction"],
            cascade_strength=cascade_analysis["strength"],
            cascade_duration_minutes=cascade_analysis["duration_minutes"],
            cascade_depth=cascade_analysis["depth"],
            price_at_start=cascade_analysis["start_price"],
            current_price=cascade_analysis["end_price"],
            total_price_move=cascade_analysis["total_move"],
            stage=stage,
            estimated_remaining_momentum=1.0 - reversal_prob,
            reversal_probability=reversal_prob,
            recommended_action=action,
            confidence=confidence,
            squeeze_risk=cascade_analysis.get("squeeze_risk", 0.3),
            reversal_velocity=cascade_analysis.get("reversal_velocity", 0.0),
        )
    
    async def find_active_cascades(
        self,
        limit: int = 20,
    ) -> List[CascadeSignal]:
        """
        Find all active cascades across markets.
        
        Args:
            limit: Maximum cascades to return
            
        Returns:
            List of CascadeSignal for active cascades
        """
        self.logger.info("finding_active_cascades")
        
        # Get markets with recent activity
        active_markets = await self._get_active_markets()
        
        cascades = []
        for market in active_markets:
            try:
                signal = await self.detect_cascade(
                    market["market_id"],
                    market["outcome_id"]
                )
                
                if signal:
                    cascades.append(signal)
            except Exception as e:
                self.logger.warning(
                    "cascade_detection_failed",
                    market_id=market["market_id"],
                    error=str(e)
                )
        
        # Sort by strength
        cascades.sort(key=lambda x: x.cascade_strength, reverse=True)
        
        self.logger.info("active_cascades_found", count=len(cascades))
        
        return cascades[:limit]
    
    async def _get_trade_sequence(
        self,
        market_id: str,
        outcome_id: str
    ) -> List[TradeSequence]:
        """Get recent trade sequence for analysis."""
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.lookback_minutes)
        
        query = text("""
            SELECT 
                trader_id,
                timestamp,
                side,
                price,
                size,
                EXTRACT(EPOCH FROM (timestamp - LAG(timestamp) OVER (ORDER BY timestamp))) 
                    as seconds_since_prev
            FROM trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff
            ORDER BY timestamp
        """)
        
        try:
            result = await self.session.execute(query, {
                "market_id": market_id,
                "outcome_id": outcome_id,
                "cutoff": cutoff_time
            })
            rows = result.fetchall()
            
            return [
                TradeSequence(
                    trader_id=row.trader_id,
                    timestamp=row.timestamp,
                    side=row.side,
                    price=float(row.price),
                    size=float(row.size),
                    time_since_previous=float(row.seconds_since_prev or 0)
                )
                for row in rows
            ]
        except Exception as e:
            self.logger.warning("trade_sequence_fetch_failed", error=str(e))
            return []
    
    def _analyze_sequence(self, trades: List[TradeSequence]) -> Dict:
        """Analyze trade sequence for cascade patterns."""
        if not trades:
            return {"is_cascade": False}
        
        # Count trades by direction
        buy_count = sum(1 for t in trades if t.side == "BUY")
        sell_count = len(trades) - buy_count
        
        # Determine dominant direction
        total = len(trades)
        if buy_count > sell_count:
            direction = "BUY"
            direction_ratio = buy_count / total
        else:
            direction = "SELL"
            direction_ratio = sell_count / total
        
        # Check if it's a cascade (strong direction bias)
        is_cascade = direction_ratio >= self.MIN_DIRECTION_RATIO
        
        if not is_cascade:
            return {"is_cascade": False}
        
        # Calculate cascade metrics
        start_price = trades[0].price
        end_price = trades[-1].price
        total_move = end_price - start_price
        
        # Duration
        duration_seconds = (trades[-1].timestamp - trades[0].timestamp).total_seconds()
        duration_minutes = duration_seconds / 60
        
        # Find longest consecutive sequence in direction
        max_consecutive = 0
        current_consecutive = 0
        for trade in trades:
            if trade.side == direction:
                current_consecutive += 1
                max_consecutive = max(max_consecutive, current_consecutive)
            else:
                current_consecutive = 0
        
        # Calculate strength (direction ratio * price move significance)
        price_move_significance = min(abs(total_move) / 0.10, 1.0)  # 10% move = max
        strength = direction_ratio * 0.6 + price_move_significance * 0.4
        
        # Analyze inter-trade intervals (cascade = quick succession)
        intervals = [t.time_since_previous for t in trades[1:] if t.time_since_previous > 0]
        avg_interval = sum(intervals) / len(intervals) if intervals else 300
        
        # Tighter intervals = stronger cascade
        interval_factor = 1.0 - min(avg_interval / self.MAX_INTER_TRADE_SECONDS, 1.0)
        strength = strength * (0.7 + 0.3 * interval_factor)
        
        return {
            "is_cascade": True,
            "direction": direction,
            "direction_ratio": direction_ratio,
            "strength": min(strength, 1.0),
            "depth": max_consecutive,
            "start_price": start_price,
            "end_price": end_price,
            "total_move": total_move,
            "duration_minutes": duration_minutes,
            "avg_interval_seconds": avg_interval,
            "squeeze_risk": direction_ratio * 0.5,  # Higher direction = more squeeze risk
            "reversal_velocity": abs(total_move) / duration_minutes if duration_minutes > 0 else 0,
        }
    
    def _determine_cascade_stage(
        self,
        analysis: Dict,
        trades: List[TradeSequence]
    ) -> Literal["EARLY", "MIDDLE", "LATE", "EXHAUSTED"]:
        """Determine the stage of the cascade."""
        strength = analysis["strength"]
        duration = analysis["duration_minutes"]
        depth = analysis["depth"]
        
        # Recent momentum check
        if len(trades) >= 5:
            recent_trades = trades[-5:]
            recent_direction_ratio = sum(
                1 for t in recent_trades if t.side == analysis["direction"]
            ) / 5
        else:
            recent_direction_ratio = analysis["direction_ratio"]
        
        # Stage determination
        if duration < 10 and depth < 10:
            return "EARLY"
        elif duration < 30 and recent_direction_ratio > 0.7:
            return "MIDDLE"
        elif recent_direction_ratio < 0.6:
            return "EXHAUSTED"
        else:
            return "LATE"
    
    def _calculate_reversal_probability(
        self,
        analysis: Dict,
        stage: str
    ) -> float:
        """Calculate probability of cascade reversal."""
        # Base probability by stage
        stage_base = {
            "EARLY": 0.15,
            "MIDDLE": 0.30,
            "LATE": 0.55,
            "EXHAUSTED": 0.80,
        }
        
        base_prob = stage_base[stage]
        
        # Adjust for strength (stronger cascade = longer before reversal)
        strength_adjustment = (1 - analysis["strength"]) * 0.15
        
        # Adjust for price move (larger moves more likely to revert)
        move_size = abs(analysis["total_move"])
        move_adjustment = min(move_size / 0.15, 1.0) * 0.10
        
        reversal_prob = base_prob + strength_adjustment + move_adjustment
        
        return min(max(reversal_prob, 0.0), 0.95)
    
    def _recommend_action(
        self,
        stage: str,
        reversal_prob: float,
        analysis: Dict
    ) -> Literal["FOLLOW", "FADE", "WAIT"]:
        """Recommend trading action based on cascade analysis."""
        if stage == "EARLY" and analysis["strength"] > 0.7:
            return "FOLLOW"  # Ride the momentum
        elif stage == "EXHAUSTED" or reversal_prob > 0.65:
            return "FADE"  # Trade against the cascade
        elif stage == "LATE" and reversal_prob > 0.5:
            return "FADE"
        else:
            return "WAIT"  # Uncertain, wait for clarity
    
    def _calculate_confidence(self, analysis: Dict, sample_size: int) -> float:
        """Calculate confidence in the cascade signal."""
        # Base confidence from sample size
        size_confidence = min(sample_size / 20, 1.0)
        
        # Confidence from direction ratio (stronger = more confident)
        direction_confidence = analysis["direction_ratio"]
        
        # Confidence from strength
        strength_confidence = analysis["strength"]
        
        # Weighted combination
        confidence = (
            size_confidence * 0.3 +
            direction_confidence * 0.4 +
            strength_confidence * 0.3
        )
        
        return min(confidence, 0.95)
    
    async def _get_active_markets(self) -> List[Dict]:
        """Get markets with recent trading activity."""
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.lookback_minutes)
        
        query = text("""
            SELECT DISTINCT
                t.market_id,
                t.outcome_id
            FROM trades t
            JOIN markets m ON t.market_id = m.id
            WHERE t.timestamp >= :cutoff
              AND m.status = 'open'
            GROUP BY t.market_id, t.outcome_id
            HAVING COUNT(*) >= :min_trades
            ORDER BY COUNT(*) DESC
            LIMIT 100
        """)
        
        try:
            result = await self.session.execute(query, {
                "cutoff": cutoff_time,
                "min_trades": self.MIN_SEQUENCE_LENGTH
            })
            rows = result.fetchall()
            
            return [
                {"market_id": row.market_id, "outcome_id": row.outcome_id}
                for row in rows
            ]
        except Exception as e:
            self.logger.warning("active_markets_fetch_failed", error=str(e))
            return []
