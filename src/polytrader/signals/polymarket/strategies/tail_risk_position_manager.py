"""
Tail Risk Position Manager - Optionality-Based Exit Framework.

This module provides the integration between ThetaDecayManager and the trading loop.
It replaces price-based exits with optionality-based exits following Taleb principles.

Key Functions:
1. Review existing tail positions for exit decisions
2. Check portfolio-level bleed before adding new positions
3. Provide exit recommendations based on optionality, not price
4. Track and report theta decay across the portfolio

Usage:
    # In trading loop
    manager = TailRiskPositionManager(session, theta_decay_manager)
    
    # Before adding new tail position
    can_add, reason = await manager.can_add_tail_position(signal, portfolio)
    
    # Periodic position review (every hour or daily)
    exits = await manager.review_tail_positions(portfolio)
    for exit_rec in exits:
        await execute_exit(exit_rec)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, RiskControl
from polytrader.core.types import RiskControlType, RiskControlStatus
from polytrader.portfolio.theta_decay_manager import (
    ThetaDecayManager,
    Position as ThetaPosition,
    ThetaAnalysis,
    PortfolioThetaMetrics,
)
from polytrader.analytics.options_analogs.greeks_calculator import GreeksCalculator

logger = get_logger(__name__)


@dataclass
class TailExitRecommendation:
    """Exit recommendation for a tail position."""
    position_id: str
    market_id: str
    outcome_id: str
    
    # Decision
    should_exit: bool
    exit_urgency: str  # "IMMEDIATE", "TODAY", "SOON", "MONITOR"
    exit_reason: str
    
    # Analysis
    optionality_remaining: float
    theta_to_optionality_ratio: float
    expected_daily_bleed: float
    days_held: int
    days_to_resolution: float
    
    # Context
    position_size: float
    current_price: float
    unrealized_pnl: float
    
    @property
    def priority_score(self) -> float:
        """Higher score = more urgent to exit."""
        urgency_map = {"IMMEDIATE": 4, "TODAY": 3, "SOON": 2, "MONITOR": 1}
        base = urgency_map.get(self.exit_urgency, 0)
        # Add penalty for low optionality ratio
        return base + (1 / max(self.theta_to_optionality_ratio, 0.1))


@dataclass
class PortfolioBleedStatus:
    """Current portfolio bleed status."""
    timestamp: datetime
    
    # Bleed metrics
    daily_bleed_dollars: float
    daily_bleed_pct: float
    weekly_bleed_dollars: float
    
    # Thresholds
    within_daily_limit: bool
    within_weekly_limit: bool
    bleed_headroom: float  # How much more bleed we can add
    
    # Position breakdown
    total_tail_positions: int
    total_tail_value: float
    positions_above_theta_threshold: int
    
    # Alert
    alert_level: str  # "OK", "WARNING", "CRITICAL"
    alert_message: Optional[str] = None


class TailRiskPositionManager:
    """
    Manages tail risk positions using optionality-based exit decisions.
    
    Key Principles (Spitznagel/Taleb):
    1. NEVER exit based on price decline alone
    2. Exit when: optionality value < expected theta cost to resolution
    3. Monitor portfolio-level bleed to stay within risk limits
    4. Accept consistent small losses for occasional large gains
    """
    
    def __init__(
        self,
        session: AsyncSession,
        theta_decay_manager: Optional[ThetaDecayManager] = None,
        greeks_calculator: Optional[GreeksCalculator] = None,
        # Thresholds
        max_daily_bleed_pct: float = 0.002,  # 0.2% max daily bleed
        max_weekly_bleed_pct: float = 0.01,  # 1% max weekly bleed
        bleed_warning_threshold: float = 0.0015,  # Warn at 0.15%
        min_optionality_theta_ratio: float = 5.0,  # Exit when ratio < 5
        # Review settings
        review_interval_hours: int = 4,  # Review every 4 hours
        exit_buffer_days: float = 2.0,  # Exit this many days before resolution
    ):
        """
        Initialize the TailRiskPositionManager.
        
        Args:
            session: Database session
            theta_decay_manager: ThetaDecayManager instance (created if not provided)
            greeks_calculator: GreeksCalculator instance (created if not provided)
            max_daily_bleed_pct: Maximum daily theta bleed as % of capital
            max_weekly_bleed_pct: Maximum weekly theta bleed
            bleed_warning_threshold: Threshold for bleed warnings
            min_optionality_theta_ratio: Minimum ratio to keep holding
            review_interval_hours: How often to review positions
            exit_buffer_days: Days before resolution to exit
        """
        self.session = session
        self.theta_manager = theta_decay_manager or ThetaDecayManager(
            max_daily_bleed_pct=max_daily_bleed_pct,
            max_weekly_bleed_pct=max_weekly_bleed_pct,
            min_optionality_theta_ratio=min_optionality_theta_ratio,
        )
        self.greeks_calculator = greeks_calculator or GreeksCalculator()
        
        self.max_daily_bleed_pct = max_daily_bleed_pct
        self.max_weekly_bleed_pct = max_weekly_bleed_pct
        self.bleed_warning_threshold = bleed_warning_threshold
        self.min_optionality_theta_ratio = min_optionality_theta_ratio
        self.review_interval_hours = review_interval_hours
        self.exit_buffer_days = exit_buffer_days
        
        self.logger = logger
        self._last_review_time: Optional[datetime] = None
    
    async def can_add_tail_position(
        self,
        signal: Signal,
        current_positions: List[Dict[str, Any]],
        total_capital: float,
        proposed_size: float,
    ) -> Tuple[bool, str]:
        """
        Check if we can add a new tail position given portfolio bleed limits.
        
        Args:
            signal: Proposed signal
            current_positions: Existing positions
            total_capital: Total portfolio capital
            proposed_size: Proposed position size in dollars
            
        Returns:
            Tuple of (can_add: bool, reason: str)
        """
        try:
            # Convert positions to theta format
            theta_positions = self._convert_to_theta_positions(current_positions)
            
            # Calculate current portfolio bleed
            current_metrics = self.theta_manager.calculate_portfolio_theta(
                theta_positions, total_capital
            )
            
            # Estimate bleed from new position
            tail_price = float(signal.metadata.get("tail_price", 0.05)) if signal.metadata else 0.05
            time_to_res = float(signal.metadata.get("time_to_resolution_days", 30)) if signal.metadata else 30
            
            greeks = self.greeks_calculator.calculate_greeks(
                current_price=tail_price,
                time_to_resolution_days=time_to_res
            )
            proposed_daily_theta = abs(greeks.theta) * proposed_size
            
            # Check if adding would exceed limits
            new_daily_bleed = current_metrics.total_daily_theta + proposed_daily_theta
            new_bleed_pct = new_daily_bleed / total_capital if total_capital > 0 else 0
            
            if new_bleed_pct > self.max_daily_bleed_pct:
                return False, (
                    f"Would exceed daily bleed limit: "
                    f"current {current_metrics.theta_to_capital_ratio:.3%} + "
                    f"proposed {proposed_daily_theta / total_capital:.3%} = "
                    f"{new_bleed_pct:.3%} > max {self.max_daily_bleed_pct:.3%}"
                )
            
            if new_bleed_pct > self.bleed_warning_threshold:
                self.logger.warning(
                    "tail_position_near_bleed_limit",
                    current_bleed_pct=current_metrics.theta_to_capital_ratio,
                    proposed_bleed_pct=proposed_daily_theta / total_capital,
                    new_bleed_pct=new_bleed_pct,
                    max_bleed_pct=self.max_daily_bleed_pct,
                )
            
            return True, "Within bleed limits"
            
        except Exception as e:
            self.logger.error("can_add_tail_position_error", error=str(e), exc_info=True)
            # On error, be conservative
            return False, f"Error checking bleed limits: {e}"
    
    async def review_tail_positions(
        self,
        positions: List[Dict[str, Any]],
        total_capital: float,
        force: bool = False,
    ) -> List[TailExitRecommendation]:
        """
        Review all tail positions and return exit recommendations.
        
        This is the CORE function that replaces price-based stop-loss with
        optionality-based exit decisions.
        
        Args:
            positions: List of position dicts
            total_capital: Total portfolio capital
            force: Force review even if not due
            
        Returns:
            List of TailExitRecommendation
        """
        now = datetime.now(timezone.utc)
        
        # Check if review is due
        if not force and self._last_review_time:
            hours_since_review = (now - self._last_review_time).total_seconds() / 3600
            if hours_since_review < self.review_interval_hours:
                self.logger.debug(
                    "skipping_tail_review_not_due",
                    hours_since_review=hours_since_review,
                    interval=self.review_interval_hours,
                )
                return []
        
        self._last_review_time = now
        recommendations = []
        
        # Filter to tail positions only (check metadata)
        tail_positions = [
            p for p in positions
            if self._is_tail_position(p)
        ]
        
        if not tail_positions:
            self.logger.debug("no_tail_positions_to_review")
            return []
        
        self.logger.info(
            "reviewing_tail_positions",
            count=len(tail_positions),
            total_capital=total_capital,
        )
        
        # Convert and analyze each position
        theta_positions = self._convert_to_theta_positions(tail_positions)
        
        for position, theta_pos in zip(tail_positions, theta_positions):
            try:
                analysis = self.theta_manager.analyze_position_theta(theta_pos)
                
                # Determine exit urgency and recommendation
                exit_rec = self._build_exit_recommendation(
                    position=position,
                    theta_pos=theta_pos,
                    analysis=analysis,
                )
                
                if exit_rec.should_exit:
                    recommendations.append(exit_rec)
                    
            except Exception as e:
                self.logger.error(
                    "tail_position_review_error",
                    position_id=position.get("id", "unknown"),
                    error=str(e),
                )
        
        # Sort by priority
        recommendations.sort(key=lambda x: x.priority_score, reverse=True)
        
        self.logger.info(
            "tail_position_review_complete",
            total_reviewed=len(tail_positions),
            exit_recommendations=len(recommendations),
        )
        
        return recommendations
    
    def _build_exit_recommendation(
        self,
        position: Dict[str, Any],
        theta_pos: ThetaPosition,
        analysis: ThetaAnalysis,
    ) -> TailExitRecommendation:
        """Build exit recommendation from analysis."""
        should_exit = analysis.should_exit
        exit_reason = analysis.exit_reason or "Optionality check passed"
        
        # Determine urgency
        if analysis.optionality_to_theta_ratio < 2:
            urgency = "IMMEDIATE"
        elif analysis.optionality_to_theta_ratio < self.min_optionality_theta_ratio:
            urgency = "TODAY"
        elif theta_pos.time_to_resolution_days < self.exit_buffer_days:
            urgency = "TODAY"
            should_exit = True
            exit_reason = f"Resolution in {theta_pos.time_to_resolution_days:.1f} days"
        elif analysis.optionality_to_theta_ratio < self.min_optionality_theta_ratio * 1.5:
            urgency = "SOON"
        else:
            urgency = "MONITOR"
        
        return TailExitRecommendation(
            position_id=position.get("id", str(uuid.uuid4())),
            market_id=theta_pos.market_id,
            outcome_id=theta_pos.outcome_id,
            should_exit=should_exit,
            exit_urgency=urgency,
            exit_reason=exit_reason,
            optionality_remaining=analysis.remaining_optionality,
            theta_to_optionality_ratio=analysis.optionality_to_theta_ratio,
            expected_daily_bleed=analysis.expected_daily_theta,
            days_held=analysis.days_held,
            days_to_resolution=analysis.days_to_resolution,
            position_size=theta_pos.size,
            current_price=theta_pos.current_price,
            unrealized_pnl=theta_pos.unrealized_pnl,
        )
    
    async def get_portfolio_bleed_status(
        self,
        positions: List[Dict[str, Any]],
        total_capital: float,
    ) -> PortfolioBleedStatus:
        """
        Get current portfolio bleed status.
        
        Args:
            positions: All positions
            total_capital: Total portfolio capital
            
        Returns:
            PortfolioBleedStatus with current bleed metrics
        """
        # Filter to tail positions
        tail_positions = [p for p in positions if self._is_tail_position(p)]
        
        if not tail_positions:
            return PortfolioBleedStatus(
                timestamp=datetime.now(timezone.utc),
                daily_bleed_dollars=0,
                daily_bleed_pct=0,
                weekly_bleed_dollars=0,
                within_daily_limit=True,
                within_weekly_limit=True,
                bleed_headroom=self.max_daily_bleed_pct * total_capital,
                total_tail_positions=0,
                total_tail_value=0,
                positions_above_theta_threshold=0,
                alert_level="OK",
            )
        
        theta_positions = self._convert_to_theta_positions(tail_positions)
        metrics = self.theta_manager.calculate_portfolio_theta(theta_positions, total_capital)
        
        # Determine alert level
        if metrics.theta_to_capital_ratio > self.max_daily_bleed_pct:
            alert_level = "CRITICAL"
            alert_msg = f"Daily bleed {metrics.theta_to_capital_ratio:.2%} exceeds max {self.max_daily_bleed_pct:.2%}"
        elif metrics.theta_to_capital_ratio > self.bleed_warning_threshold:
            alert_level = "WARNING"
            alert_msg = f"Daily bleed {metrics.theta_to_capital_ratio:.2%} approaching limit"
        else:
            alert_level = "OK"
            alert_msg = None
        
        return PortfolioBleedStatus(
            timestamp=datetime.now(timezone.utc),
            daily_bleed_dollars=metrics.total_daily_theta,
            daily_bleed_pct=metrics.theta_to_capital_ratio,
            weekly_bleed_dollars=metrics.total_weekly_theta,
            within_daily_limit=metrics.theta_to_capital_ratio <= self.max_daily_bleed_pct,
            within_weekly_limit=(metrics.theta_to_capital_ratio * 7) <= self.max_weekly_bleed_pct,
            bleed_headroom=max(0, (self.max_daily_bleed_pct - metrics.theta_to_capital_ratio) * total_capital),
            total_tail_positions=len(tail_positions),
            total_tail_value=metrics.total_position_value,
            positions_above_theta_threshold=metrics.positions_to_exit,
            alert_level=alert_level,
            alert_message=alert_msg,
        )
    
    def get_optionality_based_risk_controls(
        self,
        signal: Signal,
        position_id: str,
        entry_price: Decimal,
        time_to_resolution_days: float,
    ) -> List[RiskControl]:
        """
        Generate Taleb-style risk controls (NO stop-loss, optionality-based exit).
        
        This replaces the standard get_risk_controls_for_signal method.
        
        Args:
            signal: The signal
            position_id: Position ID
            entry_price: Entry price
            time_to_resolution_days: Days to resolution
            
        Returns:
            List of RiskControl (NO stop-loss, trailing stop after big profit only)
        """
        controls = []
        now = datetime.now(timezone.utc)
        
        # NO STOP-LOSS - This is the key Taleb principle
        # The position manager will handle exits based on optionality
        
        # TRAILING STOP: Only after significant profit (protect realized gains)
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TRAILING_STOP,
                trigger_pnl_pct=2.0,  # Activate at +200%
                trailing_stop_distance=0.50,  # Trail by 50%
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={
                    "strategy": "tail_risk_position_manager",
                    "rationale": "protect_realized_gains_only",
                    "risk_profile": "taleb_tail_risk",
                    "activation_threshold": "200%",
                    "note": "Trailing stop only, no regular stop-loss",
                },
            )
        )
        
        # TIME-BASED EXIT: Based on resolution
        exit_buffer = max(1, self.exit_buffer_days)
        exit_at = now + timedelta(days=max(1, time_to_resolution_days - exit_buffer))
        
        controls.append(
            RiskControl(
                control_id=str(uuid.uuid4()),
                position_id=position_id,
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                control_type=RiskControlType.TIME_BASED_EXIT,
                time_based_exit_at=exit_at,
                status=RiskControlStatus.ACTIVE,
                created_at=now,
                metadata={
                    "strategy": "tail_risk_position_manager",
                    "rationale": "exit_before_resolution",
                    "risk_profile": "taleb_tail_risk",
                    "buffer_days": exit_buffer,
                },
            )
        )
        
        return controls
    
    def _is_tail_position(self, position: Dict[str, Any]) -> bool:
        """Check if a position is a tail risk position."""
        # Check various indicators
        metadata = position.get("metadata", {}) or {}
        strategy = metadata.get("strategy", "")
        agent = metadata.get("agent", "")
        
        return (
            "tail" in strategy.lower() or
            "universa" in agent.lower() or
            "tail_risk" in strategy.lower() or
            position.get("is_tail_position", False)
        )
    
    def _convert_to_theta_positions(
        self,
        positions: List[Dict[str, Any]]
    ) -> List[ThetaPosition]:
        """Convert position dicts to ThetaPosition objects."""
        theta_positions = []
        now = datetime.now(timezone.utc)
        
        for p in positions:
            try:
                # Extract required fields
                market_id = p.get("market_id", p.get("id", "unknown"))
                outcome_id = p.get("outcome_id", "unknown")
                direction = p.get("direction", "YES")
                size = float(p.get("size", p.get("position_size", 100)))
                entry_price = float(p.get("entry_price", p.get("avg_price", 0.05)))
                current_price = float(p.get("current_price", entry_price))
                
                # Entry date
                entry_date_raw = p.get("entry_date", p.get("created_at"))
                if isinstance(entry_date_raw, str):
                    from dateutil.parser import parse as parse_dt
                    entry_date = parse_dt(entry_date_raw)
                elif isinstance(entry_date_raw, datetime):
                    entry_date = entry_date_raw
                else:
                    entry_date = now - timedelta(days=7)  # Default: 7 days ago
                
                # Time to resolution
                end_date_raw = p.get("end_date", p.get("market_end_date"))
                if end_date_raw:
                    if isinstance(end_date_raw, str):
                        from dateutil.parser import parse as parse_dt
                        end_date = parse_dt(end_date_raw)
                    else:
                        end_date = end_date_raw
                    time_to_res = max(0.1, (end_date - now).total_seconds() / 86400)
                else:
                    time_to_res = 30.0  # Default
                
                theta_positions.append(ThetaPosition(
                    market_id=market_id,
                    outcome_id=outcome_id,
                    direction=direction,
                    size=size,
                    entry_price=entry_price,
                    current_price=current_price,
                    entry_date=entry_date,
                    time_to_resolution_days=time_to_res,
                    category=p.get("category", "tail_risk"),
                ))
                
            except Exception as e:
                self.logger.warning(
                    "position_conversion_error",
                    position=p.get("id", "unknown"),
                    error=str(e),
                )
        
        return theta_positions
