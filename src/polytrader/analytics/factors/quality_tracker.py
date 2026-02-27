"""
Market Quality Tracker Service.

Tracks market resolution quality and detects potential manipulation.
Provides quality scores that feed into risk management and factor analysis.

Key Use Cases:
- Factor Analysis: quality_factor, manipulation_risk_factor
- Risk Management: Avoid low-quality markets
- Market Research: Identify reliable market categories
- Strategy Selection: Focus on clean, well-resolved markets
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class QualityMetrics:
    """Quality metrics for a market."""
    
    market_id: str
    
    # Resolution quality
    resolution_quality_score: float = 1.0  # 0-1, higher = cleaner resolution
    was_disputed: bool = False
    dispute_duration_hours: Optional[int] = None
    resolution_speed_hours: Optional[int] = None  # Time from close to resolution
    
    # Manipulation detection
    manipulation_score: float = 0.0  # 0-1, higher = more suspicious
    price_manipulation_events: int = 0
    unusual_volume_spikes: int = 0
    suspicious_trade_patterns: int = 0
    
    # Category quality (historical)
    category_avg_quality: Optional[float] = None
    category_dispute_rate: Optional[float] = None


@dataclass
class ManipulationSignal:
    """Detected manipulation signal."""
    
    market_id: str
    timestamp: datetime
    signal_type: str  # 'price_spike', 'wash_trading', 'pump_dump', 'unusual_volume'
    confidence: float  # 0-1
    description: str
    evidence: Dict


class MarketQualityTracker:
    """
    Service for tracking market resolution quality and manipulation detection.
    
    This service analyzes:
    1. Resolution quality (clean vs disputed)
    2. Resolution speed (time from close to resolution)
    3. Price manipulation patterns
    4. Category-level quality trends
    
    Quality indicators:
    - Clean, fast resolutions = high quality
    - Disputes, delays = lower quality
    - Unusual price movements = manipulation risk
    - Historical category performance
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the MarketQualityTracker.
        
        Args:
            session: SQLAlchemy async session for database access
        """
        self.session = session
        self.logger = logger
    
    async def calculate_resolution_quality(
        self,
        market_id: str
    ) -> float:
        """
        Calculate resolution quality score (0-1).
        
        Factors considered:
        - Was it disputed? (major penalty)
        - Resolution speed (faster = better)
        - Category historical quality
        
        Args:
            market_id: Market ID to analyze
            
        Returns:
            Quality score from 0 (worst) to 1 (best)
        """
        # Get market resolution info
        query = text("""
            SELECT 
                m.status,
                m.end_date,
                m.resolution_date,
                m.category,
                m.resolved_outcome_id
            FROM markets m
            WHERE m.id = :market_id
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        row = result.fetchone()
        
        if not row or row.status != "resolved":
            # Market not resolved yet - return neutral score
            return 0.5
        
        quality_score = 1.0
        
        # Check for disputes (TODO: needs API support for dispute data)
        # For now, we assume no disputes unless we detect anomalies
        was_disputed = False
        
        # Penalize if disputed
        if was_disputed:
            quality_score *= 0.3  # Major penalty for disputes
        
        # Check resolution speed
        if row.end_date and row.resolution_date:
            resolution_hours = (row.resolution_date - row.end_date).total_seconds() / 3600
            
            # Reward fast resolutions (< 24 hours = full credit)
            if resolution_hours < 24:
                speed_bonus = 1.0
            elif resolution_hours < 72:  # 1-3 days
                speed_bonus = 0.9
            elif resolution_hours < 168:  # 3-7 days
                speed_bonus = 0.8
            else:  # > 1 week
                speed_bonus = 0.6
            
            quality_score *= speed_bonus
        
        # Factor in category historical quality
        if row.category:
            category_quality = await self.calculate_category_quality_score(row.category)
            # Blend: 70% this market, 30% category average
            quality_score = quality_score * 0.7 + category_quality * 0.3
        
        return min(max(quality_score, 0.0), 1.0)  # Clamp to [0, 1]
    
    async def detect_manipulation_patterns(
        self,
        market_id: str,
        lookback_days: int = 30
    ) -> Decimal:
        """
        Detect manipulation patterns and return risk score.
        
        Detects:
        - Unusual price spikes/crashes
        - Wash trading (back-and-forth between same traders)
        - Pump and dump patterns
        - Abnormal volume spikes
        
        Args:
            market_id: Market ID to analyze
            lookback_days: Days of history to analyze
            
        Returns:
            Manipulation risk score (0-1, higher = more risky)
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        manipulation_signals = []
        
        # 1. Detect price spikes
        price_spikes = await self._detect_price_spikes(market_id, cutoff_date)
        manipulation_signals.extend(price_spikes)
        
        # 2. Detect volume anomalies
        volume_spikes = await self._detect_volume_anomalies(market_id, cutoff_date)
        manipulation_signals.extend(volume_spikes)
        
        # 3. Detect wash trading (TODO: needs more sophisticated analysis)
        # Placeholder for now
        
        # Calculate aggregate manipulation score
        if not manipulation_signals:
            return Decimal("0.0")
        
        # Weight by confidence and recency
        total_score = 0.0
        for signal in manipulation_signals:
            # More recent signals weighted higher
            age_hours = (datetime.now(timezone.utc) - signal.timestamp).total_seconds() / 3600
            recency_weight = max(0.5, 1.0 - (age_hours / (lookback_days * 24)))

            # Ensure float type to avoid Decimal/float mismatch
            signal_score = float(signal.confidence) * recency_weight
            total_score += signal_score

        # Normalize to [0, 1]
        # Cap at 1.0 if we have 3+ high-confidence signals
        manipulation_score = min(float(total_score) / 3.0, 1.0)
        
        return Decimal(str(manipulation_score))
    
    async def _detect_price_spikes(
        self,
        market_id: str,
        cutoff_date: datetime
    ) -> List[ManipulationSignal]:
        """
        Detect unusual price spikes or crashes.
        
        A spike is defined as: price change > 3 standard deviations
        """
        # Get price history from OHLCV
        query = text("""
            SELECT 
                timestamp,
                close as price,
                LAG(close) OVER (ORDER BY timestamp) as prev_price
            FROM ohlcv_bars
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_date
            ORDER BY timestamp
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_date": cutoff_date
        })
        rows = result.fetchall()
        
        if len(rows) < 10:  # Need enough data
            return []
        
        # Calculate price changes
        price_changes = []
        for row in rows:
            if row.prev_price and row.prev_price > 0:
                # Convert Decimal to float to avoid type mismatch with numpy operations
                pct_change = float(row.price - row.prev_price) / float(row.prev_price)
                price_changes.append((row.timestamp, pct_change))
        
        if not price_changes:
            return []
        
        # Calculate statistics
        changes_array = np.array([x[1] for x in price_changes])
        mean_change = np.mean(changes_array)
        std_change = np.std(changes_array)
        
        # Detect outliers (> 3 standard deviations)
        signals = []
        for timestamp, change in price_changes:
            z_score = abs((change - mean_change) / std_change) if std_change > 0 else 0
            
            if z_score > 3:  # 3-sigma event
                confidence = min(z_score / 5.0, 1.0)  # Cap at 5-sigma
                
                signals.append(ManipulationSignal(
                    market_id=market_id,
                    timestamp=timestamp,
                    signal_type="price_spike",
                    confidence=confidence,
                    description=f"Unusual price movement: {change*100:.1f}% ({z_score:.1f} std devs)",
                    evidence={
                        "price_change_pct": float(change),
                        "z_score": float(z_score),
                        "mean_change": float(mean_change),
                        "std_change": float(std_change)
                    }
                ))
        
        return signals
    
    async def _detect_volume_anomalies(
        self,
        market_id: str,
        cutoff_date: datetime
    ) -> List[ManipulationSignal]:
        """Detect unusual volume spikes."""
        query = text("""
            SELECT 
                timestamp,
                volume
            FROM ohlcv_bars
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_date
            ORDER BY timestamp
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_date": cutoff_date
        })
        rows = result.fetchall()
        
        if len(rows) < 10:
            return []
        
        volumes = np.array([float(row.volume) for row in rows if row.volume])
        
        if len(volumes) == 0:
            return []
        
        mean_volume = np.mean(volumes)
        std_volume = np.std(volumes)
        
        if std_volume == 0:
            return []
        
        # Detect volume spikes
        signals = []
        for row in rows:
            if not row.volume:
                continue
            
            z_score = (float(row.volume) - mean_volume) / std_volume
            
            if z_score > 3:  # Unusual volume spike
                confidence = min(z_score / 5.0, 1.0)
                
                signals.append(ManipulationSignal(
                    market_id=market_id,
                    timestamp=row.timestamp,
                    signal_type="unusual_volume",
                    confidence=confidence,
                    description=f"Volume spike: {z_score:.1f}x normal",
                    evidence={
                        "volume": float(row.volume),
                        "z_score": float(z_score),
                        "mean_volume": float(mean_volume)
                    }
                ))
        
        return signals
    
    async def analyze_dispute_history(
        self,
        category: str
    ) -> Dict:
        """
        Analyze dispute history for a category.
        
        Args:
            category: Market category (e.g., 'politics', 'crypto', 'sports')
            
        Returns:
            Dict with dispute statistics
        """
        # TODO: This requires dispute data from Polymarket API
        # For now, return placeholder
        return {
            "category": category,
            "total_resolved": 0,
            "disputed_count": 0,
            "dispute_rate": 0.0,
            "avg_resolution_hours": None
        }
    
    async def calculate_category_quality_score(
        self,
        category: str
    ) -> float:
        """
        Calculate average quality score for a category.
        
        Args:
            category: Market category
            
        Returns:
            Quality score (0-1)
        """
        query = text("""
            SELECT 
                AVG(resolution_quality_score) as avg_quality,
                COUNT(*) as market_count
            FROM market_success_metrics msm
            JOIN markets m ON msm.market_id = m.id
            WHERE m.category = :category
              AND msm.resolution_quality_score IS NOT NULL
        """)
        
        result = await self.session.execute(query, {"category": category})
        row = result.fetchone()
        
        if not row or row.market_count == 0:
            # Default to neutral if no history
            return 0.75
        
        return float(row.avg_quality or 0.75)
    
    async def update_quality_metrics(
        self,
        market_id: str
    ) -> QualityMetrics:
        """
        Calculate and update quality metrics for a market.
        
        Args:
            market_id: Market ID to update
            
        Returns:
            Calculated QualityMetrics
        """
        # Calculate metrics
        resolution_quality = await self.calculate_resolution_quality(market_id)
        manipulation_score = await self.detect_manipulation_patterns(market_id)
        
        # Get market info for category quality
        query = text("""
            SELECT category, end_date, resolution_date
            FROM markets
            WHERE id = :market_id
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        market_row = result.fetchone()
        
        category_quality = None
        resolution_speed_hours = None
        
        if market_row:
            if market_row.category:
                category_quality = await self.calculate_category_quality_score(market_row.category)
            
            if market_row.end_date and market_row.resolution_date:
                resolution_speed_hours = (market_row.resolution_date - market_row.end_date).total_seconds() / 3600
        
        metrics = QualityMetrics(
            market_id=market_id,
            resolution_quality_score=resolution_quality,
            manipulation_score=float(manipulation_score),
            category_avg_quality=category_quality,
            resolution_speed_hours=resolution_speed_hours
        )
        
        # Update market_success_metrics table
        await self._update_quality_in_db(metrics)
        
        self.logger.info(
            "quality_metrics_updated",
            market_id=market_id,
            quality_score=resolution_quality,
            manipulation_score=float(manipulation_score)
        )
        
        return metrics
    
    async def _update_quality_in_db(self, metrics: QualityMetrics) -> None:
        """Update quality metrics in market_success_metrics table."""
        query = text("""
            UPDATE market_success_metrics
            SET 
                resolution_quality_score = :quality_score,
                manipulation_score = :manipulation_score,
                price_manipulation_events = :manipulation_events,
                updated_at = NOW()
            WHERE market_id = :market_id
        """)
        
        await self.session.execute(query, {
            "market_id": metrics.market_id,
            "quality_score": metrics.resolution_quality_score,
            "manipulation_score": metrics.manipulation_score,
            "manipulation_events": metrics.price_manipulation_events
        })
        
        await self.session.commit()
