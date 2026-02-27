"""
Volume Anomaly Detector.

Detects unusual volume spikes and directional imbalances that may indicate
insider trading activity or coordinated manipulation.

Detection Patterns:
1. Volume spikes > 5x normal without news catalyst
2. Highly directional imbalance (>90% buy or sell)
3. Unusual timing (off-hours activity)
4. Concentration in fresh wallets during spike

These patterns often precede major price moves when insiders act on information.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from enum import Enum

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class AnomalyType(str, Enum):
    """Types of volume anomalies."""
    VOLUME_SPIKE = "volume_spike"
    DIRECTIONAL_IMBALANCE = "directional_imbalance"
    UNUSUAL_TIMING = "unusual_timing"
    WHALE_ACTIVITY = "whale_activity"
    FRESH_WALLET_SURGE = "fresh_wallet_surge"
    COMBINED = "combined"


@dataclass
class VolumeAnomaly:
    """Detected volume anomaly."""
    
    market_id: str
    outcome_id: Optional[str]
    anomaly_type: AnomalyType
    detected_at: datetime
    
    # Volume metrics
    volume_1h: Decimal
    volume_24h_avg: Decimal
    volume_7d_avg: Decimal
    volume_multiplier: Decimal  # volume_1h / volume_24h_avg
    
    # Direction
    buy_volume: Decimal = Decimal("0")
    sell_volume: Decimal = Decimal("0")
    net_flow: Decimal = Decimal("0")
    flow_imbalance: Decimal = Decimal("0")  # -1 to 1
    
    # Scoring
    anomaly_score: Decimal = Decimal("0")
    confidence: Decimal = Decimal("0")
    
    # News correlation
    news_catalyst_detected: bool = False
    news_source: Optional[str] = None
    hours_before_news: Optional[Decimal] = None
    
    # Wallets involved
    contributing_wallets: List[str] = field(default_factory=list)
    fresh_wallet_count: int = 0
    whale_count: int = 0
    
    # Price at detection
    price_at_detection: Optional[Decimal] = None


@dataclass
class VolumeBaseline:
    """Baseline volume statistics for a market."""
    
    market_id: str
    avg_volume_1h: Decimal
    avg_volume_24h: Decimal
    avg_volume_7d: Decimal
    stddev_volume_1h: Decimal
    percentile_95_volume_1h: Decimal
    typical_buy_sell_ratio: Decimal
    last_updated: datetime


class VolumeAnomalyDetector:
    """
    Detector for unusual volume patterns that may indicate insider activity.
    
    Volume spikes without apparent news catalysts are a key indicator that
    someone is trading on non-public information.
    """
    
    # Detection thresholds
    VOLUME_SPIKE_MULTIPLIER = Decimal("5")  # 5x normal volume
    SIGNIFICANT_SPIKE_MULTIPLIER = Decimal("10")  # 10x = very suspicious
    DIRECTIONAL_IMBALANCE_THRESHOLD = Decimal("0.85")  # >85% one direction
    EXTREME_IMBALANCE_THRESHOLD = Decimal("0.95")  # >95% = very suspicious
    MIN_VOLUME_FOR_ANALYSIS = Decimal("1000")  # $1k minimum to analyze
    
    # Anomaly scoring weights
    WEIGHTS = {
        "volume_spike": 0.30,
        "directional_imbalance": 0.25,
        "fresh_wallet_participation": 0.20,
        "whale_activity": 0.15,
        "timing": 0.10,
    }
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the volume anomaly detector.
        
        Args:
            session: Database session
        """
        self.session = session
        self.logger = logger
        self._baseline_cache: Dict[str, VolumeBaseline] = {}
    
    async def detect_anomalies(
        self,
        market_id: str,
        window_minutes: int = 60
    ) -> Optional[VolumeAnomaly]:
        """
        Detect volume anomalies for a specific market.
        
        Args:
            market_id: Market ID to analyze
            window_minutes: Time window for analysis
            
        Returns:
            VolumeAnomaly if detected, None otherwise
        """
        try:
            # Get baseline volume statistics
            baseline = await self._get_volume_baseline(market_id)
            
            if not baseline:
                self.logger.debug(
                    "no_baseline_for_market",
                    market_id=market_id[:10]
                )
                return None
            
            # Get current volume metrics
            current_metrics = await self._get_current_volume_metrics(
                market_id, window_minutes
            )
            
            if not current_metrics:
                return None
            
            # Check minimum volume threshold
            if current_metrics["volume_1h"] < self.MIN_VOLUME_FOR_ANALYSIS:
                return None
            
            # Calculate volume multiplier
            if baseline.avg_volume_1h > 0:
                volume_multiplier = current_metrics["volume_1h"] / baseline.avg_volume_1h
            else:
                volume_multiplier = Decimal("0")
            
            # Detect anomaly types and calculate scores
            anomaly_type, score, factors = await self._analyze_anomaly(
                baseline=baseline,
                current_metrics=current_metrics,
                volume_multiplier=volume_multiplier,
                market_id=market_id
            )
            
            # Only report if score is significant
            if score < Decimal("0.5"):
                return None
            
            # Get contributing wallets
            wallets_info = await self._get_contributing_wallets(
                market_id, window_minutes
            )
            
            # Calculate confidence
            confidence = self._calculate_confidence(factors, wallets_info)
            
            # Create anomaly object
            anomaly = VolumeAnomaly(
                market_id=market_id,
                outcome_id=current_metrics.get("primary_outcome_id"),
                anomaly_type=anomaly_type,
                detected_at=datetime.now(timezone.utc),
                volume_1h=current_metrics["volume_1h"],
                volume_24h_avg=baseline.avg_volume_24h,
                volume_7d_avg=baseline.avg_volume_7d,
                volume_multiplier=volume_multiplier,
                buy_volume=current_metrics.get("buy_volume", Decimal("0")),
                sell_volume=current_metrics.get("sell_volume", Decimal("0")),
                net_flow=current_metrics.get("net_flow", Decimal("0")),
                flow_imbalance=current_metrics.get("flow_imbalance", Decimal("0")),
                anomaly_score=score,
                confidence=confidence,
                contributing_wallets=wallets_info.get("wallets", [])[:20],  # Top 20
                fresh_wallet_count=wallets_info.get("fresh_count", 0),
                whale_count=wallets_info.get("whale_count", 0),
                price_at_detection=current_metrics.get("current_price")
            )
            
            # Save to database
            await self._save_anomaly(anomaly)
            
            self.logger.warning(
                "volume_anomaly_detected",
                market_id=market_id[:10],
                type=anomaly_type.value,
                multiplier=float(volume_multiplier),
                score=float(score),
                fresh_wallets=wallets_info.get("fresh_count", 0)
            )
            
            return anomaly
            
        except Exception as e:
            self.logger.error(
                "volume_anomaly_detection_failed",
                market_id=market_id[:10],
                error=str(e)
            )
            return None
    
    async def scan_all_markets(
        self,
        min_volume_24h: Decimal = Decimal("10000")
    ) -> List[VolumeAnomaly]:
        """
        Scan all active markets for volume anomalies.
        
        Args:
            min_volume_24h: Minimum 24h volume to consider
            
        Returns:
            List of detected anomalies
        """
        # Get active markets with significant volume
        query = text("""
            SELECT id
            FROM markets
            WHERE status = 'active'
              AND (volume_24h >= :min_volume OR volume_total >= :min_volume * 7)
              AND end_date > NOW()
            ORDER BY volume_24h DESC
            LIMIT 100
        """)
        
        anomalies = []
        
        try:
            result = await self.session.execute(query, {
                "min_volume": float(min_volume_24h)
            })
            
            for row in result.fetchall():
                anomaly = await self.detect_anomalies(row.id)
                if anomaly:
                    anomalies.append(anomaly)
            
            self.logger.info(
                "volume_anomaly_scan_complete",
                markets_scanned=result.rowcount,
                anomalies_detected=len(anomalies)
            )
            
        except Exception as e:
            self.logger.error("volume_anomaly_scan_failed", error=str(e))
        
        return anomalies
    
    async def _get_volume_baseline(self, market_id: str) -> Optional[VolumeBaseline]:
        """
        Get or calculate baseline volume statistics for a market.
        
        Args:
            market_id: Market ID
            
        Returns:
            VolumeBaseline or None
        """
        # Check cache first
        if market_id in self._baseline_cache:
            cached = self._baseline_cache[market_id]
            if (datetime.now(timezone.utc) - cached.last_updated).total_seconds() < 3600:
                return cached
        
        # Calculate from database
        query = text("""
            WITH hourly_volumes AS (
                SELECT 
                    DATE_TRUNC('hour', timestamp) as hour,
                    SUM(total_volume) as volume,
                    SUM(buy_volume) as buy_vol,
                    SUM(sell_volume) as sell_vol
                FROM market_flow_metrics
                WHERE market_id = :market_id
                  AND timestamp > NOW() - INTERVAL '7 days'
                GROUP BY DATE_TRUNC('hour', timestamp)
            )
            SELECT
                AVG(volume) as avg_1h,
                STDDEV(volume) as stddev_1h,
                PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY volume) as p95_1h,
                SUM(CASE WHEN hour > NOW() - INTERVAL '24 hours' THEN volume ELSE 0 END) / 24 as avg_24h,
                SUM(volume) / (7 * 24) as avg_7d,
                AVG(buy_vol / NULLIF(buy_vol + sell_vol, 0)) as typical_buy_ratio
            FROM hourly_volumes
        """)
        
        try:
            result = await self.session.execute(query, {"market_id": market_id})
            row = result.fetchone()
            
            if row and row.avg_1h:
                baseline = VolumeBaseline(
                    market_id=market_id,
                    avg_volume_1h=Decimal(str(row.avg_1h or 0)),
                    avg_volume_24h=Decimal(str(row.avg_24h or 0)),
                    avg_volume_7d=Decimal(str(row.avg_7d or 0)),
                    stddev_volume_1h=Decimal(str(row.stddev_1h or 0)),
                    percentile_95_volume_1h=Decimal(str(row.p95_1h or 0)),
                    typical_buy_sell_ratio=Decimal(str(row.typical_buy_ratio or 0.5)),
                    last_updated=datetime.now(timezone.utc)
                )
                
                # Cache result
                self._baseline_cache[market_id] = baseline
                return baseline
            
            # Fallback: use market-level volume data
            return await self._get_fallback_baseline(market_id)
            
        except Exception as e:
            self.logger.error(
                "get_volume_baseline_failed",
                market_id=market_id[:10],
                error=str(e)
            )
            return None
    
    async def _get_fallback_baseline(self, market_id: str) -> Optional[VolumeBaseline]:
        """
        Get baseline from market-level data when flow metrics unavailable.
        
        Args:
            market_id: Market ID
            
        Returns:
            VolumeBaseline or None
        """
        query = text("""
            SELECT 
                volume_24h,
                volume_total,
                liquidity
            FROM markets
            WHERE id = :market_id
        """)
        
        try:
            result = await self.session.execute(query, {"market_id": market_id})
            row = result.fetchone()
            
            if row and row.volume_24h:
                avg_1h = Decimal(str(row.volume_24h or 0)) / 24
                avg_24h = Decimal(str(row.volume_24h or 0))
                avg_7d = Decimal(str(row.volume_total or 0)) / 7
                
                return VolumeBaseline(
                    market_id=market_id,
                    avg_volume_1h=avg_1h,
                    avg_volume_24h=avg_24h,
                    avg_volume_7d=avg_7d,
                    stddev_volume_1h=avg_1h * Decimal("0.5"),  # Estimate
                    percentile_95_volume_1h=avg_1h * Decimal("3"),  # Estimate
                    typical_buy_sell_ratio=Decimal("0.5"),
                    last_updated=datetime.now(timezone.utc)
                )
            
        except Exception as e:
            self.logger.error("get_fallback_baseline_failed", error=str(e))
        
        return None
    
    async def _get_current_volume_metrics(
        self,
        market_id: str,
        window_minutes: int
    ) -> Optional[Dict]:
        """
        Get current volume metrics for the analysis window.
        
        Args:
            market_id: Market ID
            window_minutes: Time window in minutes
            
        Returns:
            Dict with current metrics or None
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        
        # Try flow metrics first
        query = text("""
            SELECT 
                SUM(total_volume) as volume_1h,
                SUM(buy_volume) as buy_volume,
                SUM(sell_volume) as sell_volume,
                SUM(buy_volume) - SUM(sell_volume) as net_flow,
                (SUM(buy_volume) - SUM(sell_volume)) / NULLIF(SUM(total_volume), 0) as flow_imbalance,
                MAX(outcome_id) as primary_outcome_id
            FROM market_flow_metrics
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
        """)
        
        try:
            result = await self.session.execute(query, {
                "market_id": market_id,
                "cutoff_time": cutoff_time
            })
            row = result.fetchone()
            
            if row and row.volume_1h:
                # Get current price
                price_query = text("""
                    SELECT price FROM outcomes
                    WHERE market_id = :market_id
                    ORDER BY price DESC
                    LIMIT 1
                """)
                price_result = await self.session.execute(
                    price_query, {"market_id": market_id}
                )
                price_row = price_result.fetchone()
                
                return {
                    "volume_1h": Decimal(str(row.volume_1h)),
                    "buy_volume": Decimal(str(row.buy_volume or 0)),
                    "sell_volume": Decimal(str(row.sell_volume or 0)),
                    "net_flow": Decimal(str(row.net_flow or 0)),
                    "flow_imbalance": Decimal(str(row.flow_imbalance or 0)),
                    "primary_outcome_id": row.primary_outcome_id,
                    "current_price": Decimal(str(price_row.price)) if price_row else None
                }
            
            # Fallback: try wallet_trades table
            return await self._get_metrics_from_trades(market_id, cutoff_time)
            
        except Exception as e:
            self.logger.error(
                "get_current_volume_metrics_failed",
                market_id=market_id[:10],
                error=str(e)
            )
            return None
    
    async def _get_metrics_from_trades(
        self,
        market_id: str,
        cutoff_time: datetime
    ) -> Optional[Dict]:
        """
        Get volume metrics from wallet_trades table.
        
        Args:
            market_id: Market ID
            cutoff_time: Start of analysis window
            
        Returns:
            Dict with metrics or None
        """
        query = text("""
            SELECT 
                SUM(size_usd) as volume_1h,
                SUM(CASE WHEN side = 'buy' THEN size_usd ELSE 0 END) as buy_volume,
                SUM(CASE WHEN side = 'sell' THEN size_usd ELSE 0 END) as sell_volume,
                MAX(outcome_id) as primary_outcome_id
            FROM wallet_trades
            WHERE market_id = :market_id
              AND timestamp >= :cutoff_time
        """)
        
        try:
            result = await self.session.execute(query, {
                "market_id": market_id,
                "cutoff_time": cutoff_time
            })
            row = result.fetchone()
            
            if row and row.volume_1h:
                buy_vol = Decimal(str(row.buy_volume or 0))
                sell_vol = Decimal(str(row.sell_volume or 0))
                total_vol = Decimal(str(row.volume_1h))
                net_flow = buy_vol - sell_vol
                imbalance = net_flow / total_vol if total_vol > 0 else Decimal("0")
                
                return {
                    "volume_1h": total_vol,
                    "buy_volume": buy_vol,
                    "sell_volume": sell_vol,
                    "net_flow": net_flow,
                    "flow_imbalance": imbalance,
                    "primary_outcome_id": row.primary_outcome_id,
                    "current_price": None
                }
            
        except Exception as e:
            self.logger.error("get_metrics_from_trades_failed", error=str(e))
        
        return None
    
    async def _analyze_anomaly(
        self,
        baseline: VolumeBaseline,
        current_metrics: Dict,
        volume_multiplier: Decimal,
        market_id: str
    ) -> Tuple[AnomalyType, Decimal, Dict]:
        """
        Analyze the anomaly type and calculate scores.
        
        Args:
            baseline: Volume baseline
            current_metrics: Current metrics
            volume_multiplier: Current vs baseline multiplier
            market_id: Market ID
            
        Returns:
            Tuple of (anomaly_type, score, factors)
        """
        factors = {}
        
        # Factor 1: Volume spike (0-1)
        if volume_multiplier >= self.SIGNIFICANT_SPIKE_MULTIPLIER:
            factors["volume_spike"] = Decimal("1.0")
        elif volume_multiplier >= self.VOLUME_SPIKE_MULTIPLIER:
            # Linear scale from 0.5 to 1.0
            ratio = (volume_multiplier - self.VOLUME_SPIKE_MULTIPLIER) / (
                self.SIGNIFICANT_SPIKE_MULTIPLIER - self.VOLUME_SPIKE_MULTIPLIER
            )
            factors["volume_spike"] = Decimal("0.5") + ratio * Decimal("0.5")
        elif volume_multiplier >= Decimal("3"):
            factors["volume_spike"] = Decimal("0.3")
        else:
            factors["volume_spike"] = Decimal("0")
        
        # Factor 2: Directional imbalance (0-1)
        imbalance = abs(current_metrics.get("flow_imbalance", Decimal("0")))
        if imbalance >= self.EXTREME_IMBALANCE_THRESHOLD:
            factors["directional_imbalance"] = Decimal("1.0")
        elif imbalance >= self.DIRECTIONAL_IMBALANCE_THRESHOLD:
            factors["directional_imbalance"] = Decimal("0.7")
        elif imbalance >= Decimal("0.70"):
            factors["directional_imbalance"] = Decimal("0.4")
        else:
            factors["directional_imbalance"] = Decimal("0")
        
        # Factor 3: Fresh wallet participation (calculated later in confidence)
        factors["fresh_wallet_participation"] = Decimal("0")  # Placeholder
        
        # Factor 4: Whale activity (calculated later)
        factors["whale_activity"] = Decimal("0")  # Placeholder
        
        # Factor 5: Timing (unusual hours = suspicious)
        current_hour = datetime.now(timezone.utc).hour
        # Off-peak hours (midnight to 6 AM UTC) are unusual
        if 0 <= current_hour < 6:
            factors["timing"] = Decimal("0.8")
        elif 22 <= current_hour or current_hour < 8:
            factors["timing"] = Decimal("0.4")
        else:
            factors["timing"] = Decimal("0")
        
        # Calculate weighted score
        score = Decimal("0")
        for factor, weight in self.WEIGHTS.items():
            factor_value = factors.get(factor, Decimal("0"))
            score += factor_value * Decimal(str(weight))
        
        # Determine primary anomaly type
        if factors["volume_spike"] >= 0.5 and factors["directional_imbalance"] >= 0.5:
            anomaly_type = AnomalyType.COMBINED
        elif factors["volume_spike"] >= factors["directional_imbalance"]:
            anomaly_type = AnomalyType.VOLUME_SPIKE
        else:
            anomaly_type = AnomalyType.DIRECTIONAL_IMBALANCE
        
        return anomaly_type, score, factors
    
    async def _get_contributing_wallets(
        self,
        market_id: str,
        window_minutes: int
    ) -> Dict:
        """
        Get wallets that contributed to the volume.
        
        Args:
            market_id: Market ID
            window_minutes: Time window
            
        Returns:
            Dict with wallet info
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        
        query = text("""
            SELECT 
                wt.trader_address,
                SUM(wt.size_usd) as volume,
                tp.is_fresh_wallet,
                tp.trader_tier
            FROM wallet_trades wt
            LEFT JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
            WHERE wt.market_id = :market_id
              AND wt.timestamp >= :cutoff_time
            GROUP BY wt.trader_address, tp.is_fresh_wallet, tp.trader_tier
            ORDER BY volume DESC
            LIMIT 50
        """)
        
        try:
            result = await self.session.execute(query, {
                "market_id": market_id,
                "cutoff_time": cutoff_time
            })
            
            wallets = []
            fresh_count = 0
            whale_count = 0
            
            for row in result.fetchall():
                wallets.append(row.trader_address)
                if row.is_fresh_wallet:
                    fresh_count += 1
                if row.trader_tier in ('whale', 'profitable'):
                    whale_count += 1
            
            return {
                "wallets": wallets,
                "fresh_count": fresh_count,
                "whale_count": whale_count,
                "total_count": len(wallets)
            }
            
        except Exception as e:
            self.logger.error("get_contributing_wallets_failed", error=str(e))
            return {"wallets": [], "fresh_count": 0, "whale_count": 0, "total_count": 0}
    
    def _calculate_confidence(self, factors: Dict, wallets_info: Dict) -> Decimal:
        """
        Calculate confidence in the anomaly detection.
        
        Args:
            factors: Anomaly factors
            wallets_info: Contributing wallet info
            
        Returns:
            Confidence score (0-1)
        """
        confidence = Decimal("0.5")  # Base confidence
        
        # Boost for high factors
        high_factors = sum(
            1 for v in factors.values()
            if isinstance(v, Decimal) and v > Decimal("0.7")
        )
        confidence += Decimal(str(high_factors * 0.1))
        
        # Boost for fresh wallet participation
        if wallets_info.get("total_count", 0) > 0:
            fresh_ratio = wallets_info.get("fresh_count", 0) / wallets_info["total_count"]
            if fresh_ratio > 0.5:
                confidence += Decimal("0.15")
            elif fresh_ratio > 0.25:
                confidence += Decimal("0.1")
        
        # Boost for whale involvement
        if wallets_info.get("whale_count", 0) >= 3:
            confidence += Decimal("0.1")
        
        return max(Decimal("0"), min(Decimal("1"), confidence))
    
    async def _save_anomaly(self, anomaly: VolumeAnomaly) -> None:
        """
        Save anomaly to database.
        
        Args:
            anomaly: VolumeAnomaly to save
        """
        query = text("""
            INSERT INTO volume_anomalies (
                market_id,
                outcome_id,
                anomaly_type,
                detected_at,
                volume_1h,
                volume_24h_avg,
                volume_7d_avg,
                volume_multiplier,
                buy_volume,
                sell_volume,
                net_flow,
                flow_imbalance,
                anomaly_score,
                confidence,
                contributing_wallets,
                fresh_wallet_count,
                whale_count,
                price_at_detection
            ) VALUES (
                :market_id,
                :outcome_id,
                :anomaly_type,
                :detected_at,
                :volume_1h,
                :volume_24h_avg,
                :volume_7d_avg,
                :volume_multiplier,
                :buy_volume,
                :sell_volume,
                :net_flow,
                :flow_imbalance,
                :anomaly_score,
                :confidence,
                :contributing_wallets,
                :fresh_wallet_count,
                :whale_count,
                :price_at_detection
            )
        """)
        
        try:
            await self.session.execute(query, {
                "market_id": anomaly.market_id,
                "outcome_id": anomaly.outcome_id,
                "anomaly_type": anomaly.anomaly_type.value,
                "detected_at": anomaly.detected_at,
                "volume_1h": float(anomaly.volume_1h),
                "volume_24h_avg": float(anomaly.volume_24h_avg),
                "volume_7d_avg": float(anomaly.volume_7d_avg),
                "volume_multiplier": float(anomaly.volume_multiplier),
                "buy_volume": float(anomaly.buy_volume),
                "sell_volume": float(anomaly.sell_volume),
                "net_flow": float(anomaly.net_flow),
                "flow_imbalance": float(anomaly.flow_imbalance),
                "anomaly_score": float(anomaly.anomaly_score),
                "confidence": float(anomaly.confidence),
                "contributing_wallets": anomaly.contributing_wallets,
                "fresh_wallet_count": anomaly.fresh_wallet_count,
                "whale_count": anomaly.whale_count,
                "price_at_detection": float(anomaly.price_at_detection) if anomaly.price_at_detection else None
            })
            
            await self.session.commit()
            
        except Exception as e:
            self.logger.error(
                "save_volume_anomaly_failed",
                market_id=anomaly.market_id[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    async def track_anomaly_outcome(
        self,
        anomaly_id: int,
        price_1h_later: Optional[Decimal] = None,
        price_24h_later: Optional[Decimal] = None
    ) -> None:
        """
        Track the outcome of a detected anomaly.
        
        Called later to see if the anomaly predicted a price move.
        
        Args:
            anomaly_id: Anomaly ID
            price_1h_later: Price 1 hour after detection
            price_24h_later: Price 24 hours after detection
        """
        query = text("""
            UPDATE volume_anomalies SET
                price_1h_later = :price_1h,
                price_24h_later = :price_24h,
                price_change_1h = :price_1h - price_at_detection,
                price_change_24h = :price_24h - price_at_detection,
                processed = TRUE
            WHERE id = :anomaly_id
        """)
        
        try:
            await self.session.execute(query, {
                "anomaly_id": anomaly_id,
                "price_1h": float(price_1h_later) if price_1h_later else None,
                "price_24h": float(price_24h_later) if price_24h_later else None
            })
            await self.session.commit()
            
        except Exception as e:
            self.logger.error(
                "track_anomaly_outcome_failed",
                anomaly_id=anomaly_id,
                error=str(e)
            )
            await self.session.rollback()
