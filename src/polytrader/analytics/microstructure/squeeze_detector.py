"""
Squeeze Detector - Detect Short/Long Squeeze Conditions.

A squeeze occurs when:
- Short Squeeze: Heavy NO positions + buying pressure forces prices up
- Long Squeeze: Heavy YES positions + selling pressure forces prices down

In prediction markets:
- "Short" = holding NO tokens (betting against)
- "Long" = holding YES tokens (betting for)

Squeeze mechanics:
1. Concentrated positions in one direction
2. Price moves against those positions
3. Forced exits (stop losses, margin calls) accelerate the move
4. Creates self-reinforcing price cascade

Detection:
- Position concentration analysis
- Price velocity against majority position
- Liquidity imbalance
- Order flow toxicity
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class SqueezeSignal:
    """
    Detected squeeze signal indicating forced position exits.
    
    A squeeze is dangerous if you're on the wrong side,
    but profitable if you're on the right side.
    """
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Squeeze type
    squeeze_type: Literal["SHORT", "LONG"]  # SHORT = NO holders squeezed, LONG = YES holders
    
    # Intensity and expectations
    intensity: float  # 0-1, how severe is the squeeze
    estimated_move: float  # Expected price move (positive = up)
    time_horizon_hours: float  # Expected duration
    
    # Trigger conditions
    trigger_price: Optional[float] = None  # Price that would trigger cascade
    confidence: float = 0.0  # Confidence in the signal
    
    # Supporting evidence
    position_concentration: float = 0.0  # How concentrated are positions
    price_velocity: float = 0.0  # Current price velocity
    liquidity_imbalance: float = 0.0  # Orderbook imbalance


@dataclass
class CascadeRisk:
    """
    Liquidation cascade risk assessment.
    
    A cascade occurs when forced exits trigger more forced exits,
    creating a self-reinforcing price spiral.
    """
    market_id: str
    timestamp: datetime
    
    # Risk level
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    risk_score: float  # 0-1
    
    # Cascade details
    estimated_cascade_size: float  # Estimated $ at risk of liquidation
    trigger_price: float  # Price that would trigger cascades
    affected_positions: int  # Number of positions at risk
    
    # Warning
    warning_message: Optional[str] = None


@dataclass
class Position:
    """Position data for squeeze analysis."""
    address: str
    market_id: str
    outcome_id: str
    size: float  # Dollar amount
    direction: str  # "YES" or "NO"
    entry_price: float
    unrealized_pnl: float = 0.0


class SqueezeDetector:
    """
    Detect short/long squeeze conditions in prediction markets.
    
    Squeeze Detection Methodology:
    1. Analyze position distribution (who holds what)
    2. Calculate position concentration (HHI)
    3. Monitor price velocity against majority
    4. Check liquidity to absorb exits
    5. Estimate squeeze intensity and duration
    
    Trading Implications:
    - If squeeze detected and you're WITH the squeeze: ride it
    - If squeeze detected and you're AGAINST: exit immediately
    - Don't enter new positions against a squeeze in progress
    """
    
    def __init__(
        self,
        session: AsyncSession,
        position_concentration_threshold: float = 0.3,  # 30% concentration triggers alert
        price_velocity_threshold: float = 0.02,  # 2% per hour
        min_position_count: int = 5,  # Minimum positions for analysis
    ):
        """
        Initialize the SqueezeDetector.
        
        Args:
            session: Database session
            position_concentration_threshold: HHI threshold for concern
            price_velocity_threshold: Price velocity to indicate squeeze
            min_position_count: Minimum positions for valid analysis
        """
        self.session = session
        self.position_concentration_threshold = position_concentration_threshold
        self.price_velocity_threshold = price_velocity_threshold
        self.min_position_count = min_position_count
        self.logger = logger
    
    async def detect_squeeze(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[SqueezeSignal]:
        """
        Detect squeeze conditions for a market.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            SqueezeSignal if squeeze detected, None otherwise
        """
        # Get position distribution
        positions = await self._get_position_distribution(market_id, outcome_id)
        
        if len(positions) < self.min_position_count:
            return None
        
        # Calculate position concentration
        concentration_yes, concentration_no = self._calculate_concentration(positions)
        
        # Get price velocity
        price_velocity = await self._get_price_velocity(market_id, outcome_id)
        
        # Get liquidity imbalance
        liquidity_imbalance = await self._get_liquidity_imbalance(market_id, outcome_id)
        
        # Determine if squeeze is occurring
        squeeze_signal = self._analyze_squeeze_conditions(
            market_id=market_id,
            outcome_id=outcome_id,
            concentration_yes=concentration_yes,
            concentration_no=concentration_no,
            price_velocity=price_velocity,
            liquidity_imbalance=liquidity_imbalance
        )
        
        return squeeze_signal
    
    async def _get_position_distribution(
        self,
        market_id: str,
        outcome_id: str
    ) -> List[Position]:
        """Get current position distribution for a market."""
        # Query positions (simplified - real implementation would use actual position table)
        query = text("""
            SELECT
                trader_address as address,
                SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END) as net_position,
                AVG(price) as avg_price
            FROM wallet_trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp > NOW() - INTERVAL '7 days'
            GROUP BY trader_address
            HAVING ABS(SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END)) > 10
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id
        })
        rows = result.fetchall()
        
        positions = []
        for row in rows:
            net_pos = float(row.net_position)
            positions.append(Position(
                address=row.address,
                market_id=market_id,
                outcome_id=outcome_id,
                size=abs(net_pos),
                direction="YES" if net_pos > 0 else "NO",
                entry_price=float(row.avg_price)
            ))
        
        return positions
    
    def _calculate_concentration(
        self,
        positions: List[Position]
    ) -> tuple[float, float]:
        """
        Calculate Herfindahl-Hirschman Index for position concentration.
        
        HHI = sum of (position_size / total_size)^2
        HHI = 1.0 means one entity holds everything
        HHI close to 0 means very distributed
        """
        yes_positions = [p for p in positions if p.direction == "YES"]
        no_positions = [p for p in positions if p.direction == "NO"]
        
        def calculate_hhi(pos_list: List[Position]) -> float:
            if not pos_list:
                return 0.0
            
            total_size = sum(p.size for p in pos_list)
            if total_size == 0:
                return 0.0
            
            hhi = sum((p.size / total_size) ** 2 for p in pos_list)
            return hhi
        
        return calculate_hhi(yes_positions), calculate_hhi(no_positions)
    
    async def _get_price_velocity(
        self,
        market_id: str,
        outcome_id: str,
        window_hours: int = 4
    ) -> float:
        """Get recent price velocity (change per hour)."""
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=window_hours)
        
        query = text("""
            WITH price_window AS (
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
                (SELECT price FROM price_window WHERE rn_first = 1) as start_price,
                (SELECT price FROM price_window WHERE rn_last = 1) as end_price,
                (SELECT timestamp FROM price_window WHERE rn_first = 1) as start_time,
                (SELECT timestamp FROM price_window WHERE rn_last = 1) as end_time
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        row = result.fetchone()
        
        if not row or not row.start_price or not row.end_price:
            return 0.0
        
        time_diff_hours = (row.end_time - row.start_time).total_seconds() / 3600
        if time_diff_hours < 0.1:
            return 0.0
        
        price_change = float(row.end_price) - float(row.start_price)
        velocity = price_change / time_diff_hours
        
        return velocity
    
    async def _get_liquidity_imbalance(
        self,
        market_id: str,
        outcome_id: str
    ) -> float:
        """Get orderbook liquidity imbalance."""
        query = text("""
            SELECT 
                best_bid_size as bid_depth,
                best_ask_size as ask_depth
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
        
        if not row or not row.bid_depth or not row.ask_depth:
            return 0.0
        
        bid = float(row.bid_depth)
        ask = float(row.ask_depth)
        total = bid + ask
        
        if total == 0:
            return 0.0
        
        # Positive = more bids (buying pressure), negative = more asks (selling)
        imbalance = (bid - ask) / total
        
        return imbalance
    
    def _analyze_squeeze_conditions(
        self,
        market_id: str,
        outcome_id: str,
        concentration_yes: float,
        concentration_no: float,
        price_velocity: float,
        liquidity_imbalance: float
    ) -> Optional[SqueezeSignal]:
        """Analyze conditions to determine if squeeze is occurring."""
        # Determine dominant position side
        more_concentrated_side = "YES" if concentration_yes > concentration_no else "NO"
        max_concentration = max(concentration_yes, concentration_no)
        
        # Check if concentration is high enough to be concerning
        if max_concentration < self.position_concentration_threshold:
            return None
        
        # Determine squeeze type based on price direction vs. majority position
        # Short squeeze: NO holders concentrated, price going UP
        # Long squeeze: YES holders concentrated, price going DOWN
        
        squeeze_type: Optional[Literal["SHORT", "LONG"]] = None
        
        if more_concentrated_side == "NO" and price_velocity > self.price_velocity_threshold:
            squeeze_type = "SHORT"  # NO holders being squeezed (price rising)
        elif more_concentrated_side == "YES" and price_velocity < -self.price_velocity_threshold:
            squeeze_type = "LONG"  # YES holders being squeezed (price falling)
        
        if not squeeze_type:
            return None
        
        # Calculate intensity
        intensity = self.calculate_squeeze_intensity(
            max_concentration, abs(price_velocity), abs(liquidity_imbalance)
        )
        
        # Estimate move size
        estimated_move = self._estimate_squeeze_move(
            squeeze_type, max_concentration, liquidity_imbalance
        )
        
        # Calculate confidence
        confidence = self._calculate_squeeze_confidence(
            max_concentration, abs(price_velocity), abs(liquidity_imbalance)
        )
        
        self.logger.warning(
            "squeeze_detected",
            market_id=market_id,
            squeeze_type=squeeze_type,
            intensity=intensity,
            concentration=max_concentration,
            velocity=price_velocity
        )
        
        return SqueezeSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            squeeze_type=squeeze_type,
            intensity=intensity,
            estimated_move=estimated_move,
            time_horizon_hours=4.0,  # Default 4-hour horizon
            confidence=confidence,
            position_concentration=max_concentration,
            price_velocity=price_velocity,
            liquidity_imbalance=liquidity_imbalance
        )
    
    def calculate_squeeze_intensity(
        self,
        position_concentration: float,
        price_velocity: float,
        liquidity_imbalance: float
    ) -> float:
        """
        Calculate squeeze intensity (0-1).
        
        Higher intensity when:
        - More concentrated positions
        - Faster price movement
        - Greater liquidity imbalance
        """
        # Normalize each component to 0-1
        conc_score = min(position_concentration / 0.5, 1.0)  # 50% HHI = max
        vel_score = min(price_velocity / 0.05, 1.0)  # 5% per hour = max
        liq_score = min(abs(liquidity_imbalance) / 0.8, 1.0)  # 80% imbalance = max
        
        # Weighted combination
        intensity = (
            conc_score * 0.4 +
            vel_score * 0.35 +
            liq_score * 0.25
        )
        
        return min(intensity, 1.0)
    
    def _estimate_squeeze_move(
        self,
        squeeze_type: str,
        concentration: float,
        liquidity_imbalance: float
    ) -> float:
        """Estimate expected price move from squeeze."""
        # Base move proportional to concentration
        base_move = concentration * 0.2  # Up to 20% move
        
        # Adjust for liquidity (low liquidity = bigger moves)
        liquidity_factor = 1 + abs(liquidity_imbalance)
        
        move = base_move * liquidity_factor
        
        # Direction
        if squeeze_type == "SHORT":
            return move  # Price goes up
        else:
            return -move  # Price goes down
    
    def _calculate_squeeze_confidence(
        self,
        concentration: float,
        velocity: float,
        liquidity_imbalance: float
    ) -> float:
        """Calculate confidence in squeeze detection."""
        # Each factor contributes to confidence
        conc_conf = min(concentration / 0.4, 1.0) * 0.4
        vel_conf = min(velocity / 0.03, 1.0) * 0.35
        liq_conf = min(abs(liquidity_imbalance) / 0.5, 1.0) * 0.25
        
        return conc_conf + vel_conf + liq_conf


