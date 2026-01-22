"""
Flow Tracker Service.

Tracks order flow and market microstructure for factor analysis.
Analyzes buy/sell pressure, whale flows, and orderbook dynamics.

Key Use Cases:
- Factor Analysis: flow_imbalance_factor, orderbook_pressure_factor
- Whale Tracking: Real-time whale trade detection
- Momentum Strategy: Confirm trends with flow alignment
- Liquidity Analysis: Measure execution costs
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FlowMetrics:
    """Order flow metrics for a market/outcome."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Order flow
    buy_volume: Decimal = Decimal("0")
    sell_volume: Decimal = Decimal("0")
    total_volume: Decimal = Decimal("0")
    net_flow: Decimal = Decimal("0")  # buy - sell
    flow_imbalance: float = 0.0  # -1 to 1
    
    # Trade size distribution
    small_trade_count: int = 0
    medium_trade_count: int = 0
    large_trade_count: int = 0
    whale_trade_count: int = 0
    
    # Whale flow
    whale_buy_volume: Decimal = Decimal("0")
    whale_sell_volume: Decimal = Decimal("0")
    whale_net_flow: Decimal = Decimal("0")
    whale_imbalance: Optional[float] = None
    
    # Orderbook microstructure
    orderbook_imbalance: Optional[float] = None
    bid_depth: Optional[Decimal] = None
    ask_depth: Optional[Decimal] = None
    spread_bps: Optional[int] = None
    effective_spread_bps: Optional[int] = None
    
    # Price impact
    price_impact_1k: Optional[float] = None
    price_impact_10k: Optional[float] = None


@dataclass
class OrderbookPressure:
    """Orderbook pressure analysis."""
    
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    bid_depth: Decimal = Decimal("0")
    ask_depth: Decimal = Decimal("0")
    total_depth: Decimal = Decimal("0")
    imbalance: float = 0.0  # (bid - ask) / total
    
    best_bid: Optional[Decimal] = None
    best_ask: Optional[Decimal] = None
    spread: Optional[Decimal] = None
    spread_bps: Optional[int] = None


