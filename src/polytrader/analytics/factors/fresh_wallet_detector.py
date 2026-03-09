"""
Fresh Wallet Detector.

Detects suspicious trading activity from new/fresh wallets, which is a primary
indicator of potential insider trading. Fresh wallets making large, well-timed
bets often indicate access to non-public information.

Detection Criteria:
1. Wallet age < 7 days (from first on-chain activity)
2. First bet > $5,000 (configurable threshold)
3. Entry into niche/low-volume markets
4. Position size > 20% of market liquidity
5. High conviction (concentrated in single outcome)

This is the primary signal used by tools like Polysights (~85% accuracy).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from enum import Enum

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.category_thresholds import InsiderThresholds, get_thresholds
from polytrader.core.logging import get_logger
from polytrader.data.polymarket.data_client import DataClient

logger = get_logger(__name__)


class AlertType(str, Enum):
    """Types of fresh wallet alerts."""
    FRESH_LARGE_BET = "fresh_large_bet"
    NICHE_MARKET_ENTRY = "niche_market_entry"
    HIGH_CONVICTION = "high_conviction"
    LIQUIDITY_DOMINANT = "liquidity_dominant"
    SUSPICIOUS_TIMING = "suspicious_timing"


@dataclass
class FreshWalletAlert:
    """Alert for suspicious fresh wallet activity."""
    
    trader_address: str
    market_id: str
    outcome_id: Optional[str]
    alert_type: AlertType
    trade_size_usd: Decimal
    trade_price: Optional[Decimal]
    wallet_age_hours: Decimal
    
    # Context
    market_question: Optional[str] = None
    market_category: Optional[str] = None
    market_volume_24h: Optional[Decimal] = None
    position_pct_of_liquidity: Optional[Decimal] = None
    
    # Scoring
    suspicion_score: Decimal = Decimal("0")
    confidence: Decimal = Decimal("0")
    contributing_factors: Dict = field(default_factory=dict)
    
    # Timing
    trade_timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    market_resolution_date: Optional[datetime] = None


@dataclass
class WalletProfile:
    """Profile of a wallet for fresh wallet detection."""
    
    address: str
    first_seen_timestamp: Optional[datetime] = None
    wallet_age_hours: Optional[Decimal] = None
    is_fresh: bool = False
    
    # Trading history
    total_trades: int = 0
    total_volume_usd: Decimal = Decimal("0")
    largest_trade_usd: Decimal = Decimal("0")
    markets_traded: int = 0
    
    # Classification
    is_suspected_bot: bool = False
    is_suspected_arbitrageur: bool = False
    is_market_maker: bool = False
    
    # Funding
    funding_source_address: Optional[str] = None


class FreshWalletDetector:
    """
    Detector for suspicious fresh wallet trading activity.
    
    Primary detection signal: Fresh wallet + Large bet = Potential insider
    
    This mirrors the approach used by Polysights Insider Finder which
    achieves ~85% accuracy on flagged trades.
    """
    
    # Configurable thresholds
    FRESH_WALLET_AGE_HOURS = 168  # 7 days
    # UPDATED: Lowered from $5000 to catch distributed trades
    LARGE_TRADE_THRESHOLD_USD = Decimal("2500")
    MODERATE_TRADE_THRESHOLD_USD = Decimal("1000")  # NEW: For cumulative tracking
    VERY_LARGE_TRADE_THRESHOLD_USD = Decimal("15000")  # Lowered from $25k
    NICHE_MARKET_VOLUME_THRESHOLD = Decimal("75000")  # $75k daily volume = niche (lowered)
    LIQUIDITY_DOMINANCE_THRESHOLD = Decimal("0.15")  # >15% of liquidity (lowered from 20%)
    HIGH_CONVICTION_THRESHOLD = Decimal("0.75")  # >75% in single market (lowered from 80%)
    # NEW: Cumulative tracking thresholds
    CUMULATIVE_VOLUME_THRESHOLD_USD = Decimal("10000")  # Flag if total > $10k
    CUMULATIVE_TRADE_COUNT = 5  # Flag if 5+ trades from fresh wallet

    # Scoring weights - adjusted for better detection
    WEIGHTS = {
        "fresh_wallet": 0.25,
        "large_bet": 0.20,  # Slightly reduced
        "niche_market": 0.15,
        "liquidity_dominance": 0.15,
        "first_trade_timing": 0.10,
        "high_conviction": 0.10,
        "cumulative_activity": 0.05,  # NEW: For distributed trade patterns
    }
    
    def __init__(
        self,
        session: AsyncSession,
        data_client: Optional[DataClient] = None
    ):
        """
        Initialize the fresh wallet detector.
        
        Args:
            session: Database session
            data_client: Polymarket Data API client
        """
        self.session = session
        self.data_client = data_client or DataClient()
        self.logger = logger
    
    async def analyze_trade(
        self,
        trader_address: str,
        market_id: str,
        outcome_id: str,
        trade_size_usd: Decimal,
        trade_price: Decimal,
        trade_timestamp: datetime,
        side: str = "buy"
    ) -> Optional[FreshWalletAlert]:
        """
        Analyze a trade for fresh wallet insider signals.
        
        This is the main entry point called when a new trade is detected.
        
        Args:
            trader_address: Wallet address
            market_id: Market ID
            outcome_id: Outcome ID
            trade_size_usd: Trade size in USD
            trade_price: Trade price
            trade_timestamp: When the trade occurred
            side: 'buy' or 'sell'
            
        Returns:
            FreshWalletAlert if suspicious activity detected, None otherwise
        """
        try:
            # Get wallet profile
            wallet = await self._get_or_create_wallet_profile(trader_address)

            # Quick rejection: Not a fresh wallet
            if not wallet.is_fresh:
                self.logger.debug(
                    "wallet_not_fresh",
                    address=trader_address[:10],
                    age_hours=wallet.wallet_age_hours
                )
                return None

            # Get market context (need category for threshold resolution)
            market_context = await self._get_market_context(market_id)

            # Resolve category-specific thresholds
            market_category = market_context.get("category")
            thresholds = get_thresholds(market_category)

            # Quick rejection: Trade too small (category-specific)
            large_trade_threshold = Decimal(str(thresholds.large_position_usd))
            if trade_size_usd < large_trade_threshold:
                return None

            # Calculate suspicion score
            score, factors = await self._calculate_suspicion_score(
                wallet=wallet,
                trade_size_usd=trade_size_usd,
                market_context=market_context,
                trade_timestamp=trade_timestamp,
                is_first_trade=wallet.total_trades <= 1,
                thresholds=thresholds,
            )
            
            # Only alert if score is significant
            if score < Decimal("0.5"):
                self.logger.debug(
                    "suspicion_score_too_low",
                    address=trader_address[:10],
                    score=float(score)
                )
                return None
            
            # Determine alert type
            alert_type = self._determine_alert_type(factors)
            
            # Calculate confidence
            confidence = self._calculate_confidence(wallet, factors)
            
            # Create alert
            alert = FreshWalletAlert(
                trader_address=trader_address,
                market_id=market_id,
                outcome_id=outcome_id,
                alert_type=alert_type,
                trade_size_usd=trade_size_usd,
                trade_price=trade_price,
                wallet_age_hours=wallet.wallet_age_hours or Decimal("0"),
                market_question=market_context.get("question"),
                market_category=market_context.get("category"),
                market_volume_24h=market_context.get("volume_24h"),
                position_pct_of_liquidity=factors.get("liquidity_pct"),
                suspicion_score=score,
                confidence=confidence,
                contributing_factors=factors,
                trade_timestamp=trade_timestamp,
                market_resolution_date=market_context.get("end_date")
            )
            
            # Save alert to database
            await self._save_alert(alert)
            
            self.logger.warning(
                "fresh_wallet_alert_generated",
                address=trader_address[:10],
                market_id=market_id[:10],
                size_usd=float(trade_size_usd),
                score=float(score),
                alert_type=alert_type.value
            )
            
            return alert
            
        except Exception as e:
            self.logger.error(
                "fresh_wallet_analysis_failed",
                address=trader_address[:10],
                error=str(e)
            )
            return None
    
    async def scan_recent_trades(
        self,
        lookback_minutes: int = 60
    ) -> List[FreshWalletAlert]:
        """
        Scan recent trades for fresh wallet activity.
        
        This can be run periodically to catch trades that weren't
        analyzed in real-time.
        
        Args:
            lookback_minutes: How far back to scan
            
        Returns:
            List of generated alerts
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=lookback_minutes)
        
        # Query recent large trades from fresh wallets
        query = text("""
            SELECT 
                wt.trader_address,
                wt.market_id,
                wt.outcome_id,
                wt.size_usd,
                wt.price,
                wt.timestamp,
                wt.side,
                tp.wallet_age_hours,
                tp.first_seen_timestamp
            FROM wallet_trades wt
            JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
            WHERE wt.timestamp >= :cutoff_time
              AND wt.size_usd >= :threshold
              AND tp.is_fresh_wallet = TRUE
              AND NOT EXISTS (
                  -- Skip if already alerted
                  SELECT 1 FROM fresh_wallet_alerts fwa
                  WHERE fwa.trader_address = wt.trader_address
                    AND fwa.market_id = wt.market_id
                    AND fwa.trade_timestamp = wt.timestamp
              )
            ORDER BY wt.timestamp DESC
        """)
        
        alerts = []
        
        try:
            # Use the minimum large_position across all categories so the SQL
            # pre-filter doesn't exclude trades that a specific category would
            # consider large.  Per-trade category thresholds are applied in
            # analyze_trade().
            min_threshold = min(
                get_thresholds(cat).large_position_usd
                for cat in (
                    "politics", "sports", "crypto", "entertainment",
                    "business", "science", "weather", "health", None,
                )
            )
            result = await self.session.execute(query, {
                "cutoff_time": cutoff_time,
                "threshold": float(min_threshold),
            })
            
            for row in result.fetchall():
                alert = await self.analyze_trade(
                    trader_address=row.trader_address,
                    market_id=row.market_id,
                    outcome_id=row.outcome_id,
                    trade_size_usd=Decimal(str(row.size_usd)),
                    trade_price=Decimal(str(row.price)) if row.price else Decimal("0"),
                    trade_timestamp=row.timestamp,
                    side=row.side or "buy"
                )
                
                if alert:
                    alerts.append(alert)
            
            self.logger.info(
                "fresh_wallet_scan_complete",
                lookback_minutes=lookback_minutes,
                alerts_generated=len(alerts)
            )
            
        except Exception as e:
            self.logger.error("fresh_wallet_scan_failed", error=str(e))
        
        return alerts
    
    async def _get_or_create_wallet_profile(
        self,
        address: str
    ) -> WalletProfile:
        """
        Get or create wallet profile for analysis.
        
        Args:
            address: Wallet address
            
        Returns:
            WalletProfile with current data
        """
        # Check database first
        query = text("""
            SELECT 
                trader_id,
                first_seen_timestamp,
                wallet_age_hours,
                is_fresh_wallet,
                total_trades,
                total_volume_traded,
                largest_single_trade,
                is_suspected_bot,
                is_suspected_arbitrageur,
                is_market_maker,
                funding_source_address
            FROM trader_profiles
            WHERE trader_id = :address
        """)
        
        try:
            result = await self.session.execute(query, {"address": address})
            row = result.fetchone()
            
            if row:
                # Calculate markets traded
                markets_query = text("""
                    SELECT COUNT(DISTINCT market_id) 
                    FROM wallet_trades 
                    WHERE trader_address = :address
                """)
                markets_result = await self.session.execute(
                    markets_query, {"address": address}
                )
                markets_traded = markets_result.scalar() or 0
                
                return WalletProfile(
                    address=address,
                    first_seen_timestamp=row.first_seen_timestamp,
                    wallet_age_hours=Decimal(str(row.wallet_age_hours)) if row.wallet_age_hours else None,
                    is_fresh=row.is_fresh_wallet or False,
                    total_trades=row.total_trades or 0,
                    total_volume_usd=Decimal(str(row.total_volume_traded or 0)),
                    largest_trade_usd=Decimal(str(row.largest_single_trade or 0)),
                    markets_traded=markets_traded,
                    is_suspected_bot=row.is_suspected_bot or False,
                    is_suspected_arbitrageur=row.is_suspected_arbitrageur or False,
                    is_market_maker=row.is_market_maker or False,
                    funding_source_address=row.funding_source_address
                )
            
            # Wallet not in database - check API and create profile
            return await self._create_new_wallet_profile(address)
            
        except Exception as e:
            self.logger.error(
                "get_wallet_profile_failed",
                address=address[:10],
                error=str(e)
            )
            # Return minimal profile with fresh assumption
            return WalletProfile(
                address=address,
                first_seen_timestamp=datetime.now(timezone.utc),
                wallet_age_hours=Decimal("0"),
                is_fresh=True
            )
    
    async def _create_new_wallet_profile(self, address: str) -> WalletProfile:
        """
        Create a new wallet profile for a previously unseen wallet.
        
        Args:
            address: Wallet address
            
        Returns:
            New WalletProfile
        """
        now = datetime.now(timezone.utc)
        
        # Try to get positions from API to check if wallet has history
        try:
            positions = self.data_client.get_user_positions(
                user=address,
                limit=100
            )
            
            if positions:
                # Wallet has existing positions - not brand new
                # Estimate first seen based on earliest position
                total_pnl = sum(p.get('cashPnl', 0) for p in positions)
                total_volume = sum(p.get('totalBought', 0) for p in positions)
                
                # Conservative estimate: active for at least a few days
                estimated_age_hours = Decimal("72")  # 3 days
                is_fresh = estimated_age_hours < self.FRESH_WALLET_AGE_HOURS
            else:
                # No positions = brand new wallet
                estimated_age_hours = Decimal("0")
                is_fresh = True
                total_volume = 0
                
        except (httpx.HTTPError, KeyError, ValueError) as e:
            # API error - assume fresh
            logger.debug(
                "wallet_positions_fetch_failed",
                address=address[:10],
                error=str(e)
            )
            estimated_age_hours = Decimal("0")
            is_fresh = True
            total_volume = 0
        
        # Insert into database
        insert_query = text("""
            INSERT INTO trader_profiles (
                trader_id,
                first_seen_timestamp,
                wallet_age_hours,
                is_fresh_wallet,
                total_trades,
                total_volume_traded,
                created_at,
                updated_at
            ) VALUES (
                :trader_id,
                :first_seen,
                :age_hours,
                :is_fresh,
                0,
                :volume,
                NOW(),
                NOW()
            )
            ON CONFLICT (trader_id) DO UPDATE SET
                first_seen_timestamp = COALESCE(trader_profiles.first_seen_timestamp, EXCLUDED.first_seen_timestamp),
                updated_at = NOW()
        """)
        
        try:
            await self.session.execute(insert_query, {
                "trader_id": address,
                "first_seen": now - timedelta(hours=float(estimated_age_hours)),
                "age_hours": float(estimated_age_hours),
                "is_fresh": is_fresh,
                "volume": float(total_volume)
            })
            await self.session.commit()
        except Exception as e:
            self.logger.error("create_wallet_profile_failed", error=str(e))
            await self.session.rollback()
        
        return WalletProfile(
            address=address,
            first_seen_timestamp=now - timedelta(hours=float(estimated_age_hours)),
            wallet_age_hours=estimated_age_hours,
            is_fresh=is_fresh,
            total_volume_usd=Decimal(str(total_volume))
        )
    
    async def _get_market_context(self, market_id: str) -> Dict:
        """
        Get market context for analysis.
        
        Args:
            market_id: Market ID
            
        Returns:
            Dict with market context data
        """
        query = text("""
            SELECT 
                m.id,
                m.question,
                m.category,
                m.volume_24h,
                m.liquidity,
                m.end_date,
                m.status,
                (
                    SELECT SUM(total_volume)
                    FROM market_flow_metrics mfm
                    WHERE mfm.market_id = m.id
                      AND mfm.timestamp > NOW() - INTERVAL '24 hours'
                ) as recent_volume
            FROM markets m
            WHERE m.id = :market_id
        """)
        
        try:
            result = await self.session.execute(query, {"market_id": market_id})
            row = result.fetchone()
            
            if row:
                return {
                    "market_id": row.id,
                    "question": row.question,
                    "category": row.category,
                    "volume_24h": Decimal(str(row.volume_24h or 0)),
                    "liquidity": Decimal(str(row.liquidity or 0)),
                    "end_date": row.end_date,
                    "status": row.status,
                    "recent_volume": Decimal(str(row.recent_volume or 0))
                }
            
        except Exception as e:
            self.logger.error("get_market_context_failed", error=str(e))
        
        return {}
    
    async def _calculate_suspicion_score(
        self,
        wallet: WalletProfile,
        trade_size_usd: Decimal,
        market_context: Dict,
        trade_timestamp: datetime,
        is_first_trade: bool,
        thresholds: Optional[InsiderThresholds] = None,
    ) -> Tuple[Decimal, Dict]:
        """
        Calculate suspicion score for the trade.

        Args:
            wallet: Wallet profile
            trade_size_usd: Trade size
            market_context: Market context
            trade_timestamp: Trade timestamp
            is_first_trade: Whether this is wallet's first trade
            thresholds: Category-specific thresholds (uses defaults if None)

        Returns:
            Tuple of (score, contributing_factors)
        """
        t = thresholds or get_thresholds()
        large_threshold = Decimal(str(t.large_position_usd))
        very_large_threshold = Decimal(str(t.very_large_position_usd))
        niche_volume = t.niche_market_volume_usd

        factors = {}

        # Factor 1: Fresh wallet (0-1)
        wallet_age = wallet.wallet_age_hours or Decimal("0")
        if wallet_age < 24:  # < 1 day
            factors["fresh_wallet"] = Decimal("1.0")
        elif wallet_age < 72:  # < 3 days
            factors["fresh_wallet"] = Decimal("0.8")
        elif wallet_age < 168:  # < 7 days
            factors["fresh_wallet"] = Decimal("0.6")
        else:
            factors["fresh_wallet"] = Decimal("0.0")

        # Factor 2: Large bet (0-1) — category-specific thresholds
        if trade_size_usd >= very_large_threshold:
            factors["large_bet"] = Decimal("1.0")
        elif trade_size_usd >= large_threshold * 2:
            factors["large_bet"] = Decimal("0.8")
        elif trade_size_usd >= large_threshold:
            factors["large_bet"] = Decimal("0.5")
        else:
            factors["large_bet"] = Decimal("0.0")

        # Factor 3: Niche market (0-1) — category-specific threshold
        market_volume = market_context.get("volume_24h", Decimal("0"))
        if market_volume and market_volume < niche_volume / 2:
            factors["niche_market"] = Decimal("1.0")
        elif market_volume and market_volume < niche_volume:
            factors["niche_market"] = Decimal("0.7")
        else:
            factors["niche_market"] = Decimal("0.3")
        
        # Factor 4: Liquidity dominance (0-1)
        liquidity = market_context.get("liquidity", Decimal("0"))
        if liquidity and liquidity > 0:
            liquidity_pct = trade_size_usd / liquidity
            factors["liquidity_pct"] = liquidity_pct
            
            if liquidity_pct >= Decimal("0.50"):
                factors["liquidity_dominance"] = Decimal("1.0")
            elif liquidity_pct >= Decimal("0.20"):
                factors["liquidity_dominance"] = Decimal("0.7")
            elif liquidity_pct >= Decimal("0.10"):
                factors["liquidity_dominance"] = Decimal("0.4")
            else:
                factors["liquidity_dominance"] = Decimal("0.1")
        else:
            factors["liquidity_dominance"] = Decimal("0.5")  # Unknown liquidity
        
        # Factor 5: First trade timing (0-1)
        if is_first_trade:
            factors["first_trade_timing"] = Decimal("1.0")
        elif wallet.total_trades <= 3:
            factors["first_trade_timing"] = Decimal("0.7")
        else:
            factors["first_trade_timing"] = Decimal("0.2")
        
        # Factor 6: High conviction (0-1)
        # If this trade is a large portion of their total volume
        if wallet.total_volume_usd and wallet.total_volume_usd > 0:
            conviction_pct = trade_size_usd / (wallet.total_volume_usd + trade_size_usd)
            if conviction_pct >= Decimal("0.80"):
                factors["high_conviction"] = Decimal("1.0")
            elif conviction_pct >= Decimal("0.50"):
                factors["high_conviction"] = Decimal("0.6")
            else:
                factors["high_conviction"] = Decimal("0.3")
        else:
            # First trade = high conviction by default
            factors["high_conviction"] = Decimal("1.0")
        
        # Calculate weighted score
        score = Decimal("0")
        for factor, weight in self.WEIGHTS.items():
            factor_value = factors.get(factor, Decimal("0"))
            score += factor_value * Decimal(str(weight))
        
        return score, factors
    
    def _determine_alert_type(self, factors: Dict) -> AlertType:
        """
        Determine the primary alert type based on factors.
        
        Args:
            factors: Contributing factors
            
        Returns:
            AlertType
        """
        # Find the dominant factor
        factor_scores = [
            (AlertType.FRESH_LARGE_BET, factors.get("fresh_wallet", 0) * factors.get("large_bet", 0)),
            (AlertType.NICHE_MARKET_ENTRY, factors.get("niche_market", 0)),
            (AlertType.HIGH_CONVICTION, factors.get("high_conviction", 0)),
            (AlertType.LIQUIDITY_DOMINANT, factors.get("liquidity_dominance", 0)),
        ]
        
        # Default to fresh_large_bet if that combo is strong
        if factors.get("fresh_wallet", 0) > 0.5 and factors.get("large_bet", 0) > 0.5:
            return AlertType.FRESH_LARGE_BET
        
        # Otherwise return highest factor
        factor_scores.sort(key=lambda x: x[1], reverse=True)
        return factor_scores[0][0]
    
    def _calculate_confidence(self, wallet: WalletProfile, factors: Dict) -> Decimal:
        """
        Calculate confidence in the alert.
        
        Higher confidence when:
        - Multiple factors are high
        - Wallet has very few trades (clearer signal)
        - No signs of being a bot/arb/MM
        
        Args:
            wallet: Wallet profile
            factors: Contributing factors
            
        Returns:
            Confidence score (0-1)
        """
        confidence = Decimal("0.5")  # Base confidence
        
        # Boost for multiple high factors
        high_factors = sum(1 for v in factors.values() if isinstance(v, Decimal) and v > Decimal("0.7"))
        confidence += Decimal(str(high_factors * 0.1))
        
        # Boost for very fresh wallet
        if wallet.wallet_age_hours and wallet.wallet_age_hours < 24:
            confidence += Decimal("0.1")
        
        # Penalty for suspected bots/arbs/MMs
        if wallet.is_suspected_bot:
            confidence -= Decimal("0.3")
        if wallet.is_suspected_arbitrageur:
            confidence -= Decimal("0.2")
        if wallet.is_market_maker:
            confidence -= Decimal("0.2")
        
        # Ensure bounds
        return max(Decimal("0"), min(Decimal("1"), confidence))
    
    async def _save_alert(self, alert: FreshWalletAlert) -> None:
        """
        Save alert to database.
        
        Args:
            alert: Alert to save
        """
        query = text("""
            INSERT INTO fresh_wallet_alerts (
                trader_address,
                market_id,
                outcome_id,
                alert_type,
                trade_size_usd,
                trade_price,
                wallet_age_hours,
                market_question,
                market_category,
                market_volume_24h,
                position_pct_of_liquidity,
                suspicion_score,
                confidence,
                contributing_factors,
                trade_timestamp,
                market_resolution_date
            ) VALUES (
                :trader_address,
                :market_id,
                :outcome_id,
                :alert_type,
                :trade_size_usd,
                :trade_price,
                :wallet_age_hours,
                :market_question,
                :market_category,
                :market_volume_24h,
                :position_pct_of_liquidity,
                :suspicion_score,
                :confidence,
                CAST(:contributing_factors AS jsonb),
                :trade_timestamp,
                :market_resolution_date
            )
        """)
        
        try:
            # Convert factors to JSON-serializable format
            factors_json = {
                k: float(v) if isinstance(v, Decimal) else v
                for k, v in alert.contributing_factors.items()
            }
            
            # Cap position_pct_of_liquidity: (5,4) max 9.9999; migration 077 widens to (10,4)
            pos_pct = None
            if alert.position_pct_of_liquidity is not None:
                v = float(alert.position_pct_of_liquidity)
                pos_pct = max(0.0, min(9.9999, v))
            await self.session.execute(query, {
                "trader_address": alert.trader_address,
                "market_id": alert.market_id,
                "outcome_id": alert.outcome_id,
                "alert_type": alert.alert_type.value,
                "trade_size_usd": float(alert.trade_size_usd),
                "trade_price": float(alert.trade_price) if alert.trade_price else None,
                "wallet_age_hours": float(alert.wallet_age_hours),
                "market_question": alert.market_question,
                "market_category": alert.market_category,
                "market_volume_24h": float(alert.market_volume_24h) if alert.market_volume_24h else None,
                "position_pct_of_liquidity": pos_pct,
                "suspicion_score": float(alert.suspicion_score),
                "confidence": float(alert.confidence),
                "contributing_factors": str(factors_json).replace("'", '"'),
                "trade_timestamp": alert.trade_timestamp,
                "market_resolution_date": alert.market_resolution_date
            })
            
            await self.session.commit()
            
        except Exception as e:
            self.logger.error(
                "save_fresh_wallet_alert_failed",
                address=alert.trader_address[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    async def record_trade(
        self,
        trader_address: str,
        market_id: str,
        outcome_id: str,
        side: str,
        size_usd: Decimal,
        quantity: Optional[Decimal],
        price: Decimal,
        timestamp: datetime,
        source: str = "websocket"
    ) -> bool:
        """
        Record a trade in the wallet_trades table.
        
        This should be called for every trade observed.
        
        Args:
            trader_address: Wallet address
            market_id: Market ID
            outcome_id: Outcome ID
            side: 'buy' or 'sell'
            size_usd: Trade size in USD
            quantity: Number of shares
            price: Trade price
            timestamp: Trade timestamp
            source: Data source
            
        Returns:
            True if this is a fresh wallet trade that should be analyzed
        """
        # Check if this is first trade for wallet
        first_trade_query = text("""
            SELECT COUNT(*) FROM wallet_trades
            WHERE trader_address = :address
        """)
        
        # Check if first trade in this market
        first_market_query = text("""
            SELECT COUNT(*) FROM wallet_trades
            WHERE trader_address = :address AND market_id = :market_id
        """)
        
        try:
            first_result = await self.session.execute(
                first_trade_query, {"address": trader_address}
            )
            is_first_trade = first_result.scalar() == 0
            
            market_result = await self.session.execute(
                first_market_query, 
                {"address": trader_address, "market_id": market_id}
            )
            is_first_market_trade = market_result.scalar() == 0
            
            # Get market context for liquidity
            market_context = await self._get_market_context(market_id)
            liquidity = market_context.get("liquidity", Decimal("0"))
            volume_24h = market_context.get("volume_24h", Decimal("0"))
            liquidity_pct = (size_usd / liquidity) if liquidity and liquidity > 0 else None
            
            # Insert trade
            insert_query = text("""
                INSERT INTO wallet_trades (
                    trader_address,
                    market_id,
                    outcome_id,
                    side,
                    size_usd,
                    quantity,
                    price,
                    timestamp,
                    is_first_trade,
                    is_first_market_trade,
                    is_large_trade,
                    market_volume_24h,
                    market_liquidity,
                    position_pct_of_liquidity,
                    source
                ) VALUES (
                    :address,
                    :market_id,
                    :outcome_id,
                    :side,
                    :size_usd,
                    :quantity,
                    :price,
                    :timestamp,
                    :is_first_trade,
                    :is_first_market_trade,
                    :is_large_trade,
                    :volume_24h,
                    :liquidity,
                    :liquidity_pct,
                    :source
                )
            """)
            
            await self.session.execute(insert_query, {
                "address": trader_address,
                "market_id": market_id,
                "outcome_id": outcome_id,
                "side": side,
                "size_usd": float(size_usd),
                "quantity": float(quantity) if quantity else None,
                "price": float(price),
                "timestamp": timestamp,
                "is_first_trade": is_first_trade,
                "is_first_market_trade": is_first_market_trade,
                "is_large_trade": size_usd >= self.LARGE_TRADE_THRESHOLD_USD,
                "volume_24h": float(volume_24h) if volume_24h else None,
                "liquidity": float(liquidity) if liquidity else None,
                "liquidity_pct": float(liquidity_pct) if liquidity_pct else None,
                "source": source
            })
            
            # Update trader profile
            await self._update_trader_profile_on_trade(
                trader_address, size_usd, is_first_trade
            )
            
            await self.session.commit()
            
            # Return True if this should be analyzed (first trade + large)
            return is_first_trade and size_usd >= self.LARGE_TRADE_THRESHOLD_USD
            
        except Exception as e:
            self.logger.error(
                "record_trade_failed",
                address=trader_address[:10],
                error=str(e)
            )
            await self.session.rollback()
            return False
    
    async def _update_trader_profile_on_trade(
        self,
        address: str,
        trade_size_usd: Decimal,
        is_first_trade: bool
    ) -> None:
        """
        Update trader profile after a trade.
        
        Args:
            address: Wallet address
            trade_size_usd: Trade size
            is_first_trade: Whether this is first trade
        """
        if is_first_trade:
            # Create new profile
            query = text("""
                INSERT INTO trader_profiles (
                    trader_id,
                    first_seen_timestamp,
                    wallet_age_hours,
                    is_fresh_wallet,
                    total_trades,
                    total_volume_traded,
                    largest_single_trade,
                    created_at,
                    updated_at
                ) VALUES (
                    :address,
                    NOW(),
                    0,
                    TRUE,
                    1,
                    :volume,
                    :volume,
                    NOW(),
                    NOW()
                )
                ON CONFLICT (trader_id) DO UPDATE SET
                    total_trades = trader_profiles.total_trades + 1,
                    total_volume_traded = trader_profiles.total_volume_traded + :volume,
                    largest_single_trade = GREATEST(
                        trader_profiles.largest_single_trade, :volume
                    ),
                    updated_at = NOW()
            """)
        else:
            # Update existing profile
            query = text("""
                UPDATE trader_profiles SET
                    total_trades = total_trades + 1,
                    total_volume_traded = total_volume_traded + :volume,
                    largest_single_trade = GREATEST(largest_single_trade, :volume),
                    updated_at = NOW()
                WHERE trader_id = :address
            """)
        
        try:
            await self.session.execute(query, {
                "address": address,
                "volume": float(trade_size_usd)
            })
        except Exception as e:
            self.logger.error(
                "update_trader_profile_failed",
                address=address[:10],
                error=str(e)
            )