class LiquidationCascadeDetector:
    """
    Detect potential liquidation cascades.
    
    A cascade occurs when:
    1. Price moves against concentrated positions
    2. Some positions hit stop losses or are liquidated
    3. The selling pressure from exits pushes price further
    4. More positions are liquidated, creating a spiral
    
    This is particularly dangerous in low-liquidity markets.
    """
    
    def __init__(
        self,
        session: AsyncSession,
        cascade_threshold: float = 0.3,  # 30% of positions at risk = high risk
    ):
        """
        Initialize the LiquidationCascadeDetector.
        
        Args:
            session: Database session
            cascade_threshold: Fraction of positions at risk for "high" risk
        """
        self.session = session
        self.cascade_threshold = cascade_threshold
        self.logger = logger
    
    async def detect_cascade_risk(
        self,
        market_id: str,
        outcome_id: str,
        current_price: float
    ) -> CascadeRisk:
        """
        Detect potential liquidation cascade risk.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            current_price: Current market price
            
        Returns:
            CascadeRisk assessment
        """
        # Get position distribution
        positions = await self._get_positions_with_entry_prices(market_id, outcome_id)
        
        if not positions:
            return CascadeRisk(
                market_id=market_id,
                timestamp=datetime.now(timezone.utc),
                risk_level="LOW",
                risk_score=0.0,
                estimated_cascade_size=0.0,
                trigger_price=current_price,
                affected_positions=0
            )
        
        # Analyze positions at risk
        at_risk_positions = self._identify_at_risk_positions(positions, current_price)
        
        # Calculate cascade metrics
        total_size = sum(p.size for p in positions)
        at_risk_size = sum(p.size for p in at_risk_positions)
        
        risk_ratio = at_risk_size / total_size if total_size > 0 else 0
        
        # Determine risk level
        if risk_ratio >= 0.5:
            risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "CRITICAL"
        elif risk_ratio >= 0.3:
            risk_level = "HIGH"
        elif risk_ratio >= 0.15:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"
        
        # Find trigger price (where cascade would start)
        trigger_price = self._find_trigger_price(at_risk_positions, current_price)
        
        # Warning message
        warning = None
        if risk_level in ["HIGH", "CRITICAL"]:
            warning = f"{risk_level} cascade risk: {len(at_risk_positions)} positions (${at_risk_size:,.0f}) at risk"
        
        self.logger.info(
            "cascade_risk_assessed",
            market_id=market_id,
            risk_level=risk_level,
            risk_ratio=risk_ratio,
            at_risk_count=len(at_risk_positions),
            at_risk_size=at_risk_size
        )
        
        return CascadeRisk(
            market_id=market_id,
            timestamp=datetime.now(timezone.utc),
            risk_level=risk_level,
            risk_score=risk_ratio,
            estimated_cascade_size=at_risk_size,
            trigger_price=trigger_price,
            affected_positions=len(at_risk_positions),
            warning_message=warning
        )
    
    async def _get_positions_with_entry_prices(
        self,
        market_id: str,
        outcome_id: str
    ) -> List[Position]:
        """Get positions with estimated entry prices."""
        query = text("""
            SELECT
                trader_address as address,
                SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END) as net_position,
                -- Estimate entry price as VWAP of buys
                SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE 0 END) /
                    NULLIF(SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd / NULLIF(price, 0) ELSE 0 END), 0) as entry_price
            FROM wallet_trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp > NOW() - INTERVAL '30 days'
            GROUP BY trader_address
            HAVING ABS(SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END)) > 50
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id
        })
        
        positions = []
        for row in result.fetchall():
            net_pos = float(row.net_position)
            entry_price = float(row.entry_price) if row.entry_price else 0.5
            
            positions.append(Position(
                address=row.address,
                market_id=market_id,
                outcome_id=outcome_id,
                size=abs(net_pos),
                direction="YES" if net_pos > 0 else "NO",
                entry_price=entry_price
            ))
        
        return positions
    
    def _identify_at_risk_positions(
        self,
        positions: List[Position],
        current_price: float,
        loss_threshold: float = 0.20  # 20% loss = at risk
    ) -> List[Position]:
        """Identify positions that are underwater and at risk of liquidation."""
        at_risk = []
        
        for pos in positions:
            # Calculate unrealized P&L
            if pos.direction == "YES":
                pnl_pct = (current_price - pos.entry_price) / pos.entry_price if pos.entry_price > 0 else 0
            else:
                pnl_pct = (pos.entry_price - current_price) / pos.entry_price if pos.entry_price > 0 else 0
            
            # Position is at risk if underwater by more than threshold
            if pnl_pct < -loss_threshold:
                pos.unrealized_pnl = pnl_pct * pos.size
                at_risk.append(pos)
        
        return at_risk
    
    def _find_trigger_price(
        self,
        at_risk_positions: List[Position],
        current_price: float
    ) -> float:
        """Find price that would trigger cascade liquidations."""
        if not at_risk_positions:
            return current_price
        
        # Find the entry prices of at-risk positions
        # The cascade starts when price crosses these levels
        trigger_prices = []
        
        for pos in at_risk_positions:
            # Stop loss typically 20-30% from entry
            if pos.direction == "YES":
                trigger = pos.entry_price * 0.75  # 25% stop loss
            else:
                trigger = pos.entry_price * 1.25
            trigger_prices.append(trigger)
        
        # Cascade trigger is the cluster of stop losses
        if trigger_prices:
            return sum(trigger_prices) / len(trigger_prices)
        
        return current_price
