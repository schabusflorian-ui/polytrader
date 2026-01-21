"""
Unified Whale & Leaderboard Integration System

This module integrates:
1. Polymarket Subgraph (on-chain data)
2. Whale discovery and tracking
3. Leaderboard management
4. Strategy signal generation

Provides a single interface for all whale-related intelligence.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
from typing import List, Optional, Dict
from pathlib import Path

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient
from polytrader.data.storage import Database, TraderRepository
from polytrader.analytics.whale_monitor import WhalePositionMonitor, WhaleConsensus
from polytrader.analytics.smart_money_signals import SmartMoneySignalGenerator

logger = get_logger(__name__)


class WhaleIntegrationManager:
    """
    Central manager for all whale-related intelligence.
    
    Responsibilities:
    - Discover new whales from Subgraph
    - Sync with external leaderboards (Polywhaler, official)
    - Monitor real-time whale positions
    - Generate smart money signals
    - Feed signals to trading strategies
    """
    
    def __init__(
        self,
        database: Database,
        subgraph_client: Optional[PolymarketSubgraphClient] = None
    ):
        """Initialize whale integration manager.
        
        Args:
            database: Database instance.
            subgraph_client: Subgraph client (creates new if None).
        """
        self.database = database
        self.subgraph = subgraph_client or PolymarketSubgraphClient()
        self.whale_monitor = WhalePositionMonitor(database, self.subgraph)
        self._signal_generator = None  # Lazy load to avoid circular import
        
        logger.info("whale_integration_manager_initialized")
    
    @property
    def signal_generator(self):
        """Lazy load signal generator to avoid circular imports."""
        if self._signal_generator is None:
            from polytrader.analytics.smart_money_signals import SmartMoneySignalGenerator
            self._signal_generator = SmartMoneySignalGenerator(self.database)
        return self._signal_generator
    
    async def discover_and_save_whales(
        self,
        limit: int = 500,
        min_pnl: Decimal = Decimal("5000"),
        min_trades: int = 50
    ) -> int:
        """Discover top traders from Subgraph and save to database.
        
        Args:
            limit: Max whales to discover.
            min_pnl: Minimum P&L threshold (USD).
            min_trades: Minimum trade count.
            
        Returns:
            Number of whales saved.
        """
        logger.info(
            "discovering_whales",
            limit=limit,
            min_pnl=str(min_pnl),
            min_trades=min_trades
        )
        
        # Step 1: Discover trader addresses
        addresses = await self.subgraph.discover_top_traders(
            min_trades=min_trades,
            min_pnl=min_pnl,
            limit=limit
        )
        
        logger.info("discovered_addresses", count=len(addresses))
        
        # Step 2: Fetch detailed stats for each
        saved_count = 0
        
        with self.database.session() as session:
            trader_repo = TraderRepository(session)
            
            for i, address in enumerate(addresses, 1):
                try:
                    user = await self.subgraph.query_user_stats(address)
                    
                    if not user:
                        logger.warning("skipping_user_no_stats", address=address[:10] + "...")
                        continue
                    
                    # Calculate quality score
                    quality_score = self._calculate_quality_score(user)
                    tier = self._classify_tier(user, quality_score)
                    
                    # Save to database
                    trader_repo.upsert_trader_profile(
                        trader_id=user.address,
                        total_trades=user.total_trades,
                        total_volume_traded=user.total_volume,  # Changed from total_volume to total_volume_traded
                        win_rate=user.win_rate or 0.5,
                        total_pnl=user.total_pnl,
                        trader_tier=tier,
                        last_trade_date=user.last_trade,
                        quality_score=quality_score
                    )
                    
                    saved_count += 1
                    
                    if i % 50 == 0:
                        logger.info(f"Progress: {i}/{len(addresses)} whales processed")
                        session.commit()  # Commit in batches
                    
                    # Rate limiting
                    await asyncio.sleep(0.2)
                    
                except Exception as e:
                    logger.warning(
                        "whale_save_failed",
                        address=address[:10] + "...",
                        error=str(e)
                    )
                    continue
            
            session.commit()
        
        logger.info("whales_saved", count=saved_count)
        return saved_count
    
    def _calculate_quality_score(self, user) -> float:
        """Calculate trader quality score (0.0 to 1.0)."""
        score = 0.0
        
        # Win rate (40% weight)
        if user.win_rate:
            win_rate_score = min((user.win_rate - 0.50) / 0.20, 1.0)
            score += 0.40 * max(0.0, win_rate_score)
        
        # ROI (30% weight)
        if user.total_volume > 0:
            roi = float(user.total_pnl / user.total_volume)
            roi_score = min((roi - 0.10) / 0.40, 1.0)
            score += 0.30 * max(0.0, roi_score)
        
        # Volume (15% weight)
        volume_usd = float(user.total_volume)
        volume_score = min((volume_usd - 5000) / 95000, 1.0)
        score += 0.15 * max(0.0, volume_score)
        
        # Consistency (15% weight)
        days_active = (user.last_trade - user.first_trade).days
        if days_active > 0:
            trades_per_day = user.total_trades / days_active
            consistency_score = min(trades_per_day / 2.0, 1.0)
            score += 0.15 * consistency_score
        
        return min(score, 1.0)
    
    def _classify_tier(self, user, quality_score: float) -> str:
        """Classify trader tier."""
        volume_usd = float(user.total_volume)
        pnl_usd = float(user.total_pnl)
        
        if quality_score >= 0.7 and volume_usd >= 50000:
            return "whale"
        elif quality_score >= 0.5 and pnl_usd > 0:
            return "profitable"
        elif volume_usd >= 10000:
            return "active"
        else:
            return "retail"
    
    async def sync_leaderboards(self) -> Dict[str, int]:
        """Sync whale data from external leaderboards.
        
        Imports whales from:
        - Polywhaler.com leaderboard
        - Polymarket official leaderboard
        - Other curated sources
        
        Returns:
            Dict with counts from each source.
        """
        logger.info("syncing_external_leaderboards")
        
        counts = {
            "polywhaler": 0,
            "official": 0,
            "curated": 0
        }
        
        # Import from Polywhaler if available
        try:
            from polytrader.config.polywhaler_top_whales import POLYWHALER_WHALES
            
            with self.database.session() as session:
                trader_repo = TraderRepository(session)
                
                for whale_data in POLYWHALER_WHALES:
                    address = whale_data.get("address")
                    if not address:
                        continue
                    
                    # Fetch latest stats from Subgraph
                    user = await self.subgraph.query_user_stats(address)
                    
                    if user:
                        quality_score = self._calculate_quality_score(user)
                        tier = "whale"  # From leaderboard, assume whale tier
                        
                        trader_repo.upsert_trader_profile(
                            trader_id=user.address,
                            total_trades=user.total_trades,
                            total_volume=user.total_volume,
                            win_rate=user.win_rate or 0.6,
                            total_pnl=user.total_pnl,
                            trader_tier=tier,
                            last_trade_date=user.last_trade,
                            quality_score=quality_score
                        )
                        counts["polywhaler"] += 1
                    
                    await asyncio.sleep(0.1)
                
                session.commit()
        
        except Exception as e:
            logger.warning("polywhaler_sync_failed", error=str(e))
        
        # Import from official leaderboard if available
        try:
            from polytrader.config.polymarket_official_leaderboard import OFFICIAL_LEADERBOARD
            
            with self.database.session() as session:
                trader_repo = TraderRepository(session)
                
                for whale_data in OFFICIAL_LEADERBOARD:
                    address = whale_data.get("address")
                    if not address:
                        continue
                    
                    user = await self.subgraph.query_user_stats(address)
                    
                    if user:
                        quality_score = self._calculate_quality_score(user)
                        tier = "whale"
                        
                        trader_repo.upsert_trader_profile(
                            trader_id=user.address,
                            total_trades=user.total_trades,
                            total_volume=user.total_volume,
                            win_rate=user.win_rate or 0.6,
                            total_pnl=user.total_pnl,
                            trader_tier=tier,
                            last_trade_date=user.last_trade,
                            quality_score=quality_score
                        )
                        counts["official"] += 1
                    
                    await asyncio.sleep(0.1)
                
                session.commit()
        
        except Exception as e:
            logger.warning("official_leaderboard_sync_failed", error=str(e))
        
        logger.info("leaderboards_synced", counts=counts)
        return counts
    
    async def start_real_time_monitoring(
        self,
        check_interval_seconds: int = 300  # 5 minutes
    ):
        """Start real-time whale position monitoring.
        
        This runs continuously and:
        - Checks whale positions every 5 minutes
        - Generates alerts for significant changes
        - Updates smart money consensus
        
        Args:
            check_interval_seconds: How often to check (default: 5 min).
        """
        logger.info(
            "starting_real_time_monitoring",
            check_interval=check_interval_seconds
        )
        
        while True:
            try:
                # Check for whale position changes
                alerts = await self.whale_monitor.check_all_whales()
                
                if alerts:
                    logger.info(
                        "whale_alerts_generated",
                        count=len(alerts)
                    )
                    
                    # Generate smart money signals from alerts
                    # (This would be implemented based on your signal logic)
                
                # Sleep until next check
                await asyncio.sleep(check_interval_seconds)
                
            except Exception as e:
                logger.error(
                    "monitoring_error",
                    error=str(e),
                    exc_info=True
                )
                await asyncio.sleep(60)  # Brief pause on error
    
    async def get_whale_consensus_for_market(
        self,
        market_id: str
    ) -> Optional[WhaleConsensus]:
        """Get current whale consensus for a specific market.
        
        Args:
            market_id: Market ID.
            
        Returns:
            WhaleConsensus object or None.
        """
        return await self.whale_monitor.calculate_consensus(market_id)
    
    async def get_smart_money_signal(
        self,
        market_id: str
    ) -> Optional[str]:
        """Get smart money signal for a market.
        
        Args:
            market_id: Market ID.
            
        Returns:
            Signal: "STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL", or None.
        """
        consensus = await self.get_whale_consensus_for_market(market_id)
        
        if not consensus:
            return None
        
        # Convert consensus to signal
        if consensus.consensus_direction == "BULLISH":
            if consensus.consensus_strength >= 0.8:
                return "STRONG_BUY"
            elif consensus.consensus_strength >= 0.6:
                return "BUY"
        elif consensus.consensus_direction == "BEARISH":
            if consensus.consensus_strength >= 0.8:
                return "STRONG_SELL"
            elif consensus.consensus_strength >= 0.6:
                return "SELL"
        
        return "HOLD"
    
    async def get_top_whales(
        self,
        limit: int = 100,
        min_quality_score: float = 0.6
    ) -> List[Dict]:
        """Get list of top whales from database.
        
        Args:
            limit: Max whales to return.
            min_quality_score: Minimum quality score filter.
            
        Returns:
            List of whale dictionaries.
        """
        with self.database.session() as session:
            trader_repo = TraderRepository(session)
            
            whales = trader_repo.get_top_traders(
                limit=limit,
                min_quality_score=min_quality_score,
                tier="whale"
            )
            
            return [
                {
                    "address": w.trader_id,
                    "tier": w.trader_tier,
                    "quality_score": w.quality_score,
                    "total_trades": w.total_trades,
                    "total_volume": float(w.total_volume_traded) if w.total_volume_traded else 0,
                    "total_pnl": float(w.total_pnl),
                    "win_rate": w.win_rate,
                    "last_trade": w.last_trade_date
                }
                for w in whales
            ]
    
    async def close(self):
        """Close all connections."""
        await self.subgraph.close()
        logger.info("whale_integration_manager_closed")