class FlowTracker:
    """
    Service for tracking order flow and market microstructure.
    
    This service analyzes:
    1. Buy vs sell pressure (flow imbalance)
    2. Whale activity (large trade detection)
    3. Orderbook depth and imbalances
    4. Price impact and liquidity
    
    Data sources:
    - trades table: For flow analysis
    - orderbook_snapshots table: For depth analysis
    - trader_profiles: To identify whale trades
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the FlowTracker.
        
        Args:
            session: SQLAlchemy async session for database access
        """
        self.session = session
        self.logger = logger
    
    async def calculate_flow_imbalance(
        self,
        market_id: str,
        outcome_id: str,
        window_minutes: int = 60
    ) -> Decimal:
        """
        Calculate flow imbalance over a time window.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            window_minutes: Time window in minutes (default: 60)
            
        Returns:
            Flow imbalance (-1 to 1, positive = buy pressure)
        """
        cutoff_time = datetime.utcnow() - timedelta(minutes=window_minutes)
        
        query = text("""
            SELECT 
                SUM(CASE WHEN side = 'BUY' THEN quantity * price ELSE 0 END) as buy_volume,
                SUM(CASE WHEN side = 'SELL' THEN quantity * price ELSE 0 END) as sell_volume
            FROM trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff_time
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        row = result.fetchone()
        
        if not row:
            return Decimal("0")
        
        buy_vol = Decimal(str(row.buy_volume or 0))
        sell_vol = Decimal(str(row.sell_volume or 0))
        total_vol = buy_vol + sell_vol
        
        if total_vol == 0:
            return Decimal("0")
        
        net_flow = buy_vol - sell_vol
        imbalance = net_flow / total_vol
        
        return imbalance
    
    async def detect_large_trades(
        self,
        threshold_percentile: float = 0.9,
        lookback_hours: int = 24
    ) -> List[Dict]:
        """
        Detect large trades (potential whale activity).
        
        Args:
            threshold_percentile: Size percentile to classify as "large" (default: 90th)
            lookback_hours: Hours of history to analyze
            
        Returns:
            List of large trade dictionaries
        """
        cutoff_time = datetime.utcnow() - timedelta(hours=lookback_hours)
        
        # Calculate percentile threshold
        percentile_query = text("""
            SELECT PERCENTILE_CONT(:percentile) WITHIN GROUP (ORDER BY quantity * price) as threshold
            FROM trades
            WHERE timestamp >= :cutoff_time
        """)
        
        result = await self.session.execute(percentile_query, {
            "percentile": threshold_percentile,
            "cutoff_time": cutoff_time
        })
        threshold_row = result.fetchone()
        threshold = Decimal(str(threshold_row.threshold or 0)) if threshold_row else Decimal("0")
        
        if threshold == 0:
            return []
        
        # Find trades above threshold
        trades_query = text("""
            SELECT 
                t.id,
                t.market_id,
                t.outcome_id,
                t.side,
                t.quantity,
                t.price,
                t.quantity * t.price as size,
                t.timestamp,
                tp.trader_tier
            FROM trades t
            LEFT JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
            WHERE t.timestamp >= :cutoff_time
              AND t.quantity * t.price >= :threshold
            ORDER BY t.quantity * t.price DESC
            LIMIT 100
        """)
        
        result = await self.session.execute(trades_query, {
            "cutoff_time": cutoff_time,
            "threshold": float(threshold)
        })
        
        large_trades = []
        for row in result.fetchall():
            large_trades.append({
                "trade_id": row.id,
                "market_id": row.market_id,
                "outcome_id": row.outcome_id,
                "side": row.side,
                "quantity": float(row.quantity),
                "price": float(row.price),
                "size": float(row.size),
                "timestamp": row.timestamp,
                "trader_tier": row.trader_tier or "unknown"
            })
        
        return large_trades
    
    async def calculate_whale_flows(
        self,
        market_id: str,
        window_minutes: int = 60
    ) -> Dict:
        """
        Calculate whale-specific flow metrics.
        
        Args:
            market_id: Market ID to analyze
            window_minutes: Time window in minutes
            
        Returns:
            Dict with whale flow metrics
        """
        cutoff_time = datetime.utcnow() - timedelta(minutes=window_minutes)
        
        query = text("""
            SELECT 
                SUM(CASE WHEN t.side = 'BUY' THEN t.quantity * t.price ELSE 0 END) as whale_buy,
                SUM(CASE WHEN t.side = 'SELL' THEN t.quantity * t.price ELSE 0 END) as whale_sell,
                COUNT(DISTINCT tp.trader_id) as whale_count,
                AVG(tp.win_rate) as avg_whale_win_rate
            FROM trades t
            JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
            WHERE t.market_id = :market_id
              AND t.timestamp >= :cutoff_time
              AND tp.trader_tier = 'whale'
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time
        })
        row = result.fetchone()
        
        if not row or row.whale_count == 0:
            return {
                "whale_buy_volume": 0.0,
                "whale_sell_volume": 0.0,
                "whale_net_flow": 0.0,
                "whale_imbalance": 0.0,
                "whale_count": 0,
                "avg_whale_win_rate": None
            }
        
        whale_buy = Decimal(str(row.whale_buy or 0))
        whale_sell = Decimal(str(row.whale_sell or 0))
        whale_total = whale_buy + whale_sell
        whale_net = whale_buy - whale_sell
        
        whale_imbalance = 0.0
        if whale_total > 0:
            whale_imbalance = float(whale_net / whale_total)
        
        return {
            "whale_buy_volume": float(whale_buy),
            "whale_sell_volume": float(whale_sell),
            "whale_net_flow": float(whale_net),
            "whale_imbalance": whale_imbalance,
            "whale_count": row.whale_count,
            "avg_whale_win_rate": float(row.avg_whale_win_rate) if row.avg_whale_win_rate else None
        }
    
    async def analyze_orderbook_pressure(
        self,
        market_id: str,
        outcome_id: str
    ) -> OrderbookPressure:
        """
        Analyze orderbook pressure from latest snapshot.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            OrderbookPressure metrics
        """
        # Get latest orderbook snapshot (use best_bid_size/best_ask_size; table has no bid_depth/ask_depth)
        query = text("""
            SELECT 
                best_bid_size as bid_depth,
                best_ask_size as ask_depth,
                best_bid_price,
                best_ask_price,
                spread,
                timestamp
            FROM orderbook_snapshots
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
            ORDER BY timestamp DESC
            LIMIT 1
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id
        })
        row = result.fetchone()
        
        if not row:
            self.logger.warning("no_orderbook_data", market_id=market_id, outcome_id=outcome_id)
            return OrderbookPressure(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.utcnow()
            )
        
        bid_depth = Decimal(str(row.bid_depth or 0))
        ask_depth = Decimal(str(row.ask_depth or 0))
        total_depth = bid_depth + ask_depth
        
        # Calculate imbalance
        imbalance = 0.0
        if total_depth > 0:
            imbalance = float((bid_depth - ask_depth) / total_depth)
        
        # Calculate spread in basis points
        spread_bps = None
        if row.best_bid_price and row.best_ask_price and row.best_bid_price > 0:
            spread = Decimal(str(row.spread or 0))
            spread_bps = int(spread / Decimal(str(row.best_bid_price)) * 10000)
        
        return OrderbookPressure(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=row.timestamp,
            bid_depth=bid_depth,
            ask_depth=ask_depth,
            total_depth=total_depth,
            imbalance=imbalance,
            best_bid=Decimal(str(row.best_bid_price)) if row.best_bid_price else None,
            best_ask=Decimal(str(row.best_ask_price)) if row.best_ask_price else None,
            spread=Decimal(str(row.spread)) if row.spread else None,
            spread_bps=spread_bps
        )
    
    async def calculate_and_store_flow_metrics(
        self,
        market_id: str,
        outcome_id: str,
        interval_minutes: int = 5
    ) -> FlowMetrics:
        """
        Calculate comprehensive flow metrics and store in database.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            interval_minutes: Aggregation window (default: 5 minutes)
            
        Returns:
            Calculated FlowMetrics
        """
        cutoff_time = datetime.utcnow() - timedelta(minutes=interval_minutes)
        
        # Calculate trade-based metrics
        trade_query = text("""
            SELECT 
                SUM(CASE WHEN side = 'BUY' THEN quantity * price ELSE 0 END) as buy_volume,
                SUM(CASE WHEN side = 'SELL' THEN quantity * price ELSE 0 END) as sell_volume,
                COUNT(*) as trade_count,
                PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY quantity * price) as p25,
                PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY quantity * price) as p75,
                PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY quantity * price) as p90
            FROM trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff_time
        """)
        
        result = await self.session.execute(trade_query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        trade_row = result.fetchone()
        
        if not trade_row or trade_row.trade_count == 0:
            return FlowMetrics(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.utcnow()
            )
        
        # Calculate volumes and imbalance
        buy_vol = Decimal(str(trade_row.buy_volume or 0))
        sell_vol = Decimal(str(trade_row.sell_volume or 0))
        total_vol = buy_vol + sell_vol
        net_flow = buy_vol - sell_vol
        
        flow_imbalance = 0.0
        if total_vol > 0:
            flow_imbalance = float(net_flow / total_vol)
        
        # Get whale flows
        whale_flows = await self.calculate_whale_flows(market_id, interval_minutes)
        
        # Get orderbook pressure
        ob_pressure = await self.analyze_orderbook_pressure(market_id, outcome_id)
        
        # Build metrics
        metrics = FlowMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.utcnow(),
            buy_volume=buy_vol,
            sell_volume=sell_vol,
            total_volume=total_vol,
            net_flow=net_flow,
            flow_imbalance=flow_imbalance,
            whale_buy_volume=Decimal(str(whale_flows["whale_buy_volume"])),
            whale_sell_volume=Decimal(str(whale_flows["whale_sell_volume"])),
            whale_net_flow=Decimal(str(whale_flows["whale_net_flow"])),
            whale_imbalance=whale_flows["whale_imbalance"],
            orderbook_imbalance=ob_pressure.imbalance,
            bid_depth=ob_pressure.bid_depth,
            ask_depth=ob_pressure.ask_depth,
            spread_bps=ob_pressure.spread_bps
        )
        
        # Store in database
        await self._save_flow_metrics(metrics, interval_minutes)
        
        return metrics
    
    async def _save_flow_metrics(self, metrics: FlowMetrics, interval_minutes: int) -> None:
        """Save flow metrics to database."""
        query = text("""
            INSERT INTO market_flow_metrics (
                market_id, outcome_id, timestamp,
                buy_volume, sell_volume, total_volume, net_flow, flow_imbalance,
                whale_buy_volume, whale_sell_volume, whale_net_flow, whale_imbalance,
                orderbook_imbalance, bid_depth, ask_depth, spread_bps,
                interval_minutes, created_at
            ) VALUES (
                :market_id, :outcome_id, :timestamp,
                :buy_volume, :sell_volume, :total_volume, :net_flow, :flow_imbalance,
                :whale_buy_volume, :whale_sell_volume, :whale_net_flow, :whale_imbalance,
                :orderbook_imbalance, :bid_depth, :ask_depth, :spread_bps,
                :interval_minutes, NOW()
            )
        """)
        
        await self.session.execute(query, {
            "market_id": metrics.market_id,
            "outcome_id": metrics.outcome_id,
            "timestamp": metrics.timestamp,
            "buy_volume": float(metrics.buy_volume),
            "sell_volume": float(metrics.sell_volume),
            "total_volume": float(metrics.total_volume),
            "net_flow": float(metrics.net_flow),
            "flow_imbalance": metrics.flow_imbalance,
            "whale_buy_volume": float(metrics.whale_buy_volume),
            "whale_sell_volume": float(metrics.whale_sell_volume),
            "whale_net_flow": float(metrics.whale_net_flow),
            "whale_imbalance": metrics.whale_imbalance,
            "orderbook_imbalance": metrics.orderbook_imbalance,
            "bid_depth": float(metrics.bid_depth) if metrics.bid_depth else None,
            "ask_depth": float(metrics.ask_depth) if metrics.ask_depth else None,
            "spread_bps": metrics.spread_bps,
            "interval_minutes": interval_minutes
        })
        
        await self.session.commit()
        
        self.logger.info(
            "flow_metrics_saved",
            market_id=metrics.market_id,
            flow_imbalance=metrics.flow_imbalance,
            whale_imbalance=metrics.whale_imbalance
        )
