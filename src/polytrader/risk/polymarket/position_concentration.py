"""
Position Concentration Monitor - Track Position Concentration Risk.

Monitors position concentration at the market level using the
Herfindahl-Hirschman Index (HHI) to assess squeeze and concentration risk.

HHI Interpretation:
- HHI < 0.15: Unconcentrated (many small positions)
- 0.15 <= HHI < 0.25: Moderate concentration
- HHI >= 0.25: Highly concentrated (few large positions)
- HHI = 1.0: Single entity holds everything

High concentration creates:
- Squeeze risk (forced exits cascade)
- Price manipulation risk
- Liquidity risk (hard to exit)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ConcentrationMetrics:
    """Position concentration metrics for a market."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # HHI metrics
    hhi_yes: float  # HHI for YES positions (0-1)
    hhi_no: float  # HHI for NO positions (0-1)
    hhi_total: float  # Combined HHI
    
    # Risk classification
    concentration_level: Literal["LOW", "MODERATE", "HIGH", "EXTREME"]
    
    # Position counts
    yes_position_count: int = 0
    no_position_count: int = 0
    total_position_count: int = 0
    
    # Size metrics
    yes_total_size: float = 0.0
    no_total_size: float = 0.0
    largest_position_size: float = 0.0
    largest_position_pct: float = 0.0
    
    # Top holders
    top_3_pct: float = 0.0  # % held by top 3 holders


