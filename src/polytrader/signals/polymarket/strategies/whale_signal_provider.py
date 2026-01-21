"""
Whale Signal Provider for Strategies

Provides a simple interface for strategies to access whale intelligence:
- Get whale consensus for markets
- Get smart money signals
- Check if whales are buying/selling
- Get whale quality metrics

This module acts as a bridge between the whale integration system
and trading strategies.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional, Dict
from datetime import datetime, timedelta

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, TraderRepository
from polytrader.analytics.whale_integration import WhaleIntegrationManager

logger = get_logger(__name__)


class WhaleSignalProvider:
    """
    Provides whale intelligence signals to trading strategies.
    
    This is a lightweight, strategy-friendly interface to the whale system.
    """
    
    # Singleton instance
    _instance: Optional["WhaleSignalProvider"] = None
    _manager: Optional[WhaleIntegrationManager] = None
    _database: Optional[Database] = None
    
    def __init__(self, database: Optional[Database] = None):
        """Initialize whale signal provider.
        
        Args:
            database: Database instance (optional).
        """
        if database:
            self._database = database
            self._manager = WhaleIntegrationManager(database)
    
    @classmethod
    def get_instance(cls, database: Optional[Database] = None) -> "WhaleSignalProvider":
        """Get singleton instance.
        
        Args:
            database: Database instance (only needed for first call).
            
        Returns:
            WhaleSignalProvider singleton.
        """
        if cls._instance is None:
            from polytrader.data.storage import get_database
            db = database or get_database()
            cls._instance = cls(db)
        
        return cls._instance
    
    async def get_whale_signal(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> Optional[str]:
        """Get whale consensus signal for a market.
        
        Args:
            market_id: Market ID.
            lookback_hours: How many hours back to analyze.
            
        Returns:
            Signal: "STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL", or None.
        """
        if not self._manager:
            return None
        
        try:
            # Get recent whale activity for this market
            with self._database.session() as session:
                trader_repo = TraderRepository(session)
                
                # Get whale alerts for this market
                alerts = []
                all_alerts = await trader_repo.get_recent_whale_alerts(
                    hours=lookback_hours,
                    limit=500
                )
                
                # Filter for this market
                alerts = [a for a in all_alerts if a.market_id == market_id]
                
                if not alerts:
                    return "HOLD"  # No whale activity = hold
                
                # Calculate buy/sell pressure
                buy_count = sum(1 for a in alerts if a.change_usd > 0)
                sell_count = sum(1 for a in alerts if a.change_usd < 0)
                
                buy_volume = sum(abs(a.change_usd) for a in alerts if a.change_usd > 0)
                sell_volume = sum(abs(a.change_usd) for a in alerts if a.change_usd < 0)
                
                # Strong signals require 2+ whales and significant volume imbalance
                if buy_count >= 2 and buy_volume > sell_volume * 2:
                    return "STRONG_BUY"
                elif buy_count > sell_count:
                    return "BUY"
                elif sell_count >= 2 and sell_volume > buy_volume * 2:
                    return "STRONG_SELL"
                elif sell_count > buy_count:
                    return "SELL"
                else:
                    return "HOLD"
        
        except Exception as e:
            logger.warning("whale_signal_error", market_id=market_id, error=str(e))
            return None
    
    async def get_whale_activity_score(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> float:
        """Get whale activity score for a market (0.0 to 1.0).
        
        Args:
            market_id: Market ID.
            lookback_hours: How many hours back to analyze.
            
        Returns:
            Activity score (0.0 = no activity, 1.0 = very high activity).
        """
        if not self._manager:
            return 0.0
        
        try:
            with self._database.session() as session:
                trader_repo = TraderRepository(session)
                
                all_alerts = await trader_repo.get_recent_whale_alerts(
                    hours=lookback_hours,
                    limit=500
                )
                
                market_alerts = [a for a in all_alerts if a.market_id == market_id]
                
                if not market_alerts:
                    return 0.0
                
                # Score based on:
                # - Number of whales (more = higher)
                # - Total volume (more = higher)
                # - Recency (recent = higher)
                
                unique_whales = len(set(a.trader_id for a in market_alerts))
                total_volume = sum(abs(float(a.position_change)) for a in market_alerts if a.position_change)
                
                # Normalize
                whale_score = min(unique_whales / 5.0, 1.0)  # 5+ whales = max
                volume_score = min(total_volume / 100000, 1.0)  # $100k+ = max
                
                # Combined score
                activity_score = (whale_score * 0.6) + (volume_score * 0.4)
                
                return min(activity_score, 1.0)
        
        except Exception as e:
            logger.warning("activity_score_error", market_id=market_id, error=str(e))
            return 0.0
    
    async def get_whale_consensus_strength(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> float:
        """Get consensus strength (0.0 to 1.0).
        
        High consensus = whales agree (all buying or all selling)
        Low consensus = whales disagree
        
        Args:
            market_id: Market ID.
            lookback_hours: How many hours back to analyze.
            
        Returns:
            Consensus strength (0.0 = no consensus, 1.0 = strong consensus).
        """
        if not self._manager:
            return 0.0
        
        try:
            with self._database.session() as session:
                trader_repo = TraderRepository(session)
                
                all_alerts = trader_repo.get_recent_whale_alerts(
                    hours=lookback_hours,
                    limit=500
                )
                
                market_alerts = [a for a in all_alerts if a.market_id == market_id]
                
                if len(market_alerts) < 2:
                    return 0.0
                
                buy_count = sum(1 for a in market_alerts if a.change_usd > 0)
                sell_count = sum(1 for a in market_alerts if a.change_usd < 0)
                total_count = len(market_alerts)
                
                # Consensus = how one-sided the moves are
                if buy_count > sell_count:
                    consensus = buy_count / total_count
                else:
                    consensus = sell_count / total_count
                
                # 100% = all whales agree, 50% = split
                # Normalize: 50% = 0.0, 100% = 1.0
                normalized_consensus = max((consensus - 0.5) / 0.5, 0.0)
                
                return min(normalized_consensus, 1.0)
        
        except Exception as e:
            logger.warning("consensus_strength_error", market_id=market_id, error=str(e))
            return 0.0
    
    async def get_whale_quality_average(
        self,
        market_id: str,
        lookback_hours: int = 24
    ) -> float:
        """Get average quality score of whales active in this market.
        
        Args:
            market_id: Market ID.
            lookback_hours: How many hours back to analyze.
            
        Returns:
            Average quality score (0.0 to 1.0).
        """
        if not self._manager:
            return 0.5
        
        try:
            with self._database.session() as session:
                trader_repo = TraderRepository(session)
                
                all_alerts = trader_repo.get_recent_whale_alerts(
                    hours=lookback_hours,
                    limit=500
                )
                
                market_alerts = [a for a in all_alerts if a.market_id == market_id]
                
                if not market_alerts:
                    return 0.5
                
                # Get unique whale addresses (trader_id)
                whale_addresses = set(a.trader_id for a in market_alerts)
                
                # Get their quality scores
                quality_scores = []
                for address in whale_addresses:
                    profile = trader_repo.get_trader_profile(address)
                    if profile and profile.quality_score:
                        quality_scores.append(profile.quality_score)
                
                if not quality_scores:
                    return 0.5
                
                return sum(quality_scores) / len(quality_scores)
        
        except Exception as e:
            logger.warning("quality_average_error", market_id=market_id, error=str(e))
            return 0.5
    
    async def should_follow_whales(
        self,
        market_id: str,
        min_whales: int = 2,
        min_quality: float = 0.6,
        min_consensus: float = 0.7
    ) -> bool:
        """Determine if we should follow whale signals for this market.
        
        Args:
            market_id: Market ID.
            min_whales: Minimum number of whales required.
            min_quality: Minimum average quality score.
            min_consensus: Minimum consensus strength.
            
        Returns:
            True if we should follow whales, False otherwise.
        """
        try:
            activity = await self.get_whale_activity_score(market_id)
            quality = await self.get_whale_quality_average(market_id)
            consensus = await self.get_whale_consensus_strength(market_id)
            
            # Check all thresholds
            if activity < (min_whales / 5.0):  # Convert whale count to activity score
                return False
            
            if quality < min_quality:
                return False
            
            if consensus < min_consensus:
                return False
            
            return True
        
        except Exception as e:
            logger.warning("should_follow_error", market_id=market_id, error=str(e))
            return False
