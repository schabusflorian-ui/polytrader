"""
Fresh Wallet Alert System.

Generates and manages alerts for suspicious fresh wallet activity.
Integrates with the NewTraderDetector to automatically flag:
- New wallets making large first trades
- Fresh wallets with unusually high win rates
- Coordinated fresh wallet activity (potential clusters)

Usage:
    alerter = FreshWalletAlerter(session)
    
    # Process a newly discovered trader
    alert = await alerter.evaluate_new_trader(candidate)
    
    if alert:
        print(f"ALERT: {alert.alert_type} - Score: {alert.suspicion_score}")
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional, List, Dict, Any, TYPE_CHECKING

from cachetools import TTLCache

if TYPE_CHECKING:
    from polytrader.data.storage.database import Database

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FreshWalletAlert:
    """An alert for suspicious fresh wallet activity."""
    
    # Identification
    trader_address: str
    market_id: Optional[str]
    outcome_id: Optional[str]
    
    # Alert details
    alert_type: str  # 'fresh_large_bet', 'niche_market_entry', 'high_conviction', 'cluster_member'
    trade_size_usd: Decimal
    trade_price: Optional[float]
    trade_side: Optional[str]  # "BUY" or "SELL" — actual side from on-chain data
    wallet_age_hours: Optional[float]
    
    # Context
    market_question: Optional[str]
    market_category: Optional[str]
    market_volume_24h: Optional[Decimal]
    position_pct_of_liquidity: Optional[float]
    
    # Scoring
    suspicion_score: float  # 0-1
    confidence: float  # 0-1
    contributing_factors: List[str]
    
    # Timestamps
    trade_timestamp: datetime
    created_at: datetime


class FreshWalletAlerter:
    """
    System for generating and managing fresh wallet alerts.
    
    Evaluates new traders and generates alerts based on:
    1. Trade size relative to wallet age
    2. Market selection (niche vs mainstream)
    3. Conviction level (position size vs portfolio)
    4. Timing patterns
    
    Thresholds (calibrated from insider_signal_diagnostic study 2026-03-10):
        Large trade: > $2,000 (minimum for alert — raised from $500)
        Very large trade: > $10,000 (high conviction)
        Fresh wallet: < 336 hours (14 days)
        Very fresh wallet: < 72 hours (3 days)
    """

    # Thresholds — raised from $500/$2K based on diagnostic study showing
    # $500-$1K alerts are pure noise (52.1% win rate, n=673)
    LARGE_TRADE_USD = Decimal("2000")  # Minimum to generate alert
    VERY_LARGE_TRADE_USD = Decimal("10000")  # High conviction
    FRESH_WALLET_HOURS = 336  # 14 days - catch patient insiders
    VERY_FRESH_WALLET_HOURS = 72  # 3 days
    
    # Alert score weights
    WEIGHTS = {
        "trade_size": 0.30,
        "wallet_age": 0.25,
        "market_liquidity": 0.20,
        "category_specialty": 0.15,
        "timing": 0.10,
    }

    # Class-level cache for market info lookups
    # Shared across instances, 5-minute TTL, 1000 entries max
    _market_info_cache: TTLCache = TTLCache(maxsize=1000, ttl=300)
    
    def __init__(
        self,
        session: AsyncSession,
        broadcast_alerts: bool = True,
        database: Any = None,  # Database object for session-per-operation
    ):
        """
        Initialize the alerter.

        Args:
            session: Database session (for reads)
            broadcast_alerts: If True, broadcast alerts via WebSocket
            database: Database object for creating isolated write sessions
        """
        self.session = session
        self.broadcast_alerts = broadcast_alerts
        self._database = database

        # Stats
        self.stats = {
            "traders_evaluated": 0,
            "alerts_generated": 0,
            "high_priority_alerts": 0,
        }

        self.logger = logger
    
    async def evaluate_new_trader(
        self,
        address: str,
        first_trade_size: Decimal,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        trade_price: Optional[float] = None,
        trade_side: Optional[str] = None,
        trade_timestamp: Optional[datetime] = None,
        cached_wallet_age_hours: Optional[float] = None,
    ) -> Optional[FreshWalletAlert]:
        """
        Evaluate a newly discovered trader for suspicious activity.

        Args:
            address: Trader wallet address
            first_trade_size: Size of first trade in USD
            market_id: Market ID (token ID)
            outcome_id: Outcome ID
            trade_price: Trade price
            trade_side: Actual trade side ("BUY" or "SELL") from on-chain data
            trade_timestamp: When the trade occurred
            cached_wallet_age_hours: Pre-cached wallet age (avoids API call)

        Returns:
            FreshWalletAlert if suspicious, None otherwise
        """
        self.stats["traders_evaluated"] += 1
        trade_timestamp = trade_timestamp or datetime.now(timezone.utc)

        # Skip if trade is too small
        if first_trade_size < self.LARGE_TRADE_USD:
            return None

        # Calculate suspicion factors
        factors = []
        scores = {}

        # 1. Trade size factor
        trade_size_score = self._calculate_trade_size_score(first_trade_size)
        scores["trade_size"] = trade_size_score
        if first_trade_size >= self.VERY_LARGE_TRADE_USD:
            factors.append(f"Very large first trade: ${float(first_trade_size):,.0f}")
        else:
            factors.append(f"Large first trade: ${float(first_trade_size):,.0f}")

        # 2. Wallet age factor - use cached age if available
        # Phase 3: Wallet age caching - DB lookup instead of API call (~500ms saved)
        if cached_wallet_age_hours is not None:
            wallet_age_hours = cached_wallet_age_hours
            # Scale wallet age score: fresher = higher suspicion
            if wallet_age_hours < 24:  # < 1 day
                wallet_age_score = 1.0
                factors.append("Brand new wallet (first trade detected)")
            elif wallet_age_hours < 72:  # < 3 days
                wallet_age_score = 0.9
                factors.append(f"Very fresh wallet ({wallet_age_hours:.0f}h old)")
            elif wallet_age_hours < 168:  # < 7 days
                wallet_age_score = 0.7
                factors.append(f"Fresh wallet ({wallet_age_hours:.0f}h old)")
            elif wallet_age_hours < 336:  # < 14 days
                wallet_age_score = 0.5
                factors.append(f"Recent wallet ({wallet_age_hours:.0f}h old)")
            else:
                wallet_age_score = 0.3  # Established wallet, less suspicious
                factors.append(f"Established wallet ({wallet_age_hours / 24:.0f}d old)")
        else:
            # No cached age - assume fresh (conservative: alert more)
            wallet_age_hours = 0.0
            wallet_age_score = 1.0
            factors.append("Brand new wallet (first trade detected)")
        scores["wallet_age"] = wallet_age_score
        
        # 3. Market liquidity factor (if market info available)
        liquidity_score = 0.5  # Default
        market_volume_24h = None
        position_pct = None
        
        if market_id:
            market_info = await self._get_market_info(market_id)
            if market_info:
                liquidity_score = self._calculate_liquidity_score(
                    first_trade_size, 
                    market_info.get("volume_24h"),
                    market_info.get("liquidity")
                )
                market_volume_24h = market_info.get("volume_24h")
                
                if market_info.get("liquidity"):
                    position_pct = float(first_trade_size) / float(market_info["liquidity"])
                    if position_pct > 0.05:  # >5% of liquidity
                        factors.append(f"Large position: {position_pct:.1%} of market liquidity")
        
        scores["market_liquidity"] = liquidity_score
        
        # 4. Category specialty factor (would need historical data)
        # For new traders, we can't assess this yet
        scores["category_specialty"] = 0.5  # Neutral
        
        # 5. Timing factor (is this near market close?)
        timing_score = await self._calculate_timing_score(market_id, trade_timestamp)
        scores["timing"] = timing_score
        if timing_score > 0.7:
            factors.append("Trade near market resolution")
        
        # Calculate overall suspicion score
        suspicion_score = sum(
            scores[factor] * weight 
            for factor, weight in self.WEIGHTS.items()
        )
        
        # Confidence scales with suspicion score — higher suspicion = lower false positive probability
        # Base: 0.5 (no market context), boosted by market_id presence and score quality
        if market_id:
            confidence = min(0.90, 0.55 + suspicion_score * 0.40)
        else:
            confidence = min(0.75, 0.40 + suspicion_score * 0.35)
        
        # Determine alert type
        if first_trade_size >= self.VERY_LARGE_TRADE_USD:
            alert_type = "high_conviction"
        elif position_pct and position_pct > 0.10:
            alert_type = "niche_market_entry"
        else:
            alert_type = "fresh_large_bet"
        
        # Get market context
        market_question = None
        market_category = None
        if market_id:
            market_info = await self._get_market_info(market_id)
            if market_info:
                market_question = market_info.get("question")
                market_category = market_info.get("category")
        
        # Create alert
        alert = FreshWalletAlert(
            trader_address=address,
            market_id=market_id,
            outcome_id=outcome_id,
            alert_type=alert_type,
            trade_size_usd=first_trade_size,
            trade_price=trade_price,
            trade_side=trade_side.upper() if trade_side else None,
            wallet_age_hours=wallet_age_hours,
            market_question=market_question,
            market_category=market_category,
            market_volume_24h=market_volume_24h,
            position_pct_of_liquidity=position_pct,
            suspicion_score=suspicion_score,
            confidence=confidence,
            contributing_factors=factors,
            trade_timestamp=trade_timestamp,
            created_at=datetime.now(timezone.utc),
        )
        
        # Save to database
        await self._save_alert(alert)
        
        # Broadcast via WebSocket if enabled
        if self.broadcast_alerts:
            await self._broadcast_alert(alert)
        
        self.stats["alerts_generated"] += 1
        if suspicion_score > 0.7:
            self.stats["high_priority_alerts"] += 1
        
        self.logger.info(
            "fresh_wallet_alert_generated",
            address=address[:10] + "...",
            alert_type=alert_type,
            suspicion_score=f"{suspicion_score:.2f}",
            trade_size=float(first_trade_size),
        )
        
        return alert
    
    def _calculate_trade_size_score(self, trade_size: Decimal) -> float:
        """Calculate score based on trade size."""
        if trade_size >= self.VERY_LARGE_TRADE_USD * 2:
            return 1.0  # $50k+
        elif trade_size >= self.VERY_LARGE_TRADE_USD:
            return 0.85  # $25k-$50k
        elif trade_size >= self.LARGE_TRADE_USD * 2:
            return 0.7  # $10k-$25k
        elif trade_size >= self.LARGE_TRADE_USD:
            return 0.5  # $5k-$10k
        else:
            return 0.3  # < $5k
    
    def _calculate_liquidity_score(
        self,
        trade_size: Decimal,
        volume_24h: Optional[Decimal],
        liquidity: Optional[Decimal],
    ) -> float:
        """Calculate score based on trade size relative to market."""
        if not liquidity or liquidity == 0:
            return 0.5  # Unknown
        
        # Position as % of liquidity
        position_pct = float(trade_size) / float(liquidity)
        
        if position_pct > 0.20:
            return 1.0  # >20% of liquidity - very suspicious
        elif position_pct > 0.10:
            return 0.8  # >10%
        elif position_pct > 0.05:
            return 0.6  # >5%
        else:
            return 0.4  # <5%
    
    async def _calculate_timing_score(
        self,
        market_id: Optional[str],
        trade_timestamp: datetime,
    ) -> float:
        """Calculate score based on timing relative to market resolution."""
        if not market_id:
            return 0.5  # Unknown
        
        market_info = await self._get_market_info(market_id)
        if not market_info or not market_info.get("end_date"):
            return 0.5
        
        end_date = market_info["end_date"]
        time_to_resolution = end_date - trade_timestamp
        
        hours_to_resolution = time_to_resolution.total_seconds() / 3600
        
        if hours_to_resolution < 0:
            return 0.3  # After resolution (shouldn't happen)
        elif hours_to_resolution < 24:
            return 0.9  # Within 24 hours
        elif hours_to_resolution < 72:
            return 0.7  # Within 3 days
        elif hours_to_resolution < 168:
            return 0.5  # Within 7 days
        else:
            return 0.3  # More than 7 days
    
    async def _get_market_info(self, market_id: str) -> Optional[Dict[str, Any]]:
        """Get market information from database.

        Uses sequential indexed lookups instead of OR (which can't use indexes
        efficiently across joins). Tries in order of most common use case:
        1. clob_token_id (most common for trade events)
        2. outcome.id
        3. market.id (direct market lookup)

        Results are cached for 5 minutes to avoid duplicate queries.
        """
        # Check cache first
        if market_id in self._market_info_cache:
            return self._market_info_cache[market_id]

        try:
            row = None

            # 1. Try clob_token_id lookup (uses idx_outcomes_clob_token_id)
            query_clob = text("""
                SELECT
                    m.id as market_id,
                    m.question,
                    m.category,
                    m.status,
                    m.end_date,
                    m.volume_24h,
                    m.liquidity
                FROM outcomes o
                JOIN markets m ON o.market_id = m.id
                WHERE o.clob_token_id = :token_id
                LIMIT 1
            """)
            result = await self.session.execute(query_clob, {"token_id": market_id})
            row = result.fetchone()

            # 2. Try outcome.id lookup (uses primary key)
            if not row:
                query_outcome = text("""
                    SELECT
                        m.id as market_id,
                        m.question,
                        m.category,
                        m.status,
                        m.end_date,
                        m.volume_24h,
                        m.liquidity
                    FROM outcomes o
                    JOIN markets m ON o.market_id = m.id
                    WHERE o.id = :token_id
                    LIMIT 1
                """)
                result = await self.session.execute(query_outcome, {"token_id": market_id})
                row = result.fetchone()

            # 3. Try market.id direct lookup (uses primary key, no join)
            if not row:
                query_market = text("""
                    SELECT
                        id as market_id,
                        question,
                        category,
                        status,
                        end_date,
                        volume_24h,
                        liquidity
                    FROM markets
                    WHERE id = :token_id
                    LIMIT 1
                """)
                result = await self.session.execute(query_market, {"token_id": market_id})
                row = result.fetchone()

            if row:
                info = {
                    "market_id": row.market_id,
                    "question": row.question,
                    "category": row.category,
                    "status": row.status,
                    "end_date": row.end_date,
                    "volume_24h": Decimal(str(row.volume_24h)) if row.volume_24h else None,
                    "liquidity": Decimal(str(row.liquidity)) if row.liquidity else None,
                }
                # Cache the result
                self._market_info_cache[market_id] = info
                return info

            # Cache negative result to avoid re-querying
            self._market_info_cache[market_id] = None
            self.logger.debug(
                "market_info_not_found",
                market_id=market_id[:20] + "..." if len(market_id) > 20 else market_id,
            )
            return None

        except Exception as e:
            self.logger.debug("get_market_info_failed", error=str(e))
            return None
    
    async def _save_alert(self, alert: FreshWalletAlert) -> None:
        """Save alert to database.

        Uses session-per-operation to avoid concurrency issues when
        multiple WebSocket events are processed in parallel.
        """
        query = text("""
            INSERT INTO fresh_wallet_alerts (
                trader_address,
                market_id,
                outcome_id,
                alert_type,
                trade_size_usd,
                trade_price,
                trade_side,
                wallet_age_hours,
                market_question,
                market_category,
                market_volume_24h,
                position_pct_of_liquidity,
                suspicion_score,
                confidence,
                contributing_factors,
                trade_timestamp,
                created_at
            ) VALUES (
                :trader_address,
                :market_id,
                :outcome_id,
                :alert_type,
                :trade_size_usd,
                :trade_price,
                :trade_side,
                :wallet_age_hours,
                :market_question,
                :market_category,
                :market_volume_24h,
                :position_pct_of_liquidity,
                :suspicion_score,
                :confidence,
                CAST(:contributing_factors AS jsonb),
                :trade_timestamp,
                :created_at
            )
        """)

        import json
        # Cap position_pct_of_liquidity: (5,4) max 9.9999; migration 077 widens to (10,4)
        pos_pct = alert.position_pct_of_liquidity
        if pos_pct is not None:
            pos_pct = max(0.0, min(9.9999, float(pos_pct)))
        params = {
            "trader_address": alert.trader_address,
            "market_id": alert.market_id,
            "outcome_id": alert.outcome_id,
            "alert_type": alert.alert_type,
            "trade_size_usd": float(alert.trade_size_usd),
            "trade_price": alert.trade_price,
            "trade_side": alert.trade_side,
            "wallet_age_hours": alert.wallet_age_hours,
            "market_question": alert.market_question,
            "market_category": alert.market_category,
            "market_volume_24h": float(alert.market_volume_24h) if alert.market_volume_24h else None,
            "position_pct_of_liquidity": pos_pct,
            "suspicion_score": alert.suspicion_score,
            "confidence": alert.confidence,
            "contributing_factors": json.dumps(alert.contributing_factors),
            "trade_timestamp": alert.trade_timestamp,
            "created_at": alert.created_at,
        }

        # Use session-per-operation if database is available (prevents concurrency issues)
        if self._database is not None:
            try:
                async with self._database.async_session() as session:
                    await session.execute(query, params)
                    # Commit happens automatically on context exit
            except Exception as e:
                self.logger.error("save_alert_failed", error=str(e))
        else:
            # Fallback to shared session (legacy mode, not safe for concurrent WebSocket)
            try:
                await self.session.execute(query, params)
                await self.session.commit()
            except Exception as e:
                self.logger.error("save_alert_failed", error=str(e))
                await self.session.rollback()
    
    async def _broadcast_alert(self, alert: FreshWalletAlert) -> None:
        """Broadcast alert via WebSocket."""
        try:
            from polytrader.api.routes.trader_detection import (
                broadcast_new_trader_alert,
                broadcast_high_value_trade_alert,
            )
            
            if alert.alert_type == "high_conviction":
                await broadcast_high_value_trade_alert(
                    address=alert.trader_address,
                    trade_size=float(alert.trade_size_usd),
                    market_question=alert.market_question,
                    wallet_age_hours=alert.wallet_age_hours,
                    is_fresh_wallet=True,
                )
            else:
                await broadcast_new_trader_alert(
                    address=alert.trader_address,
                    trade_size=float(alert.trade_size_usd),
                    market_question=alert.market_question,
                    side=alert.trade_side.lower() if alert.trade_side else "buy",
                )
                
        except Exception as e:
            self.logger.debug("broadcast_alert_failed", error=str(e))
    
    def get_stats(self) -> Dict[str, Any]:
        """Get alerter statistics."""
        return self.stats


# Factory function
async def create_fresh_wallet_alerter(
    session: AsyncSession,
    broadcast_alerts: bool = True,
) -> FreshWalletAlerter:
    """Create a fresh wallet alerter instance."""
    return FreshWalletAlerter(session, broadcast_alerts=broadcast_alerts)
