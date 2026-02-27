"""
Flow Tracker Service.

Tracks order flow and market microstructure for factor analysis.
Analyzes buy/sell pressure, whale flows, and orderbook dynamics.

Key Use Cases:
- Factor Analysis: flow_imbalance_factor, orderbook_pressure_factor
- Whale Tracking: Real-time whale trade detection
- Momentum Strategy: Confirm trends with flow alignment
- Liquidity Analysis: Measure execution costs
- Reverse Line Movement: Detect sharp money via price-flow divergence

Sports Betting Concepts:
- Reverse Line Movement: Price moves opposite to public money flow
  This indicates sharp bettor action (informed money).
- Example: Price goes UP while public is selling = sharps buying
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def round_to_interval(dt: datetime, interval_minutes: int = 5) -> datetime:
    """Round datetime down to interval boundary.

    Prevents duplicate rows in market_flow_metrics by ensuring timestamps
    align with interval boundaries (e.g., 10:20:00, 10:25:00, etc.).

    Args:
        dt: Datetime to round
        interval_minutes: Interval size in minutes (default: 5)

    Returns:
        Datetime rounded down to nearest interval boundary
    """
    total_minutes = dt.hour * 60 + dt.minute
    rounded_minutes = (total_minutes // interval_minutes) * interval_minutes
    return dt.replace(
        hour=rounded_minutes // 60,
        minute=rounded_minutes % 60,
        second=0,
        microsecond=0
    )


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


@dataclass
class ReverseLineMovement:
    """
    Reverse Line Movement detection - a sports betting concept.
    
    Occurs when price moves in the opposite direction of public money flow.
    This is a strong indicator of sharp/informed money action.
    
    Example:
    - Public is selling (negative retail flow)
    - But price is going UP
    - This means sharps are buying heavily enough to move the line
    
    Interpretation:
    - High divergence_strength + positive smart_money_indicator = follow sharps
    """
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Direction analysis
    price_direction: Literal["UP", "DOWN", "FLAT"]
    public_flow_direction: Literal["BUY", "SELL", "NEUTRAL"]
    
    # Metrics
    price_change_pct: float  # Recent price change percentage
    retail_flow_imbalance: float  # -1 to 1 (negative = selling)
    whale_flow_imbalance: float  # -1 to 1 (positive = buying)
    
    # Scores
    divergence_strength: float  # 0-1, how strong is the divergence
    smart_money_indicator: float  # 0-1, likelihood of sharp action
    
    # Context
    is_reverse_movement: bool  # True if price and public flow diverge
    confidence: float  # 0-1, confidence in the signal


@dataclass
class ReverseLineMetrics:
    """Aggregate reverse line movement metrics for a market."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Recent activity
    reverse_movement_count_1h: int = 0
    reverse_movement_count_24h: int = 0
    
    # Current state
    current_divergence: float = 0.0  # -1 to 1
    smart_money_direction: Literal["YES", "NO", "NEUTRAL"] = "NEUTRAL"
    
    # Factor score
    reverse_line_factor: float = 0.0  # 0-1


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

        First tries to read pre-calculated values from market_flow_metrics table
        (populated by OHLCV-based flow calculation). Falls back to calculating
        from trades table if no pre-calculated data exists.

        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            window_minutes: Time window in minutes (default: 60)

        Returns:
            Flow imbalance (-1 to 1, positive = buy pressure)
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)

        # First, try to get pre-calculated flow metrics from market_flow_metrics table
        precalc_query = text("""
            SELECT flow_imbalance
            FROM market_flow_metrics
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff_time
            ORDER BY timestamp DESC
            LIMIT 1
        """)

        result = await self.session.execute(precalc_query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        row = result.fetchone()

        if row and row.flow_imbalance is not None:
            return Decimal(str(row.flow_imbalance))

        # Fall back to calculating from trades table
        trades_query = text("""
            SELECT
                SUM(CASE WHEN side = 'BUY' THEN quantity * price ELSE 0 END) as buy_volume,
                SUM(CASE WHEN side = 'SELL' THEN quantity * price ELSE 0 END) as sell_volume
            FROM trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff_time
        """)

        result = await self.session.execute(trades_query, {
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
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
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
        window_minutes: int = 60,
        outcome_id: Optional[str] = None
    ) -> Dict:
        """
        Calculate whale-specific flow metrics.

        First tries to read pre-calculated values from market_flow_metrics table.
        Falls back to calculating from trades table if no pre-calculated data exists.

        Args:
            market_id: Market ID to analyze
            window_minutes: Time window in minutes
            outcome_id: Optional outcome ID for more specific lookup

        Returns:
            Dict with whale flow metrics
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)

        # First, try to get pre-calculated whale metrics from market_flow_metrics
        if outcome_id:
            precalc_query = text("""
                SELECT whale_buy_volume, whale_sell_volume, whale_net_flow, whale_imbalance
                FROM market_flow_metrics
                WHERE market_id = :market_id
                  AND outcome_id = :outcome_id
                  AND timestamp >= :cutoff_time
                ORDER BY timestamp DESC
                LIMIT 1
            """)
            result = await self.session.execute(precalc_query, {
                "market_id": market_id,
                "outcome_id": outcome_id,
                "cutoff_time": cutoff_time
            })
        else:
            precalc_query = text("""
                SELECT whale_buy_volume, whale_sell_volume, whale_net_flow, whale_imbalance
                FROM market_flow_metrics
                WHERE market_id = :market_id
                  AND timestamp >= :cutoff_time
                ORDER BY timestamp DESC
                LIMIT 1
            """)
            result = await self.session.execute(precalc_query, {
                "market_id": market_id,
                "cutoff_time": cutoff_time
            })

        row = result.fetchone()

        if row and row.whale_imbalance is not None:
            return {
                "whale_buy_volume": float(row.whale_buy_volume or 0),
                "whale_sell_volume": float(row.whale_sell_volume or 0),
                "whale_net_flow": float(row.whale_net_flow or 0),
                "whale_imbalance": float(row.whale_imbalance or 0),
                "whale_count": 0,  # Not available in pre-calculated metrics
                "avg_whale_win_rate": None  # Not available in pre-calculated metrics
            }

        # Fall back to calculating from trades table
        trades_query = text("""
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

        result = await self.session.execute(trades_query, {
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
            # DEBUG level: Expected for most markets since orderbook collection
            # is limited to ~100 high-value markets per cycle (IntelligenceCollector)
            self.logger.debug("no_orderbook_data", market_id=market_id, outcome_id=outcome_id)
            return OrderbookPressure(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.now(timezone.utc)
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
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=interval_minutes)
        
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
            # No trades found - return empty metrics with rounded timestamp
            rounded_timestamp = round_to_interval(datetime.now(timezone.utc), interval_minutes)
            return FlowMetrics(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=rounded_timestamp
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
        
        # Build metrics with rounded timestamp to prevent duplicates
        # BUG FIX: Round timestamp to interval boundary (see docs/bugs/BUG_MARKET_FLOW_METRICS_DATA_BLOAT.md)
        rounded_timestamp = round_to_interval(datetime.now(timezone.utc), interval_minutes)

        metrics = FlowMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=rounded_timestamp,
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
        """Save flow metrics to database with upsert to handle duplicates."""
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
            ON CONFLICT (market_id, outcome_id, timestamp) DO UPDATE SET
                buy_volume = EXCLUDED.buy_volume,
                sell_volume = EXCLUDED.sell_volume,
                total_volume = EXCLUDED.total_volume,
                net_flow = EXCLUDED.net_flow,
                flow_imbalance = EXCLUDED.flow_imbalance,
                whale_buy_volume = EXCLUDED.whale_buy_volume,
                whale_sell_volume = EXCLUDED.whale_sell_volume,
                whale_net_flow = EXCLUDED.whale_net_flow,
                whale_imbalance = EXCLUDED.whale_imbalance,
                orderbook_imbalance = EXCLUDED.orderbook_imbalance,
                bid_depth = EXCLUDED.bid_depth,
                ask_depth = EXCLUDED.ask_depth,
                spread_bps = EXCLUDED.spread_bps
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


class ReverseLineMovementDetector:
    """
    Detects Reverse Line Movement - a sports betting concept for sharp money detection.
    
    Reverse Line Movement occurs when:
    - Price moves in one direction
    - But public/retail money flow is in the opposite direction
    
    This indicates that sharp bettors (informed money) are betting heavily
    enough to move the line despite retail money going the other way.
    
    In sports betting, this is one of the most reliable indicators of
    sharp action. The same principle applies to prediction markets.
    
    Detection Methodology:
    1. Calculate price change over time window
    2. Calculate retail flow (excluding whale trades)
    3. Calculate whale flow separately
    4. Detect divergence between price and retail flow
    5. Confirm with whale flow in same direction as price
    """
    
    def __init__(
        self,
        session: AsyncSession,
        price_change_threshold: float = 0.01,  # 1% minimum price change
        flow_threshold: float = 0.2,  # 20% flow imbalance to count
        whale_size_threshold: float = 1000.0,  # $1000+ = whale trade
        confidence_decay_hours: float = 2.0,  # Signal decay half-life
    ):
        """
        Initialize the ReverseLineMovementDetector.
        
        Args:
            session: Database session
            price_change_threshold: Minimum price change to consider
            flow_threshold: Minimum flow imbalance to count as directional
            whale_size_threshold: Trade size to classify as whale
            confidence_decay_hours: Half-life for signal decay
        """
        self.session = session
        self.price_change_threshold = price_change_threshold
        self.flow_threshold = flow_threshold
        self.whale_size_threshold = whale_size_threshold
        self.confidence_decay_hours = confidence_decay_hours
        self.logger = logger
    
    async def detect_reverse_movement(
        self,
        market_id: str,
        outcome_id: str,
        window_minutes: int = 30
    ) -> Optional[ReverseLineMovement]:
        """
        Detect reverse line movement in the current time window.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            window_minutes: Time window for analysis
            
        Returns:
            ReverseLineMovement if detected, None otherwise
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        
        # Get price change
        price_data = await self._get_price_change(market_id, outcome_id, cutoff_time)
        if not price_data:
            return None
        
        # Get flow data split by retail vs whale
        flow_data = await self._get_flow_by_trader_type(
            market_id, outcome_id, cutoff_time
        )
        if not flow_data:
            return None
        
        # Determine directions
        price_direction = self._classify_direction(price_data["price_change_pct"])
        public_flow_direction = self._classify_flow_direction(flow_data["retail_imbalance"])
        
        # Check for reverse movement
        is_reverse = self._is_reverse_movement(price_direction, public_flow_direction)
        
        # Calculate divergence strength
        divergence_strength = self._calculate_divergence_strength(
            price_data["price_change_pct"],
            flow_data["retail_imbalance"]
        )
        
        # Calculate smart money indicator
        smart_money_indicator = self._calculate_smart_money_indicator(
            price_direction,
            flow_data["whale_imbalance"],
            flow_data["whale_volume_pct"]
        )
        
        # Calculate confidence
        confidence = self._calculate_confidence(
            divergence_strength=divergence_strength,
            smart_money_indicator=smart_money_indicator,
            total_volume=flow_data["total_volume"],
            is_reverse=is_reverse
        )
        
        return ReverseLineMovement(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            price_direction=price_direction,
            public_flow_direction=public_flow_direction,
            price_change_pct=price_data["price_change_pct"],
            retail_flow_imbalance=flow_data["retail_imbalance"],
            whale_flow_imbalance=flow_data["whale_imbalance"],
            divergence_strength=divergence_strength,
            smart_money_indicator=smart_money_indicator,
            is_reverse_movement=is_reverse,
            confidence=confidence
        )
    
    async def _get_price_change(
        self,
        market_id: str,
        outcome_id: str,
        cutoff_time: datetime
    ) -> Optional[Dict]:
        """Get price change over the window."""
        query = text("""
            WITH window_prices AS (
                SELECT 
                    price,
                    timestamp,
                    ROW_NUMBER() OVER (ORDER BY timestamp ASC) as rn_first,
                    ROW_NUMBER() OVER (ORDER BY timestamp DESC) as rn_last
                FROM trades
                WHERE market_id = :market_id
                  AND outcome_id = :outcome_id
                  AND timestamp >= :cutoff_time
            )
            SELECT 
                (SELECT price FROM window_prices WHERE rn_first = 1) as start_price,
                (SELECT price FROM window_prices WHERE rn_last = 1) as end_price
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        row = result.fetchone()
        
        if not row or not row.start_price or not row.end_price:
            return None
        
        start_price = float(row.start_price)
        end_price = float(row.end_price)
        
        if start_price == 0:
            return None
        
        price_change = end_price - start_price
        price_change_pct = price_change / start_price
        
        return {
            "start_price": start_price,
            "end_price": end_price,
            "price_change": price_change,
            "price_change_pct": price_change_pct
        }
    
    async def _get_flow_by_trader_type(
        self,
        market_id: str,
        outcome_id: str,
        cutoff_time: datetime
    ) -> Optional[Dict]:
        """Get flow data split by retail vs whale traders."""
        query = text("""
            WITH trade_flows AS (
                SELECT 
                    t.side,
                    t.quantity * t.price as trade_size,
                    CASE 
                        WHEN t.quantity * t.price >= :whale_threshold THEN 'whale'
                        WHEN tp.trader_tier = 'whale' THEN 'whale'
                        ELSE 'retail'
                    END as trader_type
                FROM trades t
                LEFT JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
                WHERE t.market_id = :market_id
                  AND t.outcome_id = :outcome_id
                  AND t.timestamp >= :cutoff_time
            )
            SELECT 
                -- Retail flows
                SUM(CASE WHEN trader_type = 'retail' AND side = 'BUY' THEN trade_size ELSE 0 END) as retail_buy,
                SUM(CASE WHEN trader_type = 'retail' AND side = 'SELL' THEN trade_size ELSE 0 END) as retail_sell,
                -- Whale flows
                SUM(CASE WHEN trader_type = 'whale' AND side = 'BUY' THEN trade_size ELSE 0 END) as whale_buy,
                SUM(CASE WHEN trader_type = 'whale' AND side = 'SELL' THEN trade_size ELSE 0 END) as whale_sell,
                -- Totals
                SUM(trade_size) as total_volume
            FROM trade_flows
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time,
            "whale_threshold": self.whale_size_threshold
        })
        row = result.fetchone()
        
        if not row or row.total_volume is None or row.total_volume == 0:
            return None
        
        retail_buy = float(row.retail_buy or 0)
        retail_sell = float(row.retail_sell or 0)
        whale_buy = float(row.whale_buy or 0)
        whale_sell = float(row.whale_sell or 0)
        total_volume = float(row.total_volume)
        
        # Calculate imbalances
        retail_total = retail_buy + retail_sell
        whale_total = whale_buy + whale_sell
        
        retail_imbalance = 0.0
        if retail_total > 0:
            retail_imbalance = (retail_buy - retail_sell) / retail_total
        
        whale_imbalance = 0.0
        if whale_total > 0:
            whale_imbalance = (whale_buy - whale_sell) / whale_total
        
        whale_volume_pct = whale_total / total_volume if total_volume > 0 else 0.0
        
        return {
            "retail_buy": retail_buy,
            "retail_sell": retail_sell,
            "retail_imbalance": retail_imbalance,
            "whale_buy": whale_buy,
            "whale_sell": whale_sell,
            "whale_imbalance": whale_imbalance,
            "whale_volume_pct": whale_volume_pct,
            "total_volume": total_volume
        }
    
    def _classify_direction(self, price_change_pct: float) -> Literal["UP", "DOWN", "FLAT"]:
        """Classify price direction."""
        if price_change_pct > self.price_change_threshold:
            return "UP"
        elif price_change_pct < -self.price_change_threshold:
            return "DOWN"
        return "FLAT"
    
    def _classify_flow_direction(self, imbalance: float) -> Literal["BUY", "SELL", "NEUTRAL"]:
        """Classify flow direction."""
        if imbalance > self.flow_threshold:
            return "BUY"
        elif imbalance < -self.flow_threshold:
            return "SELL"
        return "NEUTRAL"
    
    def _is_reverse_movement(
        self,
        price_direction: Literal["UP", "DOWN", "FLAT"],
        flow_direction: Literal["BUY", "SELL", "NEUTRAL"]
    ) -> bool:
        """Check if price and flow are diverging (reverse movement)."""
        # Reverse movement: price and public flow go opposite directions
        if price_direction == "UP" and flow_direction == "SELL":
            return True
        if price_direction == "DOWN" and flow_direction == "BUY":
            return True
        return False
    
    def _calculate_divergence_strength(
        self,
        price_change_pct: float,
        flow_imbalance: float
    ) -> float:
        """
        Calculate divergence strength between price and flow.
        
        Higher when:
        - Price moves strongly in one direction
        - Flow moves strongly in the opposite direction
        """
        # If same direction, no divergence
        if (price_change_pct > 0 and flow_imbalance > 0) or \
           (price_change_pct < 0 and flow_imbalance < 0):
            return 0.0
        
        # Calculate combined strength
        price_strength = min(abs(price_change_pct) / 0.05, 1.0)  # 5% = max
        flow_strength = min(abs(flow_imbalance), 1.0)
        
        # Divergence is the product of both strengths
        divergence = price_strength * flow_strength
        
        return divergence
    
    def _calculate_smart_money_indicator(
        self,
        price_direction: Literal["UP", "DOWN", "FLAT"],
        whale_imbalance: float,
        whale_volume_pct: float
    ) -> float:
        """
        Calculate smart money indicator.
        
        Higher when:
        - Whale flow aligns with price direction
        - Whale volume is significant
        """
        if price_direction == "FLAT":
            return 0.0
        
        # Check if whale flow aligns with price
        price_sign = 1 if price_direction == "UP" else -1
        
        if (whale_imbalance > 0 and price_sign > 0) or \
           (whale_imbalance < 0 and price_sign < 0):
            # Whales are aligned with price movement
            alignment_strength = abs(whale_imbalance)
            volume_factor = min(whale_volume_pct / 0.3, 1.0)  # 30% whale volume = max
            
            return alignment_strength * (0.5 + 0.5 * volume_factor)
        
        return 0.0
    
    def _calculate_confidence(
        self,
        divergence_strength: float,
        smart_money_indicator: float,
        total_volume: float,
        is_reverse: bool
    ) -> float:
        """Calculate overall confidence in the signal."""
        if not is_reverse:
            # Even non-reverse movements can have value if smart money is involved
            return smart_money_indicator * 0.3
        
        # Volume factor
        volume_factor = min(total_volume / 5000.0, 1.0)  # $5000 = max
        
        # Weighted combination
        confidence = (
            divergence_strength * 0.4 +
            smart_money_indicator * 0.4 +
            volume_factor * 0.2
        )
        
        return min(max(confidence, 0.0), 1.0)
    
    async def calculate_reverse_line_factor(
        self,
        market_id: str,
        outcome_id: str
    ) -> float:
        """
        Calculate reverse line factor (0-1) for factor analysis.
        
        Higher score = more reverse line movement activity (sharp money).
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Factor score from 0 (no reverse movement) to 1 (strong activity)
        """
        # Check multiple time windows
        windows = [15, 30, 60, 120]  # minutes
        
        total_score = 0.0
        weights = [0.4, 0.3, 0.2, 0.1]  # More recent = higher weight
        
        for window, weight in zip(windows, weights):
            rlm = await self.detect_reverse_movement(market_id, outcome_id, window)
            
            if rlm and rlm.is_reverse_movement:
                total_score += rlm.confidence * weight
            elif rlm:
                # Even non-reverse, smart money indicator has some value
                total_score += rlm.smart_money_indicator * weight * 0.3
        
        return min(total_score, 1.0)
    
    async def get_reverse_line_metrics(
        self,
        market_id: str,
        outcome_id: str
    ) -> ReverseLineMetrics:
        """
        Get comprehensive reverse line metrics for a market.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            ReverseLineMetrics with all relevant metrics
        """
        # Check multiple time windows
        rlm_15 = await self.detect_reverse_movement(market_id, outcome_id, 15)
        rlm_60 = await self.detect_reverse_movement(market_id, outcome_id, 60)
        
        # Count reverse movements in different periods
        count_1h = 1 if rlm_60 and rlm_60.is_reverse_movement else 0
        
        # Current state
        current_divergence = rlm_15.divergence_strength if rlm_15 else 0.0
        if rlm_15 and rlm_15.price_direction == "DOWN":
            current_divergence = -current_divergence
        
        # Determine smart money direction
        smart_direction: Literal["YES", "NO", "NEUTRAL"] = "NEUTRAL"
        if rlm_15:
            if rlm_15.smart_money_indicator > 0.3:
                smart_direction = "YES" if rlm_15.price_direction == "UP" else "NO"
        
        # Calculate factor
        factor = await self.calculate_reverse_line_factor(market_id, outcome_id)
        
        return ReverseLineMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            reverse_movement_count_1h=count_1h,
            reverse_movement_count_24h=0,  # Would need historical tracking
            current_divergence=current_divergence,
            smart_money_direction=smart_direction,
            reverse_line_factor=factor
        )
