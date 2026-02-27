"""
Steam Move Detector - Sports Betting Inspired Sharp Money Detection.

Detects rapid price movements indicating sharp/informed money action.
Inspired by sports betting concepts where "steam moves" indicate
coordinated sharp bettor action.

Key Concepts:
- Steam Move: Rapid price movement (>2% per minute) with volume backing
- Line Velocity: Rate of price change over time
- Line Acceleration: Change in velocity (momentum of momentum)

Use Cases:
- Signal Generation: Identify sharp money entry points
- Factor Analysis: steam_move_factor for market scoring
- Trade Timing: Enter with momentum, not against it
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SteamMoveType(str, Enum):
    """Types of steam moves detected."""
    RAPID = "rapid"  # Fast move (< 1 min)
    SUSTAINED = "sustained"  # Steady move (1-5 min)
    ACCELERATING = "accelerating"  # Increasing velocity
    DECELERATING = "decelerating"  # Decreasing velocity


@dataclass
class SteamMove:
    """
    Detected steam move indicating sharp money action.
    
    A steam move is a rapid price movement with significant volume,
    typically indicating coordinated sharp bettor activity.
    """
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Price movement
    price_change: float  # Absolute change in price (e.g., 0.05 = 5 cents)
    price_change_pct: float  # Percentage change
    start_price: float
    end_price: float
    
    # Time characteristics
    time_window_seconds: int
    velocity: float  # Price change per minute
    acceleration: float  # Change in velocity
    
    # Direction and confidence
    direction: Literal["YES", "NO"]  # Which side is being bought
    confidence: float  # 0-1, how certain this is a steam move
    
    # Volume backing
    volume_backing: float  # Dollar volume during the move
    trade_count: int  # Number of trades during move
    
    # Classification
    move_type: SteamMoveType = SteamMoveType.RAPID
    
    # Whale involvement
    whale_participation: float = 0.0  # 0-1, whale volume fraction


@dataclass
class PricePoint:
    """Single price observation with metadata."""
    timestamp: datetime
    price: float
    volume: float = 0.0
    is_whale: bool = False


@dataclass
class SteamMoveMetrics:
    """Aggregate steam move metrics for a market."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Recent steam moves
    steam_move_count_1h: int = 0
    steam_move_count_24h: int = 0
    
    # Direction bias
    net_steam_direction: float = 0.0  # -1 to 1 (negative=NO, positive=YES)
    
    # Velocity metrics
    current_velocity: float = 0.0
    avg_velocity_1h: float = 0.0
    max_velocity_1h: float = 0.0
    
    # Factor score
    steam_move_factor: float = 0.0  # 0-1, normalized score


