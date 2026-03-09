"""
Enhanced Insider Detection System.

Integrates multiple detection sources to identify potential insider trading:
1. Fresh wallet detection (new wallets + large bets)
2. Volume anomaly detection (unusual market activity)
3. Wallet cluster detection (coordinated trading)
4. Original insider signals (win rate, timing, category)

Includes comprehensive false positive filtering to avoid:
- Known arbitrageurs
- Market makers
- Bots
- Whale followers (copycats)

Target: >80% accuracy on flagged signals (matching Polysights benchmark).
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
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.fresh_wallet_detector import (
    FreshWalletDetector, FreshWalletAlert
)
from polytrader.analytics.factors.volume_anomaly_detector import (
    VolumeAnomalyDetector, VolumeAnomaly
)
from polytrader.analytics.factors.wallet_cluster_detector import (
    WalletClusterDetector, WalletCluster
)
from polytrader.analytics.factors.insider_detector import (
    InsiderDetector, InsiderScore, InsiderSignal
)

logger = get_logger(__name__)


class SignalSource(str, Enum):
    """Sources of insider signals."""
    FRESH_WALLET = "fresh_wallet"
    VOLUME_ANOMALY = "volume_anomaly"
    WALLET_CLUSTER = "wallet_cluster"
    WIN_RATE = "win_rate"
    EARLY_ENTRY = "early_entry"
    CATEGORY_ACCURACY = "category_accuracy"
    PRENEWS_POSITIONING = "prenews_positioning"


class FalsePositiveReason(str, Enum):
    """Reasons for false positive classification."""
    ARBITRAGEUR = "arbitrageur"
    MARKET_MAKER = "market_maker"
    BOT = "bot"
    WHALE_FOLLOWER = "whale_follower"
    LOW_CONFIDENCE = "low_confidence"
    INSUFFICIENT_SIGNALS = "insufficient_signals"


@dataclass
class EnhancedInsiderSignal:
    """
    An enhanced insider signal combining multiple detection sources.
    """
    
    # Source info
    source_type: SignalSource
    source_id: Optional[int] = None  # Reference to source table
    
    # Market info
    market_id: str = ""
    outcome_id: str = ""
    market_question: Optional[str] = None
    
    # Signal details
    direction: str = "BUY"  # BUY or SELL
    strength: Decimal = Decimal("0")  # 0-1
    confidence: Decimal = Decimal("0")  # 0-1
    expected_edge: Optional[Decimal] = None
    
    # Component scores
    fresh_wallet_score: Optional[Decimal] = None
    cluster_score: Optional[Decimal] = None
    volume_anomaly_score: Optional[Decimal] = None
    timing_score: Optional[Decimal] = None
    category_accuracy_score: Optional[Decimal] = None
    
    # Risk assessment
    false_positive_probability: Decimal = Decimal("0.15")  # Default ~15% FP rate
    liquidity_risk: Decimal = Decimal("0")
    
    # Position sizing
    suggested_position_pct: Optional[Decimal] = None
    suggested_position_usd: Optional[Decimal] = None
    max_position_usd: Optional[Decimal] = None
    
    # Entry/exit parameters
    entry_price_target: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    stop_loss_price: Optional[Decimal] = None
    time_horizon_hours: int = 72
    
    # Timestamps
    generated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None


@dataclass
class InsiderAnalysisResult:
    """Complete insider analysis result for a trader or market."""
    
    # Identity
    trader_address: Optional[str] = None
    market_id: Optional[str] = None
    
    # Overall assessment
    is_insider_suspected: bool = False
    overall_score: Decimal = Decimal("0")
    overall_confidence: Decimal = Decimal("0")
    
    # Component signals
    fresh_wallet_alert: Optional[FreshWalletAlert] = None
    volume_anomaly: Optional[VolumeAnomaly] = None
    cluster_membership: Optional[WalletCluster] = None
    traditional_score: Optional[InsiderScore] = None
    
    # Generated trading signal
    trading_signal: Optional[EnhancedInsiderSignal] = None
    
    # False positive assessment
    is_false_positive: bool = False
    false_positive_reason: Optional[FalsePositiveReason] = None
    false_positive_evidence: Dict = field(default_factory=dict)
    
    # Timestamps
    analyzed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class EnhancedInsiderDetector:
    """
    Orchestrates all insider detection components and generates unified signals.
    
    Multi-factor scoring model:
    - Fresh wallet + large bet: 35% weight
    - Pre-news timing: 25% weight
    - Category accuracy: 15% weight
    - Cluster membership: 15% weight
    - Volume anomaly: 10% weight
    
    False positive filters:
    - Arbitrage filter: High trade frequency, small edges
    - Bot filter: Trade intervals < 1 second
    - Whale follower filter: Trades follow known whales by < 1 hour
    - Market maker filter: Liquidity on both sides
    """
    
    # Scoring weights (from plan)
    WEIGHTS = {
        "fresh_wallet": 0.35,
        "prenews_timing": 0.25,
        "category_accuracy": 0.15,
        "cluster_membership": 0.15,
        "volume_anomaly": 0.10,
    }
    
    # Thresholds
    MIN_SCORE_FOR_SIGNAL = Decimal("0.5")
    MIN_CONFIDENCE_FOR_SIGNAL = Decimal("0.4")
    MIN_SIGNALS_REQUIRED = 2  # Need at least 2 independent signals
    
    # False positive thresholds
    BOT_TRADE_INTERVAL_SECONDS = 1  # < 1 second between trades = bot
    ARBITRAGEUR_EDGE_THRESHOLD = Decimal("0.02")  # < 2% edge = likely arb
    WHALE_FOLLOW_WINDOW_MINUTES = 60  # Following within 1 hour = copycat
    
    def __init__(
        self,
        session: AsyncSession,
        data_client: Optional[DataClient] = None
    ):
        """
        Initialize the enhanced insider detector.
        
        Args:
            session: Database session
            data_client: Polymarket Data API client
        """
        self.session = session
        self.data_client = data_client or DataClient()
        self.logger = logger
        
        # Initialize component detectors
        self.fresh_wallet_detector = FreshWalletDetector(session, data_client)
        self.volume_anomaly_detector = VolumeAnomalyDetector(session)
        self.cluster_detector = WalletClusterDetector(session)
        self.traditional_detector = InsiderDetector(session, data_client)
    
    async def analyze_trade(
        self,
        trader_address: str,
        market_id: str,
        outcome_id: str,
        trade_size_usd: Decimal,
        trade_price: Decimal,
        trade_timestamp: datetime,
        side: str = "buy",
        market_category: Optional[str] = None
    ) -> InsiderAnalysisResult:
        """
        Analyze a trade for insider activity using all detection methods.

        This is the main entry point for real-time analysis.

        Args:
            trader_address: Wallet address
            market_id: Market ID
            outcome_id: Outcome ID
            trade_size_usd: Trade size in USD
            trade_price: Trade price
            trade_timestamp: When the trade occurred
            side: 'buy' or 'sell'
            market_category: Optional market category for category-aware detection.
                           Passed through to sub-detectors for category-specific
                           accuracy analysis and threshold adjustment.

        Returns:
            InsiderAnalysisResult with complete analysis
        """
        result = InsiderAnalysisResult(
            trader_address=trader_address,
            market_id=market_id
        )
        
        try:
            # Step 1: Record the trade
            await self.fresh_wallet_detector.record_trade(
                trader_address=trader_address,
                market_id=market_id,
                outcome_id=outcome_id,
                side=side,
                size_usd=trade_size_usd,
                quantity=None,
                price=trade_price,
                timestamp=trade_timestamp
            )
            
            # Step 2: Check for false positives FIRST (early rejection)
            fp_result = await self._check_false_positive(trader_address)
            if fp_result[0]:
                result.is_false_positive = True
                result.false_positive_reason = fp_result[1]
                result.false_positive_evidence = fp_result[2]
                self.logger.debug(
                    "false_positive_detected",
                    address=trader_address[:10],
                    reason=fp_result[1].value if fp_result[1] else "unknown"
                )
                return result
            
            # Step 3: Run all detectors in parallel
            fresh_wallet_alert = await self.fresh_wallet_detector.analyze_trade(
                trader_address=trader_address,
                market_id=market_id,
                outcome_id=outcome_id,
                trade_size_usd=trade_size_usd,
                trade_price=trade_price,
                trade_timestamp=trade_timestamp,
                side=side
            )
            result.fresh_wallet_alert = fresh_wallet_alert
            
            # Check for volume anomalies in the market
            volume_anomaly = await self.volume_anomaly_detector.detect_anomalies(
                market_id=market_id
            )
            result.volume_anomaly = volume_anomaly
            
            # Check cluster membership
            clusters = await self.cluster_detector.check_wallet_for_clusters(
                trader_address
            )
            if clusters:
                # Use the highest-confidence cluster
                result.cluster_membership = max(clusters, key=lambda c: c.confidence)
            
            # Run traditional analysis
            traditional_score = await self.traditional_detector.analyze_trader_for_insider_signals(
                trader_address, market_category=market_category
            )
            result.traditional_score = traditional_score
            
            # Step 4: Calculate combined score
            combined_score, component_scores = self._calculate_combined_score(
                fresh_wallet_alert=fresh_wallet_alert,
                volume_anomaly=volume_anomaly,
                cluster=result.cluster_membership,
                traditional_score=traditional_score
            )
            
            result.overall_score = combined_score
            result.overall_confidence = self._calculate_combined_confidence(
                fresh_wallet_alert=fresh_wallet_alert,
                volume_anomaly=volume_anomaly,
                cluster=result.cluster_membership,
                traditional_score=traditional_score
            )
            
            # Step 5: Determine if insider suspected
            signal_count = sum([
                1 if fresh_wallet_alert else 0,
                1 if volume_anomaly and volume_anomaly.anomaly_score > Decimal("0.5") else 0,
                1 if result.cluster_membership and result.cluster_membership.is_insider_cluster else 0,
                1 if traditional_score and traditional_score.insider_score > 0.5 else 0
            ])
            
            result.is_insider_suspected = (
                combined_score >= self.MIN_SCORE_FOR_SIGNAL and
                result.overall_confidence >= self.MIN_CONFIDENCE_FOR_SIGNAL and
                signal_count >= self.MIN_SIGNALS_REQUIRED
            )
            
            # Step 6: Generate trading signal if insider suspected
            if result.is_insider_suspected:
                result.trading_signal = await self._generate_trading_signal(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    side=side,
                    trade_price=trade_price,
                    component_scores=component_scores,
                    overall_score=combined_score,
                    overall_confidence=result.overall_confidence
                )
                
                # Save the signal
                if result.trading_signal:
                    await self._save_trading_signal(result.trading_signal)
            
            self.logger.info(
                "insider_analysis_complete",
                address=trader_address[:10],
                market_id=market_id[:10],
                score=float(combined_score),
                suspected=result.is_insider_suspected,
                signal_count=signal_count
            )
            
        except Exception as e:
            self.logger.error(
                "insider_analysis_failed",
                address=trader_address[:10],
                error=str(e)
            )
        
        return result
    
    async def analyze_market(
        self,
        market_id: str,
        market_category: Optional[str] = None
    ) -> List[InsiderAnalysisResult]:
        """
        Analyze a market for insider activity across all recent traders.

        Args:
            market_id: Market to analyze
            market_category: Optional market category for category-aware detection

        Returns:
            List of InsiderAnalysisResult for each suspicious trader
        """
        # Get recent traders in this market
        query = text("""
            SELECT DISTINCT trader_address
            FROM wallet_trades
            WHERE market_id = :market_id
              AND timestamp > NOW() - INTERVAL '24 hours'
              AND is_large_trade = TRUE
        """)
        
        results = []
        
        try:
            result = await self.session.execute(query, {"market_id": market_id})
            
            for row in result.fetchall():
                # Get most recent trade for this trader
                trade_query = text("""
                    SELECT *
                    FROM wallet_trades
                    WHERE trader_address = :address
                      AND market_id = :market_id
                    ORDER BY timestamp DESC
                    LIMIT 1
                """)
                
                trade_result = await self.session.execute(trade_query, {
                    "address": row.trader_address,
                    "market_id": market_id
                })
                trade = trade_result.fetchone()
                
                if trade:
                    analysis = await self.analyze_trade(
                        trader_address=trade.trader_address,
                        market_id=trade.market_id,
                        outcome_id=trade.outcome_id,
                        trade_size_usd=Decimal(str(trade.size_usd)),
                        trade_price=Decimal(str(trade.price)),
                        trade_timestamp=trade.timestamp,
                        side=trade.side,
                        market_category=market_category,
                    )
                    
                    if analysis.is_insider_suspected:
                        results.append(analysis)
            
            self.logger.info(
                "market_analysis_complete",
                market_id=market_id[:10],
                traders_analyzed=result.rowcount,
                suspects_found=len(results)
            )
            
        except Exception as e:
            self.logger.error("market_analysis_failed", error=str(e))
        
        return results
    
    async def _check_false_positive(
        self,
        trader_address: str
    ) -> Tuple[bool, Optional[FalsePositiveReason], Dict]:
        """
        Check if a trader is likely a false positive.
        
        Args:
            trader_address: Wallet address
            
        Returns:
            Tuple of (is_false_positive, reason, evidence)
        """
        evidence = {}
        
        # Check trader profile for flags
        profile_query = text("""
            SELECT 
                is_suspected_bot,
                is_suspected_arbitrageur,
                is_market_maker,
                trade_frequency_per_day,
                avg_position_size,
                win_rate
            FROM trader_profiles
            WHERE trader_id = :address
        """)
        
        try:
            result = await self.session.execute(profile_query, {"address": trader_address})
            profile = result.fetchone()
            
            if profile:
                # Check for bot
                if profile.is_suspected_bot:
                    evidence["flag"] = "is_suspected_bot"
                    return (True, FalsePositiveReason.BOT, evidence)
                
                # Check for arbitrageur
                if profile.is_suspected_arbitrageur:
                    evidence["flag"] = "is_suspected_arbitrageur"
                    return (True, FalsePositiveReason.ARBITRAGEUR, evidence)
                
                # Check for market maker
                if profile.is_market_maker:
                    evidence["flag"] = "is_market_maker"
                    return (True, FalsePositiveReason.MARKET_MAKER, evidence)
            
            # Check trade timing patterns for bot detection
            timing_query = text("""
                SELECT 
                    MIN(EXTRACT(EPOCH FROM (
                        timestamp - LAG(timestamp) OVER (ORDER BY timestamp)
                    ))) as min_interval_seconds
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL '24 hours'
            """)
            
            timing_result = await self.session.execute(timing_query, {"address": trader_address})
            timing = timing_result.fetchone()
            
            if timing and timing.min_interval_seconds:
                if timing.min_interval_seconds < self.BOT_TRADE_INTERVAL_SECONDS:
                    evidence["min_interval_seconds"] = timing.min_interval_seconds
                    
                    # Update profile
                    await self._mark_as_bot(trader_address)
                    
                    return (True, FalsePositiveReason.BOT, evidence)
            
            # Check if following whales (copycat detection)
            whale_follow_check = await self._check_whale_following(trader_address)
            if whale_follow_check[0]:
                evidence.update(whale_follow_check[1])
                return (True, FalsePositiveReason.WHALE_FOLLOWER, evidence)
            
        except Exception as e:
            self.logger.error("false_positive_check_failed", error=str(e))
        
        return (False, None, evidence)
    
    async def _check_whale_following(
        self,
        trader_address: str
    ) -> Tuple[bool, Dict]:
        """
        Check if trader is just following known whales.
        
        Args:
            trader_address: Wallet address
            
        Returns:
            Tuple of (is_whale_follower, evidence)
        """
        query = text("""
            WITH trader_trades AS (
                SELECT market_id, outcome_id, side, timestamp
                FROM wallet_trades
                WHERE trader_address = :address
                  AND timestamp > NOW() - INTERVAL '7 days'
            ),
            whale_trades AS (
                SELECT market_id, outcome_id, side, timestamp, trader_address
                FROM wallet_trades wt
                JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
                WHERE tp.trader_tier = 'whale'
                  AND wt.timestamp > NOW() - INTERVAL '7 days'
            ),
            follows AS (
                SELECT 
                    tt.market_id,
                    tt.timestamp as trader_time,
                    wht.timestamp as whale_time,
                    EXTRACT(EPOCH FROM (tt.timestamp - wht.timestamp)) / 60 as minutes_after_whale
                FROM trader_trades tt
                JOIN whale_trades wht ON 
                    tt.market_id = wht.market_id
                    AND tt.outcome_id = wht.outcome_id
                    AND tt.side = wht.side
                    AND tt.timestamp > wht.timestamp
                    AND tt.timestamp < wht.timestamp + INTERVAL ':window minutes'
            )
            SELECT 
                COUNT(*) as follow_count,
                (SELECT COUNT(*) FROM trader_trades) as total_trades,
                AVG(minutes_after_whale) as avg_follow_delay
            FROM follows
        """.replace(':window', str(self.WHALE_FOLLOW_WINDOW_MINUTES)))
        
        try:
            result = await self.session.execute(query, {"address": trader_address})
            row = result.fetchone()
            
            if row and row.total_trades and row.total_trades > 0:
                follow_ratio = row.follow_count / row.total_trades
                
                # If >50% of trades follow whales within the window, likely a copycat
                if follow_ratio > 0.5:
                    return (True, {
                        "follow_count": row.follow_count,
                        "total_trades": row.total_trades,
                        "follow_ratio": float(follow_ratio),
                        "avg_follow_delay_minutes": float(row.avg_follow_delay or 0)
                    })
            
        except Exception as e:
            self.logger.error("whale_follow_check_failed", error=str(e))
        
        return (False, {})
    
    async def _mark_as_bot(self, trader_address: str) -> None:
        """Mark a trader as a suspected bot."""
        query = text("""
            UPDATE trader_profiles
            SET is_suspected_bot = TRUE, updated_at = NOW()
            WHERE trader_id = :address
        """)
        
        try:
            await self.session.execute(query, {"address": trader_address})
            await self.session.commit()
        except (RuntimeError, AttributeError):
            # Session may be in an invalid state
            try:
                await self.session.rollback()
            except (RuntimeError, AttributeError):
                pass  # Session may already be closed
    
    def _calculate_combined_score(
        self,
        fresh_wallet_alert: Optional[FreshWalletAlert],
        volume_anomaly: Optional[VolumeAnomaly],
        cluster: Optional[WalletCluster],
        traditional_score: Optional[InsiderScore]
    ) -> Tuple[Decimal, Dict]:
        """
        Calculate combined insider score from all components.
        
        Args:
            fresh_wallet_alert: Fresh wallet alert if any
            volume_anomaly: Volume anomaly if any
            cluster: Cluster membership if any
            traditional_score: Traditional insider score if any
            
        Returns:
            Tuple of (combined_score, component_scores)
        """
        component_scores = {}
        
        # Fresh wallet component (35%)
        if fresh_wallet_alert:
            component_scores["fresh_wallet"] = fresh_wallet_alert.suspicion_score
        else:
            component_scores["fresh_wallet"] = Decimal("0")
        
        # Pre-news timing (25%) - from traditional score
        if traditional_score:
            prenews_signal = next(
                (s for s in traditional_score.signals if s.signal_type == 'prenews_positioning'),
                None
            )
            early_signal = next(
                (s for s in traditional_score.signals if s.signal_type == 'early_entry'),
                None
            )
            
            if prenews_signal:
                component_scores["prenews_timing"] = Decimal(str(prenews_signal.value))
            elif early_signal:
                component_scores["prenews_timing"] = Decimal(str(early_signal.value))
            else:
                component_scores["prenews_timing"] = Decimal("0")
        else:
            component_scores["prenews_timing"] = Decimal("0")
        
        # Category accuracy (15%) - from traditional score
        if traditional_score:
            category_signal = next(
                (s for s in traditional_score.signals if s.signal_type == 'category_specialist'),
                None
            )
            component_scores["category_accuracy"] = (
                Decimal(str(category_signal.value)) if category_signal else Decimal("0")
            )
        else:
            component_scores["category_accuracy"] = Decimal("0")
        
        # Cluster membership (15%)
        if cluster and cluster.is_insider_cluster:
            component_scores["cluster_membership"] = cluster.insider_score
        elif cluster:
            component_scores["cluster_membership"] = cluster.confidence * Decimal("0.5")
        else:
            component_scores["cluster_membership"] = Decimal("0")
        
        # Volume anomaly (10%)
        if volume_anomaly:
            component_scores["volume_anomaly"] = volume_anomaly.anomaly_score
        else:
            component_scores["volume_anomaly"] = Decimal("0")
        
        # Calculate weighted sum
        combined = Decimal("0")
        for component, weight in self.WEIGHTS.items():
            combined += component_scores.get(component, Decimal("0")) * Decimal(str(weight))
        
        return combined, component_scores
    
    def _calculate_combined_confidence(
        self,
        fresh_wallet_alert: Optional[FreshWalletAlert],
        volume_anomaly: Optional[VolumeAnomaly],
        cluster: Optional[WalletCluster],
        traditional_score: Optional[InsiderScore]
    ) -> Decimal:
        """
        Calculate combined confidence from all components.
        
        Args:
            fresh_wallet_alert: Fresh wallet alert if any
            volume_anomaly: Volume anomaly if any
            cluster: Cluster membership if any
            traditional_score: Traditional insider score if any
            
        Returns:
            Combined confidence (0-1)
        """
        confidences = []
        
        if fresh_wallet_alert:
            confidences.append(fresh_wallet_alert.confidence)
        if volume_anomaly:
            confidences.append(volume_anomaly.confidence)
        if cluster:
            confidences.append(cluster.confidence)
        if traditional_score:
            confidences.append(Decimal(str(traditional_score.confidence)))
        
        if not confidences:
            return Decimal("0")
        
        # Use average confidence, but boost for multiple signals
        avg_confidence = sum(confidences) / len(confidences)
        signal_boost = Decimal(str(min(len(confidences) * 0.1, 0.3)))
        
        return min(avg_confidence + signal_boost, Decimal("1.0"))
    
    async def _generate_trading_signal(
        self,
        market_id: str,
        outcome_id: str,
        side: str,
        trade_price: Decimal,
        component_scores: Dict,
        overall_score: Decimal,
        overall_confidence: Decimal
    ) -> Optional[EnhancedInsiderSignal]:
        """
        Generate a trading signal from the analysis.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            side: Trade side
            trade_price: Current price
            component_scores: Component scores
            overall_score: Overall score
            overall_confidence: Overall confidence
            
        Returns:
            EnhancedInsiderSignal or None
        """
        # Get market info
        market_query = text("""
            SELECT question, liquidity, end_date
            FROM markets
            WHERE id = :market_id
        """)
        
        try:
            result = await self.session.execute(market_query, {"market_id": market_id})
            market = result.fetchone()
            
            if not market:
                return None
            
            # Calculate expected edge
            # Based on ~85% accuracy target, adjust for false positive probability
            base_edge = Decimal("0.10")  # 10% base edge
            fp_probability = Decimal("0.15")  # 15% FP rate
            expected_edge = base_edge * (1 - fp_probability)
            
            # Calculate position sizing (conservative: 1-2% of portfolio)
            base_position_pct = Decimal("0.01")  # 1% base
            position_pct = base_position_pct * (overall_score + overall_confidence) / 2
            position_pct = min(position_pct, Decimal("0.05"))  # Cap at 5%
            
            # Calculate entry/exit prices
            direction = "BUY" if side == "buy" else "SELL"
            
            if direction == "BUY":
                entry_price = trade_price
                take_profit = min(trade_price + Decimal("0.15"), Decimal("0.95"))
                stop_loss = max(trade_price - Decimal("0.10"), Decimal("0.05"))
            else:
                entry_price = trade_price
                take_profit = max(trade_price - Decimal("0.15"), Decimal("0.05"))
                stop_loss = min(trade_price + Decimal("0.10"), Decimal("0.95"))
            
            # Calculate time horizon based on market end date
            if market.end_date:
                hours_to_end = (market.end_date - datetime.now(timezone.utc)).total_seconds() / 3600
                time_horizon = min(int(hours_to_end * 0.5), 72)  # Half time to resolution, max 72h
            else:
                time_horizon = 72
            
            # Determine primary source
            max_score = max(component_scores.values())
            primary_source = next(
                (k for k, v in component_scores.items() if v == max_score),
                "fresh_wallet"
            )
            source_type_map = {
                "fresh_wallet": SignalSource.FRESH_WALLET,
                "prenews_timing": SignalSource.PRENEWS_POSITIONING,
                "category_accuracy": SignalSource.CATEGORY_ACCURACY,
                "cluster_membership": SignalSource.WALLET_CLUSTER,
                "volume_anomaly": SignalSource.VOLUME_ANOMALY
            }
            
            return EnhancedInsiderSignal(
                source_type=source_type_map.get(primary_source, SignalSource.FRESH_WALLET),
                market_id=market_id,
                outcome_id=outcome_id,
                market_question=market.question,
                direction=direction,
                strength=overall_score,
                confidence=overall_confidence,
                expected_edge=expected_edge,
                fresh_wallet_score=component_scores.get("fresh_wallet"),
                cluster_score=component_scores.get("cluster_membership"),
                volume_anomaly_score=component_scores.get("volume_anomaly"),
                timing_score=component_scores.get("prenews_timing"),
                category_accuracy_score=component_scores.get("category_accuracy"),
                false_positive_probability=fp_probability,
                liquidity_risk=Decimal("0.1") if market.liquidity and market.liquidity < 50000 else Decimal("0.05"),
                suggested_position_pct=position_pct,
                entry_price_target=entry_price,
                take_profit_price=take_profit,
                stop_loss_price=stop_loss,
                time_horizon_hours=time_horizon,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=time_horizon)
            )
            
        except Exception as e:
            self.logger.error("generate_trading_signal_failed", error=str(e))
            return None
    
    async def _save_trading_signal(self, signal: EnhancedInsiderSignal) -> None:
        """
        Save trading signal to database.
        
        Args:
            signal: Signal to save
        """
        query = text("""
            INSERT INTO insider_trading_signals (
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
                status,
                generated_at,
                expires_at
            ) VALUES (
                :source_type,
                :market_id,
                :outcome_id,
                :market_question,
                :direction,
                :strength,
                :confidence,
                :expected_edge,
                :fresh_wallet_score,
                :cluster_score,
                :volume_anomaly_score,
                :timing_score,
                :category_accuracy_score,
                :false_positive_probability,
                :liquidity_risk,
                :suggested_position_pct,
                :entry_price_target,
                :take_profit_price,
                :stop_loss_price,
                :time_horizon_hours,
                'active',
                :generated_at,
                :expires_at
            )
        """)
        
        try:
            await self.session.execute(query, {
                "source_type": signal.source_type.value,
                "market_id": signal.market_id,
                "outcome_id": signal.outcome_id,
                "market_question": signal.market_question,
                "direction": signal.direction,
                "strength": float(signal.strength),
                "confidence": float(signal.confidence),
                "expected_edge": float(signal.expected_edge) if signal.expected_edge else None,
                "fresh_wallet_score": float(signal.fresh_wallet_score) if signal.fresh_wallet_score else None,
                "cluster_score": float(signal.cluster_score) if signal.cluster_score else None,
                "volume_anomaly_score": float(signal.volume_anomaly_score) if signal.volume_anomaly_score else None,
                "timing_score": float(signal.timing_score) if signal.timing_score else None,
                "category_accuracy_score": float(signal.category_accuracy_score) if signal.category_accuracy_score else None,
                "false_positive_probability": float(signal.false_positive_probability),
                "liquidity_risk": float(signal.liquidity_risk),
                "suggested_position_pct": float(signal.suggested_position_pct) if signal.suggested_position_pct else None,
                "entry_price_target": float(signal.entry_price_target) if signal.entry_price_target else None,
                "take_profit_price": float(signal.take_profit_price) if signal.take_profit_price else None,
                "stop_loss_price": float(signal.stop_loss_price) if signal.stop_loss_price else None,
                "time_horizon_hours": signal.time_horizon_hours,
                "generated_at": signal.generated_at,
                "expires_at": signal.expires_at
            })
            
            await self.session.commit()
            
            self.logger.info(
                "insider_signal_saved",
                market_id=signal.market_id[:10],
                direction=signal.direction,
                strength=float(signal.strength)
            )
            
        except Exception as e:
            self.logger.error(
                "save_insider_signal_failed",
                market_id=signal.market_id[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    async def get_active_signals(self) -> List[EnhancedInsiderSignal]:
        """
        Get all active insider trading signals.
        
        Returns:
            List of active signals
        """
        query = text("""
            SELECT *
            FROM insider_trading_signals
            WHERE status = 'active'
              AND (expires_at IS NULL OR expires_at > NOW())
            ORDER BY strength DESC, confidence DESC
        """)
        
        signals = []
        
        try:
            result = await self.session.execute(query)
            
            for row in result.fetchall():
                signals.append(EnhancedInsiderSignal(
                    source_type=SignalSource(row.source_type),
                    source_id=row.id,
                    market_id=row.market_id,
                    outcome_id=row.outcome_id,
                    market_question=row.market_question,
                    direction=row.direction,
                    strength=Decimal(str(row.strength)),
                    confidence=Decimal(str(row.confidence)),
                    expected_edge=Decimal(str(row.expected_edge)) if row.expected_edge else None,
                    fresh_wallet_score=Decimal(str(row.fresh_wallet_score)) if row.fresh_wallet_score else None,
                    cluster_score=Decimal(str(row.cluster_score)) if row.cluster_score else None,
                    volume_anomaly_score=Decimal(str(row.volume_anomaly_score)) if row.volume_anomaly_score else None,
                    timing_score=Decimal(str(row.timing_score)) if row.timing_score else None,
                    category_accuracy_score=Decimal(str(row.category_accuracy_score)) if row.category_accuracy_score else None,
                    false_positive_probability=Decimal(str(row.false_positive_probability)),
                    liquidity_risk=Decimal(str(row.liquidity_risk)),
                    suggested_position_pct=Decimal(str(row.suggested_position_pct)) if row.suggested_position_pct else None,
                    entry_price_target=Decimal(str(row.entry_price_target)) if row.entry_price_target else None,
                    take_profit_price=Decimal(str(row.take_profit_price)) if row.take_profit_price else None,
                    stop_loss_price=Decimal(str(row.stop_loss_price)) if row.stop_loss_price else None,
                    time_horizon_hours=row.time_horizon_hours,
                    generated_at=row.generated_at,
                    expires_at=row.expires_at
                ))
            
        except Exception as e:
            self.logger.error("get_active_signals_failed", error=str(e))
        
        return signals
