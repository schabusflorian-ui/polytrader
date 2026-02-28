"""
Real-Time Whale Position Monitoring System

Monitors top-performing traders' positions in real-time and generates alerts
when significant position changes occur.

Features:
- Track top 100 whale wallets continuously
- Alert on position changes > $10k
- Feed whale signals into trading strategies
- Detect whale consensus on markets
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Callable, Optional

from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.subgraph_client import (
    PolymarketSubgraphClient,
    SubgraphPosition,
)
from polytrader.data.storage import Database, TraderRepository

logger = get_logger(__name__)


# ============================================================================
# Data Models
# ============================================================================


class WhaleAlert(BaseModel):
    """Alert for significant whale position change."""
    
    timestamp: datetime
    trader_address: str
    market_id: str
    position_id: str
    change_type: str  # "OPEN", "INCREASE", "DECREASE", "CLOSE"
    size_change: Decimal
    new_total_size: Decimal
    entry_price: Optional[Decimal] = None
    current_price: Optional[Decimal] = None
    estimated_value_usd: Decimal
    trader_tier: str  # "whale", "profitable", "active"
    trader_quality_score: Optional[float] = None


class WhaleConsensus(BaseModel):
    """Consensus signal from multiple whales on a market."""
    
    market_id: str
    timestamp: datetime
    bullish_whales: int
    bearish_whales: int
    total_bullish_size: Decimal
    total_bearish_size: Decimal
    consensus_direction: str  # "BULLISH", "BEARISH", "NEUTRAL"
    consensus_strength: float  # 0.0 to 1.0
    top_whales: list[str]  # Addresses of participating whales


# ============================================================================
# Whale Monitor
# ============================================================================


class WhalePositionMonitor:
    """Monitor whale positions in real-time and generate alerts."""
    
    def __init__(
        self,
        database: Database,
        subgraph_client: Optional[PolymarketSubgraphClient] = None,
        min_whale_position_size: Decimal = Decimal("10000"),
        alert_threshold: Decimal = Decimal("10000"),
        check_interval_seconds: int = 60,
    ):
        """Initialize whale monitor.
        
        Args:
            database: Database instance.
            subgraph_client: Subgraph client (creates new if None).
            min_whale_position_size: Minimum position size to track (USD).
            alert_threshold: Alert when position changes by this amount (USD).
            check_interval_seconds: How often to check for updates.
        """
        self.database = database
        self.subgraph_client = subgraph_client or PolymarketSubgraphClient()
        self.min_position_size = min_whale_position_size
        self.alert_threshold = alert_threshold
        self.check_interval = check_interval_seconds
        
        # Tracked state
        self.tracked_whales: set[str] = set()
        self.last_positions: dict[str, SubgraphPosition] = {}  # position_id -> position
        self.alert_callbacks: list[Callable[[WhaleAlert], None]] = []
        self.consensus_callbacks: list[Callable[[WhaleConsensus], None]] = []
        
        self.running = False
        self.monitor_task: Optional[asyncio.Task] = None
        
        logger.info(
            "whale_monitor_initialized",
            min_position_size=str(min_whale_position_size),
            alert_threshold=str(alert_threshold),
            check_interval=check_interval_seconds,
        )
    
    def register_alert_callback(self, callback: Callable[[WhaleAlert], None]):
        """Register callback to receive whale alerts.
        
        Args:
            callback: Function to call with WhaleAlert objects.
        """
        self.alert_callbacks.append(callback)
        logger.info("alert_callback_registered", callback_name=callback.__name__)
    
    def register_consensus_callback(self, callback: Callable[[WhaleConsensus], None]):
        """Register callback to receive whale consensus signals.
        
        Args:
            callback: Function to call with WhaleConsensus objects.
        """
        self.consensus_callbacks.append(callback)
        logger.info("consensus_callback_registered", callback_name=callback.__name__)
    
    async def load_tracked_whales(self, min_quality_score: float = 0.6, limit: int = 100):
        """Load top whales from database to track.
        
        Args:
            min_quality_score: Minimum quality score to track.
            limit: Max whales to track.
        """
        logger.info(
            "loading_tracked_whales",
            min_quality_score=min_quality_score,
            limit=limit
        )
        
        with self.database.session() as session:
            trader_repo = TraderRepository(session)
            
            # Get top whales by quality score
            # This assumes TraderRepository has a method to get top traders
            # We may need to add this method
            result = session.execute(
                """
                SELECT trader_id 
                FROM trader_profiles 
                WHERE trader_tier = 'whale' 
                AND quality_score >= :min_score
                ORDER BY quality_score DESC, total_pnl DESC
                LIMIT :limit
                """,
                {"min_score": min_quality_score, "limit": limit}
            )
            
            whales = [row[0] for row in result.fetchall()]
            self.tracked_whales = set(whales)
        
        logger.info("tracked_whales_loaded", count=len(self.tracked_whales))
    
    async def fetch_whale_positions(self) -> list[SubgraphPosition]:
        """Fetch current positions for all tracked whales.
        
        Returns:
            List of current positions.
        """
        logger.debug("fetching_whale_positions", whale_count=len(self.tracked_whales))
        
        # Fetch large positions from Subgraph
        all_positions = await self.subgraph_client.query_whale_positions(
            min_size_usd=self.min_position_size,
            status="OPEN",
            limit=1000
        )
        
        # Filter to only tracked whales
        whale_positions = [
            pos for pos in all_positions
            if pos.user.lower() in {w.lower() for w in self.tracked_whales}
        ]
        
        logger.debug("whale_positions_fetched", count=len(whale_positions))
        return whale_positions
    
    def detect_position_changes(
        self,
        current_positions: list[SubgraphPosition]
    ) -> list[WhaleAlert]:
        """Detect significant changes in whale positions.
        
        Args:
            current_positions: Current positions from Subgraph.
            
        Returns:
            List of alerts for significant changes.
        """
        alerts: list[WhaleAlert] = []
        current_by_id = {pos.id: pos for pos in current_positions}
        
        # Check for new or changed positions
        for pos_id, current_pos in current_by_id.items():
            if pos_id not in self.last_positions:
                # New position opened
                if current_pos.size >= self.alert_threshold:
                    alert = WhaleAlert(
                        timestamp=datetime.now(timezone.utc),
                        trader_address=current_pos.user,
                        market_id=current_pos.market_id,
                        position_id=pos_id,
                        change_type="OPEN",
                        size_change=current_pos.size,
                        new_total_size=current_pos.size,
                        entry_price=current_pos.entry_price,
                        current_price=current_pos.current_price,
                        estimated_value_usd=current_pos.size,
                        trader_tier=self._get_trader_tier(current_pos.user),
                        trader_quality_score=self._get_trader_quality_score(current_pos.user),
                    )
                    alerts.append(alert)
                    
                    logger.info(
                        "whale_position_opened",
                        trader=current_pos.user[:10] + "...",
                        market=current_pos.market_id,
                        size=str(current_pos.size)
                    )
            else:
                # Check for size change
                last_pos = self.last_positions[pos_id]
                size_delta = current_pos.size - last_pos.size
                
                if abs(size_delta) >= self.alert_threshold:
                    change_type = "INCREASE" if size_delta > 0 else "DECREASE"
                    
                    alert = WhaleAlert(
                        timestamp=datetime.now(timezone.utc),
                        trader_address=current_pos.user,
                        market_id=current_pos.market_id,
                        position_id=pos_id,
                        change_type=change_type,
                        size_change=abs(size_delta),
                        new_total_size=current_pos.size,
                        entry_price=current_pos.entry_price,
                        current_price=current_pos.current_price,
                        estimated_value_usd=current_pos.size,
                        trader_tier=self._get_trader_tier(current_pos.user),
                        trader_quality_score=self._get_trader_quality_score(current_pos.user),
                    )
                    alerts.append(alert)
                    
                    logger.info(
                        "whale_position_changed",
                        trader=current_pos.user[:10] + "...",
                        market=current_pos.market_id,
                        change=change_type,
                        size_delta=str(size_delta)
                    )
        
        # Check for closed positions
        for pos_id, last_pos in self.last_positions.items():
            if pos_id not in current_by_id:
                if last_pos.size >= self.alert_threshold:
                    alert = WhaleAlert(
                        timestamp=datetime.now(timezone.utc),
                        trader_address=last_pos.user,
                        market_id=last_pos.market_id,
                        position_id=pos_id,
                        change_type="CLOSE",
                        size_change=last_pos.size,
                        new_total_size=Decimal("0"),
                        entry_price=last_pos.entry_price,
                        current_price=last_pos.current_price,
                        estimated_value_usd=Decimal("0"),
                        trader_tier=self._get_trader_tier(last_pos.user),
                        trader_quality_score=self._get_trader_quality_score(last_pos.user),
                    )
                    alerts.append(alert)
                    
                    logger.info(
                        "whale_position_closed",
                        trader=last_pos.user[:10] + "...",
                        market=last_pos.market_id,
                        size=str(last_pos.size)
                    )
        
        return alerts
    
    def calculate_whale_consensus(
        self,
        positions: list[SubgraphPosition],
        markets: Optional[list[str]] = None
    ) -> list[WhaleConsensus]:
        """Calculate whale consensus for markets.
        
        Args:
            positions: Current whale positions.
            markets: Specific markets to analyze (None = all).
            
        Returns:
            List of consensus signals.
        """
        # Group positions by market
        market_positions: dict[str, list[SubgraphPosition]] = {}
        for pos in positions:
            if markets is None or pos.market_id in markets:
                if pos.market_id not in market_positions:
                    market_positions[pos.market_id] = []
                market_positions[pos.market_id].append(pos)
        
        consensus_signals = []
        
        for market_id, market_pos in market_positions.items():
            if len(market_pos) < 3:  # Need at least 3 whales for consensus
                continue
            
            # Separate bullish (YES) vs bearish (NO) positions
            # This is simplified - real implementation would need to know token IDs
            bullish_whales = []
            bearish_whales = []
            bullish_size = Decimal("0")
            bearish_size = Decimal("0")
            
            for pos in market_pos:
                # Simplified: assume token_id ending in 0 is YES, 1 is NO
                if pos.token_id.endswith("0"):
                    bullish_whales.append(pos.user)
                    bullish_size += pos.size
                else:
                    bearish_whales.append(pos.user)
                    bearish_size += pos.size
            
            # Determine consensus
            total_size = bullish_size + bearish_size
            if total_size == 0:
                continue
            
            bullish_ratio = float(bullish_size / total_size)
            
            if bullish_ratio >= 0.7:
                direction = "BULLISH"
                strength = bullish_ratio
            elif bullish_ratio <= 0.3:
                direction = "BEARISH"
                strength = 1.0 - bullish_ratio
            else:
                direction = "NEUTRAL"
                strength = 0.5
            
            # Only emit strong consensus signals
            if strength >= 0.7:
                consensus = WhaleConsensus(
                    market_id=market_id,
                    timestamp=datetime.now(timezone.utc),
                    bullish_whales=len(bullish_whales),
                    bearish_whales=len(bearish_whales),
                    total_bullish_size=bullish_size,
                    total_bearish_size=bearish_size,
                    consensus_direction=direction,
                    consensus_strength=strength,
                    top_whales=bullish_whales + bearish_whales,
                )
                consensus_signals.append(consensus)
                
                logger.info(
                    "whale_consensus_detected",
                    market=market_id,
                    direction=direction,
                    strength=f"{strength:.2f}",
                    whales=len(bullish_whales) + len(bearish_whales)
                )
        
        return consensus_signals
    
    async def _monitoring_loop(self):
        """Main monitoring loop."""
        logger.info("whale_monitoring_started")
        
        while self.running:
            try:
                # Fetch current positions
                current_positions = await self.fetch_whale_positions()
                
                # Detect changes
                alerts = self.detect_position_changes(current_positions)
                
                # Emit alerts
                for alert in alerts:
                    for callback in self.alert_callbacks:
                        try:
                            callback(alert)
                        except Exception as e:
                            logger.error(
                                "alert_callback_failed",
                                callback=callback.__name__,
                                error=str(e)
                            )
                
                # Calculate consensus
                consensus_signals = self.calculate_whale_consensus(current_positions)
                
                # Emit consensus signals
                for consensus in consensus_signals:
                    for callback in self.consensus_callbacks:
                        try:
                            callback(consensus)
                        except Exception as e:
                            logger.error(
                                "consensus_callback_failed",
                                callback=callback.__name__,
                                error=str(e)
                            )
                
                # Update tracked state
                self.last_positions = {pos.id: pos for pos in current_positions}
                
                logger.debug(
                    "monitoring_cycle_complete",
                    positions=len(current_positions),
                    alerts=len(alerts),
                    consensus_signals=len(consensus_signals)
                )
                
            except Exception as e:
                logger.error("monitoring_cycle_failed", error=str(e), exc_info=True)
            
            # Wait before next check
            await asyncio.sleep(self.check_interval)
        
        logger.info("whale_monitoring_stopped")
    
    async def start(self):
        """Start whale position monitoring."""
        if self.running:
            logger.warning("whale_monitor_already_running")
            return
        
        # Load whales to track
        await self.load_tracked_whales()
        
        # Fetch initial positions
        initial_positions = await self.fetch_whale_positions()
        self.last_positions = {pos.id: pos for pos in initial_positions}
        
        logger.info(
            "whale_monitor_initial_state",
            whales=len(self.tracked_whales),
            positions=len(initial_positions)
        )
        
        # Start monitoring loop
        self.running = True
        self.monitor_task = asyncio.create_task(self._monitoring_loop())
        
        logger.info("whale_monitor_started")
    
    async def stop(self):
        """Stop whale position monitoring."""
        if not self.running:
            return
        
        self.running = False
        
        if self.monitor_task:
            self.monitor_task.cancel()
            try:
                await self.monitor_task
            except asyncio.CancelledError:
                pass
        
        logger.info("whale_monitor_stopped")
    
    def _get_trader_tier(self, address: str) -> str:
        """Get trader tier from database.
        
        Args:
            address: Trader wallet address.
            
        Returns:
            Tier string ("whale", "profitable", "active", "retail").
        """
        try:
            with self.database.session() as session:
                result = session.execute(
                    "SELECT trader_tier FROM trader_profiles WHERE trader_id = :address",
                    {"address": address}
                )
                row = result.fetchone()
                return row[0] if row else "unknown"
        except (RuntimeError, AttributeError, TypeError) as e:
            logger.debug(
                "trader_tier_fetch_failed",
                address=address[:10],
                error=str(e)
            )
            return "unknown"
    
    def _get_trader_quality_score(self, address: str) -> Optional[float]:
        """Get trader quality score from database.
        
        Args:
            address: Trader wallet address.
            
        Returns:
            Quality score (0.0 to 1.0) or None.
        """
        try:
            with self.database.session() as session:
                result = session.execute(
                    "SELECT quality_score FROM trader_profiles WHERE trader_id = :address",
                    {"address": address}
                )
                row = result.fetchone()
                return float(row[0]) if row and row[0] is not None else None
        except (RuntimeError, AttributeError, TypeError) as e:
            logger.debug(
                "quality_score_fetch_failed",
                address=address[:10],
                error=str(e)
            )
            return None
    
    async def __aenter__(self) -> "WhalePositionMonitor":
        """Async context manager entry."""
        await self.start()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.stop()