class SteamMoveDetector:
    """
    Detects steam moves (rapid price movements indicating sharp action).
    
    Inspired by sports betting where steam moves indicate coordinated
    action by sharp bettors. In prediction markets, similar patterns
    can indicate informed traders moving the line.
    
    Detection Methodology:
    1. Calculate price velocity over multiple time windows
    2. Detect velocity exceeding thresholds
    3. Confirm with volume backing
    4. Calculate confidence based on multiple factors
    
    Time Windows:
    - 1 minute: Rapid moves (highest confidence)
    - 5 minutes: Sustained moves
    - 15 minutes: Trend confirmation
    """
    
    def __init__(
        self,
        session: AsyncSession,
        velocity_threshold: float = 0.02,  # 2% per minute
        min_volume: float = 500.0,  # $500 minimum volume
        min_trade_count: int = 3,  # At least 3 trades
        time_windows: List[int] = None,  # Seconds
        confidence_decay_hours: float = 4.0,  # Confidence decays over time
    ):
        """
        Initialize the SteamMoveDetector.
        
        Args:
            session: Database session
            velocity_threshold: Minimum price velocity to trigger (per minute)
            min_volume: Minimum dollar volume to confirm move
            min_trade_count: Minimum trades to confirm move
            time_windows: Time windows in seconds (default: [60, 300, 900])
            confidence_decay_hours: Half-life for confidence decay
        """
        self.session = session
        self.velocity_threshold = velocity_threshold
        self.min_volume = min_volume
        self.min_trade_count = min_trade_count
        self.time_windows = time_windows or [60, 300, 900]  # 1min, 5min, 15min
        self.confidence_decay_hours = confidence_decay_hours
        self.logger = logger
    
    async def detect_steam_moves(
        self,
        market_id: str,
        outcome_id: str,
        lookback_hours: int = 4
    ) -> List[SteamMove]:
        """
        Detect steam moves in recent price history.
        
        Args:
            market_id: Market to analyze
            outcome_id: Outcome to analyze
            lookback_hours: Hours of history to analyze
            
        Returns:
            List of detected SteamMove objects
        """
        # Get price history
        price_history = await self._get_price_history(
            market_id, outcome_id, lookback_hours
        )
        
        if len(price_history) < 5:
            return []
        
        steam_moves = []
        
        # Analyze each time window
        for window_seconds in self.time_windows:
            moves = self._detect_moves_in_window(
                price_history, 
                window_seconds,
                market_id,
                outcome_id
            )
            steam_moves.extend(moves)
        
        # Deduplicate overlapping moves (keep highest confidence)
        steam_moves = self._deduplicate_moves(steam_moves)
        
        self.logger.info(
            "steam_moves_detected",
            market_id=market_id,
            outcome_id=outcome_id,
            move_count=len(steam_moves)
        )
        
        return steam_moves
    
    async def _get_price_history(
        self,
        market_id: str,
        outcome_id: str,
        lookback_hours: int
    ) -> List[PricePoint]:
        """Get price history from trades and OHLCV."""
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
        # Get trades with timestamps
        query = text("""
            SELECT 
                t.timestamp,
                t.price,
                t.quantity * t.price as volume,
                CASE WHEN tp.trader_tier = 'whale' THEN TRUE ELSE FALSE END as is_whale
            FROM trades t
            LEFT JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
            WHERE t.market_id = :market_id
              AND t.outcome_id = :outcome_id
              AND t.timestamp >= :cutoff_time
            ORDER BY t.timestamp
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        
        price_history = []
        for row in result.fetchall():
            price_history.append(PricePoint(
                timestamp=row.timestamp,
                price=float(row.price),
                volume=float(row.volume) if row.volume else 0.0,
                is_whale=row.is_whale or False
            ))
        
        return price_history
    
    def _detect_moves_in_window(
        self,
        price_history: List[PricePoint],
        window_seconds: int,
        market_id: str,
        outcome_id: str
    ) -> List[SteamMove]:
        """Detect steam moves within a specific time window."""
        moves = []
        window_td = timedelta(seconds=window_seconds)
        
        # Sliding window analysis
        for i, start_point in enumerate(price_history):
            # Find end of window
            window_end = start_point.timestamp + window_td
            
            # Collect points in window
            window_points = [start_point]
            total_volume = start_point.volume
            whale_volume = start_point.volume if start_point.is_whale else 0.0
            
            for j in range(i + 1, len(price_history)):
                point = price_history[j]
                if point.timestamp > window_end:
                    break
                window_points.append(point)
                total_volume += point.volume
                if point.is_whale:
                    whale_volume += point.volume
            
            if len(window_points) < 2:
                continue
            
            # Calculate velocity
            end_point = window_points[-1]
            actual_seconds = (end_point.timestamp - start_point.timestamp).total_seconds()
            
            if actual_seconds < 1:  # Avoid division by zero
                continue
            
            price_change = end_point.price - start_point.price
            velocity = (price_change / actual_seconds) * 60  # Per minute
            
            # Check if this qualifies as a steam move
            if abs(velocity) < self.velocity_threshold:
                continue
            
            if total_volume < self.min_volume:
                continue
            
            if len(window_points) < self.min_trade_count:
                continue
            
            # Calculate acceleration (change in velocity over the window)
            acceleration = self._calculate_acceleration(window_points)
            
            # Determine direction
            direction: Literal["YES", "NO"] = "YES" if price_change > 0 else "NO"
            
            # Calculate confidence
            confidence = self._calculate_confidence(
                velocity=abs(velocity),
                volume=total_volume,
                trade_count=len(window_points),
                whale_participation=whale_volume / total_volume if total_volume > 0 else 0,
                window_seconds=window_seconds
            )
            
            # Classify move type
            move_type = self._classify_move_type(velocity, acceleration, window_seconds)
            
            # Create SteamMove
            move = SteamMove(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=start_point.timestamp,
                price_change=price_change,
                price_change_pct=price_change / start_point.price if start_point.price > 0 else 0,
                start_price=start_point.price,
                end_price=end_point.price,
                time_window_seconds=int(actual_seconds),
                velocity=velocity,
                acceleration=acceleration,
                direction=direction,
                confidence=confidence,
                volume_backing=total_volume,
                trade_count=len(window_points),
                move_type=move_type,
                whale_participation=whale_volume / total_volume if total_volume > 0 else 0
            )
            
            moves.append(move)
        
        return moves
    
    def _calculate_velocity(
        self,
        prices: List[float],
        timestamps: List[datetime]
    ) -> float:
        """
        Calculate price velocity (change per minute).
        
        Args:
            prices: List of prices
            timestamps: Corresponding timestamps
            
        Returns:
            Velocity in price units per minute
        """
        if len(prices) < 2:
            return 0.0
        
        price_change = prices[-1] - prices[0]
        time_diff = (timestamps[-1] - timestamps[0]).total_seconds()
        
        if time_diff < 1:
            return 0.0
        
        # Convert to per-minute
        return (price_change / time_diff) * 60
    
    def _calculate_acceleration(
        self,
        points: List[PricePoint]
    ) -> float:
        """
        Calculate acceleration (change in velocity).
        
        Uses linear regression on velocities over sub-windows.
        """
        if len(points) < 4:
            return 0.0
        
        # Calculate velocities for sub-windows
        mid = len(points) // 2
        
        # First half velocity
        first_half = points[:mid + 1]
        v1 = self._calculate_velocity(
            [p.price for p in first_half],
            [p.timestamp for p in first_half]
        )
        
        # Second half velocity
        second_half = points[mid:]
        v2 = self._calculate_velocity(
            [p.price for p in second_half],
            [p.timestamp for p in second_half]
        )
        
        # Time between mid-points
        t1 = first_half[len(first_half) // 2].timestamp
        t2 = second_half[len(second_half) // 2].timestamp
        time_diff = (t2 - t1).total_seconds() / 60  # In minutes
        
        if time_diff < 0.01:
            return 0.0
        
        return (v2 - v1) / time_diff
    
    def _calculate_confidence(
        self,
        velocity: float,
        volume: float,
        trade_count: int,
        whale_participation: float,
        window_seconds: int
    ) -> float:
        """
        Calculate confidence score for a steam move.
        
        Factors:
        - Velocity magnitude (higher = more confident)
        - Volume backing (higher = more confident)
        - Trade count (more trades = more confirmed)
        - Whale participation (whales = more informed)
        - Time window (shorter = more significant)
        """
        # Velocity score (0-1)
        velocity_score = min(velocity / (self.velocity_threshold * 3), 1.0)
        
        # Volume score (0-1)
        volume_score = min(volume / (self.min_volume * 5), 1.0)
        
        # Trade count score (0-1)
        trade_score = min(trade_count / 10, 1.0)
        
        # Whale score (0-1)
        whale_score = whale_participation
        
        # Time window score (shorter = higher)
        time_score = 1.0 - (window_seconds / 900)  # 15 min = 0, 0 min = 1
        time_score = max(0.3, time_score)  # Floor at 0.3
        
        # Weighted combination
        confidence = (
            velocity_score * 0.3 +
            volume_score * 0.25 +
            trade_score * 0.15 +
            whale_score * 0.2 +
            time_score * 0.1
        )
        
        return min(max(confidence, 0.0), 1.0)
    
    def _classify_move_type(
        self,
        velocity: float,
        acceleration: float,
        window_seconds: int
    ) -> SteamMoveType:
        """Classify the type of steam move."""
        if window_seconds <= 60:
            if acceleration > 0:
                return SteamMoveType.ACCELERATING
            return SteamMoveType.RAPID
        elif window_seconds <= 300:
            if acceleration > 0.01:
                return SteamMoveType.ACCELERATING
            elif acceleration < -0.01:
                return SteamMoveType.DECELERATING
            return SteamMoveType.SUSTAINED
        else:
            if acceleration > 0:
                return SteamMoveType.ACCELERATING
            elif acceleration < 0:
                return SteamMoveType.DECELERATING
            return SteamMoveType.SUSTAINED
    
    def _deduplicate_moves(
        self,
        moves: List[SteamMove]
    ) -> List[SteamMove]:
        """Remove overlapping moves, keeping highest confidence."""
        if not moves:
            return []
        
        # Sort by timestamp, then by confidence (descending)
        moves.sort(key=lambda m: (m.timestamp, -m.confidence))
        
        # Remove overlapping moves
        deduplicated = []
        for move in moves:
            # Check if this overlaps with any existing move
            overlaps = False
            for existing in deduplicated:
                # Same market and outcome
                if existing.market_id != move.market_id or existing.outcome_id != move.outcome_id:
                    continue
                
                # Check time overlap (within 2 minutes = overlapping)
                time_diff = abs((move.timestamp - existing.timestamp).total_seconds())
                if time_diff < 120:  # 2 minutes
                    overlaps = True
                    break
            
            if not overlaps:
                deduplicated.append(move)
        
        return deduplicated
    
    async def calculate_steam_move_factor(
        self,
        market_id: str,
        outcome_id: str
    ) -> float:
        """
        Calculate steam move factor (0-1) for factor analysis.
        
        Higher score = more recent steam move activity.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Factor score from 0 (no steam activity) to 1 (high activity)
        """
        # Detect recent steam moves
        moves = await self.detect_steam_moves(market_id, outcome_id, lookback_hours=4)
        
        if not moves:
            return 0.0
        
        # Calculate factor based on:
        # 1. Number of moves (more = higher)
        # 2. Recency (recent = higher)
        # 3. Confidence (higher confidence = higher)
        
        now = datetime.now(timezone.utc)
        factor_score = 0.0
        
        for move in moves:
            # Time decay (half-life = confidence_decay_hours)
            age_hours = (now - move.timestamp).total_seconds() / 3600
            decay = 0.5 ** (age_hours / self.confidence_decay_hours)
            
            # Add weighted contribution
            factor_score += move.confidence * decay
        
        # Normalize to [0, 1]
        # Cap at 3 high-confidence recent moves = 1.0
        factor_score = min(factor_score / 3.0, 1.0)
        
        return factor_score
    
    async def get_steam_move_metrics(
        self,
        market_id: str,
        outcome_id: str
    ) -> SteamMoveMetrics:
        """
        Get comprehensive steam move metrics for a market.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            SteamMoveMetrics with all relevant metrics
        """
        # Get moves for different time windows
        moves_4h = await self.detect_steam_moves(market_id, outcome_id, lookback_hours=4)
        moves_24h = await self.detect_steam_moves(market_id, outcome_id, lookback_hours=24)
        
        # Filter to 1 hour
        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        moves_1h = [m for m in moves_4h if m.timestamp >= one_hour_ago]
        
        # Calculate direction bias
        net_direction = 0.0
        for move in moves_4h:
            direction_sign = 1.0 if move.direction == "YES" else -1.0
            net_direction += direction_sign * move.confidence
        
        if moves_4h:
            net_direction /= len(moves_4h)
        
        # Calculate velocity metrics
        velocities = [m.velocity for m in moves_1h]
        current_velocity = velocities[-1] if velocities else 0.0
        avg_velocity = sum(abs(v) for v in velocities) / len(velocities) if velocities else 0.0
        max_velocity = max(abs(v) for v in velocities) if velocities else 0.0
        
        # Calculate factor
        factor = await self.calculate_steam_move_factor(market_id, outcome_id)
        
        return SteamMoveMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            steam_move_count_1h=len(moves_1h),
            steam_move_count_24h=len(moves_24h),
            net_steam_direction=net_direction,
            current_velocity=current_velocity,
            avg_velocity_1h=avg_velocity,
            max_velocity_1h=max_velocity,
            steam_move_factor=factor
        )