@dataclass
class ConcentrationAlert:
    """Alert for dangerous concentration levels."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    alert_level: Literal["WARNING", "HIGH", "CRITICAL"]
    message: str
    
    hhi: float
    affected_side: str  # "YES" or "NO"
    largest_holder_pct: float


class PositionConcentrationMonitor:
    """
    Monitor position concentration at market level for risk management.
    
    Uses Herfindahl-Hirschman Index (HHI) to measure concentration:
    HHI = Σ (position_i / total_positions)^2
    
    Key Applications:
    1. Squeeze Risk Assessment: High concentration = squeeze risk
    2. Liquidity Risk: Concentrated markets harder to exit
    3. Manipulation Detection: Single entity control
    4. Position Limits: Avoid entering concentrated markets
    """
    
    # HHI thresholds
    HHI_LOW = 0.15  # Below this = unconcentrated
    HHI_MODERATE = 0.25  # Below this = moderate
    HHI_HIGH = 0.40  # Below this = high
    # Above 0.40 = extreme
    
    def __init__(
        self,
        session: AsyncSession,
        alert_threshold: float = 0.30,  # Alert when HHI > 0.30
        critical_threshold: float = 0.50,  # Critical when HHI > 0.50
    ):
        """
        Initialize the PositionConcentrationMonitor.
        
        Args:
            session: Database session
            alert_threshold: HHI threshold for alerts
            critical_threshold: HHI threshold for critical alerts
        """
        self.session = session
        self.alert_threshold = alert_threshold
        self.critical_threshold = critical_threshold
        self.logger = logger
    
    async def calculate_concentration_risk(
        self,
        market_id: str,
        outcome_id: str
    ) -> ConcentrationMetrics:
        """
        Calculate concentration risk for a market.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            ConcentrationMetrics with full analysis
        """
        # Get position distribution
        positions = await self._get_position_distribution(market_id, outcome_id)
        
        if not positions:
            return ConcentrationMetrics(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.now(timezone.utc),
                hhi_yes=0.0,
                hhi_no=0.0,
                hhi_total=0.0,
                concentration_level="LOW"
            )
        
        # Separate YES and NO positions
        yes_positions = [(addr, size) for addr, size, direction in positions if direction == "YES"]
        no_positions = [(addr, size) for addr, size, direction in positions if direction == "NO"]
        
        # Calculate HHI for each side
        hhi_yes = self._calculate_hhi([size for _, size in yes_positions])
        hhi_no = self._calculate_hhi([size for _, size in no_positions])
        
        # Combined HHI (weighted by total size)
        yes_total = sum(size for _, size in yes_positions)
        no_total = sum(size for _, size in no_positions)
        total = yes_total + no_total
        
        if total > 0:
            hhi_total = (hhi_yes * yes_total + hhi_no * no_total) / total
        else:
            hhi_total = 0.0
        
        # Determine concentration level
        max_hhi = max(hhi_yes, hhi_no)
        concentration_level = self._classify_concentration(max_hhi)
        
        # Calculate additional metrics
        all_sizes = [size for _, size, _ in positions]
        largest_size = max(all_sizes) if all_sizes else 0
        largest_pct = largest_size / total if total > 0 else 0
        
        # Top 3 holders
        sorted_sizes = sorted(all_sizes, reverse=True)
        top_3_size = sum(sorted_sizes[:3]) if len(sorted_sizes) >= 3 else sum(sorted_sizes)
        top_3_pct = top_3_size / total if total > 0 else 0
        
        return ConcentrationMetrics(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            hhi_yes=hhi_yes,
            hhi_no=hhi_no,
            hhi_total=hhi_total,
            concentration_level=concentration_level,
            yes_position_count=len(yes_positions),
            no_position_count=len(no_positions),
            total_position_count=len(positions),
            yes_total_size=yes_total,
            no_total_size=no_total,
            largest_position_size=largest_size,
            largest_position_pct=largest_pct,
            top_3_pct=top_3_pct
        )
    
    async def _get_position_distribution(
        self,
        market_id: str,
        outcome_id: str
    ) -> List[tuple[str, float, str]]:
        """Get position distribution (address, size, direction)."""
        query = text("""
            SELECT
                trader_address as address,
                SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END) as net_position
            FROM wallet_trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp > NOW() - INTERVAL '30 days'
            GROUP BY trader_address
            HAVING ABS(SUM(CASE WHEN UPPER(side) = 'BUY' THEN size_usd ELSE -size_usd END)) > 10
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id
        })
        
        positions = []
        for row in result.fetchall():
            net_pos = float(row.net_position)
            direction = "YES" if net_pos > 0 else "NO"
            positions.append((row.address, abs(net_pos), direction))
        
        return positions
    
    def _calculate_hhi(self, sizes: List[float]) -> float:
        """
        Calculate Herfindahl-Hirschman Index.
        
        HHI = Σ (position_i / total)^2
        
        Returns value between 0 (perfectly distributed) and 1 (single holder).
        """
        if not sizes:
            return 0.0
        
        total = sum(sizes)
        if total == 0:
            return 0.0
        
        hhi = sum((size / total) ** 2 for size in sizes)
        
        return hhi
    
    def _classify_concentration(
        self,
        hhi: float
    ) -> Literal["LOW", "MODERATE", "HIGH", "EXTREME"]:
        """Classify concentration level based on HHI."""
        if hhi < self.HHI_LOW:
            return "LOW"
        elif hhi < self.HHI_MODERATE:
            return "MODERATE"
        elif hhi < self.HHI_HIGH:
            return "HIGH"
        else:
            return "EXTREME"
    
    async def get_concentration_by_side(
        self,
        market_id: str,
        outcome_id: str
    ) -> tuple[float, float]:
        """
        Get concentration metrics for YES and NO sides separately.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            Tuple of (HHI_YES, HHI_NO)
        """
        metrics = await self.calculate_concentration_risk(market_id, outcome_id)
        return (metrics.hhi_yes, metrics.hhi_no)
    
    async def check_for_alerts(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[ConcentrationAlert]:
        """
        Check if concentration levels warrant an alert.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            ConcentrationAlert if threshold exceeded, None otherwise
        """
        metrics = await self.calculate_concentration_risk(market_id, outcome_id)
        
        # Check each side
        alerts_to_check = [
            ("YES", metrics.hhi_yes),
            ("NO", metrics.hhi_no),
        ]
        
        for side, hhi in alerts_to_check:
            if hhi >= self.critical_threshold:
                return ConcentrationAlert(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timestamp=datetime.now(timezone.utc),
                    alert_level="CRITICAL",
                    message=f"CRITICAL concentration on {side} side: HHI = {hhi:.2f}",
                    hhi=hhi,
                    affected_side=side,
                    largest_holder_pct=metrics.largest_position_pct
                )
            elif hhi >= self.alert_threshold:
                return ConcentrationAlert(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    timestamp=datetime.now(timezone.utc),
                    alert_level="HIGH",
                    message=f"High concentration on {side} side: HHI = {hhi:.2f}",
                    hhi=hhi,
                    affected_side=side,
                    largest_holder_pct=metrics.largest_position_pct
                )
        
        return None
    
    def should_avoid_market(
        self,
        metrics: ConcentrationMetrics,
        max_hhi: float = 0.40
    ) -> tuple[bool, str]:
        """
        Determine if a market should be avoided due to concentration.
        
        Args:
            metrics: Concentration metrics
            max_hhi: Maximum acceptable HHI
            
        Returns:
            Tuple of (should_avoid, reason)
        """
        if metrics.concentration_level == "EXTREME":
            return True, f"Extreme concentration (HHI={max(metrics.hhi_yes, metrics.hhi_no):.2f})"
        
        if max(metrics.hhi_yes, metrics.hhi_no) > max_hhi:
            return True, f"HHI exceeds threshold ({max_hhi})"
        
        if metrics.largest_position_pct > 0.50:
            return True, f"Single entity holds {metrics.largest_position_pct:.0%} of positions"
        
        if metrics.top_3_pct > 0.80:
            return True, f"Top 3 holders control {metrics.top_3_pct:.0%} of positions"
        
        return False, "Concentration within acceptable limits"
