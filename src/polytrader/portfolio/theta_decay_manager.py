"""
Theta Decay Manager - Managing Negative Bleed from Tail Positions.

In options trading and tail risk strategies, "theta decay" is the gradual
loss of value over time. For tail positions in prediction markets:
- Tails tend to resolve to 0 (lose entire position)
- Value decays as resolution approaches with no news
- This is the "cost" of maintaining optionality

The Theta Decay Manager:
1. Tracks daily/weekly theta decay across the portfolio
2. Alerts when bleed exceeds thresholds
3. Recommends exits when optionality value < expected bleed
4. Optimizes holding periods based on volatility forecasts

Key Principle (Universa/Taleb):
- Accept small, steady losses (theta decay)
- In exchange for occasional large gains (tail hits)
- Net positive EV if convexity is high enough
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from polytrader.analytics.options_analogs.greeks_calculator import GreeksCalculator
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Position:
    """Position for theta analysis (simplified)."""
    market_id: str
    outcome_id: str
    direction: str  # "YES" or "NO"
    size: float  # Dollar amount
    entry_price: float
    current_price: float
    entry_date: datetime
    time_to_resolution_days: float
    category: str = ""
    
    @property
    def days_held(self) -> int:
        return (datetime.now(timezone.utc) - self.entry_date).days
    
    @property
    def unrealized_pnl(self) -> float:
        if self.direction == "YES":
            return self.size * (self.current_price - self.entry_price) / self.entry_price
        else:  # NO position
            return self.size * (self.entry_price - self.current_price) / self.entry_price


@dataclass
class ThetaAnalysis:
    """Theta decay analysis for a single position."""
    market_id: str
    outcome_id: str
    
    # Decay metrics
    expected_daily_theta: float  # Expected daily decay in $
    actual_daily_decay: float  # Observed daily decay
    theta_to_position_ratio: float  # Decay as % of position
    
    # Optionality value
    remaining_optionality: float  # Potential upside value
    optionality_to_theta_ratio: float  # Upside vs daily decay
    
    # Recommendation
    should_exit: bool
    exit_reason: Optional[str] = None
    optimal_holding_days: int = 0
    
    # Context
    days_held: int = 0
    days_to_resolution: float = 0.0


@dataclass
class PortfolioThetaMetrics:
    """Aggregate theta metrics for the portfolio."""
    timestamp: datetime
    
    # Daily metrics
    total_daily_theta: float  # Total expected daily decay
    total_weekly_theta: float  # Total expected weekly decay
    theta_to_capital_ratio: float  # Decay as % of portfolio
    
    # Position breakdown
    positions_analyzed: int
    positions_to_exit: int
    total_position_value: float
    
    # Alerts
    bleed_alert: bool = False
    alert_message: Optional[str] = None
    
    # Individual analyses
    position_analyses: List[ThetaAnalysis] = field(default_factory=list)


class ThetaDecayManager:
    """
    Manages theta decay (negative bleed) from tail positions.
    
    Key Responsibilities:
    1. Track daily/weekly theta decay for the portfolio
    2. Alert when bleed exceeds acceptable thresholds
    3. Recommend exits when optionality value no longer justifies decay
    4. Optimize holding periods based on expected volatility
    
    Exit Decision Framework:
    - Exit when: expected_theta_cost > expected_tail_payoff * tail_probability
    - Keep when: remaining optionality justifies the decay cost
    """
    
    def __init__(
        self,
        max_daily_bleed_pct: float = 0.001,  # 0.1% max daily bleed
        max_weekly_bleed_pct: float = 0.005,  # 0.5% max weekly bleed
        bleed_alert_threshold: float = 0.003,  # Alert at 0.3% daily bleed
        min_optionality_theta_ratio: float = 5.0,  # Optionality should be 5x daily theta
    ):
        """
        Initialize the ThetaDecayManager.
        
        Args:
            max_daily_bleed_pct: Maximum acceptable daily bleed as % of portfolio
            max_weekly_bleed_pct: Maximum acceptable weekly bleed
            bleed_alert_threshold: Threshold for bleed alerts
            min_optionality_theta_ratio: Minimum optionality/theta ratio to hold
        """
        self.max_daily_bleed_pct = max_daily_bleed_pct
        self.max_weekly_bleed_pct = max_weekly_bleed_pct
        self.bleed_alert_threshold = bleed_alert_threshold
        self.min_optionality_theta_ratio = min_optionality_theta_ratio
        
        self.greeks_calculator = GreeksCalculator()
        self.logger = logger
    
    def analyze_position_theta(
        self,
        position: Position,
        volatility_forecast: Optional[float] = None
    ) -> ThetaAnalysis:
        """
        Analyze theta decay for a single position.
        
        Args:
            position: Position to analyze
            volatility_forecast: Expected volatility (optional)
            
        Returns:
            ThetaAnalysis with decay metrics and recommendation
        """
        # Calculate Greeks
        greeks = self.greeks_calculator.calculate_greeks(
            current_price=position.current_price,
            time_to_resolution_days=position.time_to_resolution_days,
            historical_volatility=volatility_forecast
        )
        
        # Expected daily theta in dollars
        expected_daily_theta = abs(greeks.theta) * position.size
        
        # Actual observed decay
        if position.days_held > 0:
            actual_decay = position.unrealized_pnl / position.days_held
        else:
            actual_decay = 0.0
        
        # Theta as percentage of position
        theta_to_position = expected_daily_theta / position.size if position.size > 0 else 0
        
        # Calculate remaining optionality
        convexity = self.greeks_calculator.calculate_convexity(
            position.current_price, position.size
        )
        remaining_optionality = convexity.optionality_value
        
        # Optionality to theta ratio
        opt_theta_ratio = remaining_optionality / expected_daily_theta if expected_daily_theta > 0 else float('inf')
        
        # Determine if we should exit
        should_exit, exit_reason = self._should_exit_position(
            position=position,
            expected_daily_theta=expected_daily_theta,
            remaining_optionality=remaining_optionality,
            opt_theta_ratio=opt_theta_ratio
        )
        
        # Calculate optimal holding period
        optimal_days = self._calculate_optimal_holding_days(
            position=position,
            expected_daily_theta=expected_daily_theta,
            volatility_forecast=volatility_forecast or 0.5
        )
        
        return ThetaAnalysis(
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            expected_daily_theta=expected_daily_theta,
            actual_daily_decay=actual_decay,
            theta_to_position_ratio=theta_to_position,
            remaining_optionality=remaining_optionality,
            optionality_to_theta_ratio=opt_theta_ratio,
            should_exit=should_exit,
            exit_reason=exit_reason,
            optimal_holding_days=optimal_days,
            days_held=position.days_held,
            days_to_resolution=position.time_to_resolution_days
        )
    
    def _should_exit_position(
        self,
        position: Position,
        expected_daily_theta: float,
        remaining_optionality: float,
        opt_theta_ratio: float
    ) -> tuple[bool, Optional[str]]:
        """Determine if a position should be exited."""
        # Rule 1: Optionality ratio too low
        if opt_theta_ratio < self.min_optionality_theta_ratio:
            return True, f"Low optionality/theta ratio: {opt_theta_ratio:.1f} < {self.min_optionality_theta_ratio}"
        
        # Rule 2: Too close to resolution with no catalyst
        if position.time_to_resolution_days < 3 and position.current_price < 0.20:
            # Tail unlikely to hit with only 3 days left
            return True, f"Too close to resolution ({position.time_to_resolution_days:.0f} days) with low probability"
        
        # Rule 3: Significant losses already realized
        if position.unrealized_pnl < -position.size * 0.5:
            # Lost more than 50% of position
            return True, f"Significant loss realized: {position.unrealized_pnl / position.size:.0%}"
        
        # Rule 4: Theta cost exceeds expected value
        expected_payoff = remaining_optionality * position.current_price
        expected_theta_cost = expected_daily_theta * position.time_to_resolution_days
        
        if expected_theta_cost > expected_payoff * 2:
            return True, f"Theta cost ({expected_theta_cost:.2f}) exceeds expected payoff ({expected_payoff:.2f})"
        
        return False, None
    
    def _calculate_optimal_holding_days(
        self,
        position: Position,
        expected_daily_theta: float,
        volatility_forecast: float
    ) -> int:
        """
        Calculate optimal holding period based on volatility forecast.
        
        Higher volatility = hold longer (more chance of tail hit)
        Lower volatility = exit sooner (less chance, more decay)
        """
        if expected_daily_theta == 0:
            return int(position.time_to_resolution_days)
        
        # Base optimal period: when cumulative theta equals optionality
        convexity = self.greeks_calculator.calculate_convexity(
            position.current_price, position.size
        )
        
        base_optimal = int(convexity.optionality_value / expected_daily_theta)
        
        # Adjust for volatility (higher vol = longer hold)
        vol_multiplier = volatility_forecast / 0.5  # Relative to baseline 0.5 vol
        adjusted_optimal = int(base_optimal * vol_multiplier)
        
        # Cap at time to resolution
        return min(adjusted_optimal, int(position.time_to_resolution_days))
    
    def calculate_portfolio_theta(
        self,
        positions: List[Position],
        total_capital: float
    ) -> PortfolioThetaMetrics:
        """
        Calculate aggregate theta metrics for the portfolio.
        
        Args:
            positions: List of all positions
            total_capital: Total portfolio capital
            
        Returns:
            PortfolioThetaMetrics with aggregate decay analysis
        """
        if not positions:
            return PortfolioThetaMetrics(
                timestamp=datetime.now(timezone.utc),
                total_daily_theta=0,
                total_weekly_theta=0,
                theta_to_capital_ratio=0,
                positions_analyzed=0,
                positions_to_exit=0,
                total_position_value=0
            )
        
        # Analyze each position
        analyses = []
        total_daily_theta = 0.0
        positions_to_exit = 0
        total_value = 0.0
        
        for position in positions:
            analysis = self.analyze_position_theta(position)
            analyses.append(analysis)
            
            total_daily_theta += analysis.expected_daily_theta
            total_value += position.size
            
            if analysis.should_exit:
                positions_to_exit += 1
        
        # Calculate portfolio-level metrics
        total_weekly_theta = total_daily_theta * 7
        theta_to_capital = total_daily_theta / total_capital if total_capital > 0 else 0
        
        # Check for alerts
        bleed_alert = False
        alert_message = None
        
        if theta_to_capital > self.bleed_alert_threshold:
            bleed_alert = True
            alert_message = f"Daily bleed ({theta_to_capital:.2%}) exceeds threshold ({self.bleed_alert_threshold:.2%})"
        
        if theta_to_capital > self.max_daily_bleed_pct:
            bleed_alert = True
            alert_message = f"CRITICAL: Daily bleed ({theta_to_capital:.2%}) exceeds max ({self.max_daily_bleed_pct:.2%})"
        
        return PortfolioThetaMetrics(
            timestamp=datetime.now(timezone.utc),
            total_daily_theta=total_daily_theta,
            total_weekly_theta=total_weekly_theta,
            theta_to_capital_ratio=theta_to_capital,
            positions_analyzed=len(positions),
            positions_to_exit=positions_to_exit,
            total_position_value=total_value,
            bleed_alert=bleed_alert,
            alert_message=alert_message,
            position_analyses=analyses
        )
    
    def should_exit_for_bleed(
        self,
        position: Position,
        remaining_optionality: float
    ) -> bool:
        """
        Simple check: should we exit due to theta decay?
        
        Exit when expected bleed exceeds remaining optionality value.
        
        Args:
            position: Position to evaluate
            remaining_optionality: Estimated remaining optionality value
            
        Returns:
            True if position should be exited
        """
        analysis = self.analyze_position_theta(position)
        return analysis.should_exit
    
    def optimize_tail_holding_period(
        self,
        position: Position,
        volatility_forecast: float
    ) -> Dict:
        """
        Optimize the holding period for a tail position.
        
        Args:
            position: Tail position to optimize
            volatility_forecast: Expected volatility
            
        Returns:
            Dict with optimal holding recommendation
        """
        analysis = self.analyze_position_theta(position, volatility_forecast)
        
        # Current expected value
        current_ev = self._calculate_position_ev(position)
        
        # EV at optimal exit
        optimal_exit_days = analysis.optimal_holding_days
        cumulative_theta = analysis.expected_daily_theta * optimal_exit_days
        ev_at_optimal = current_ev - cumulative_theta
        
        return {
            "market_id": position.market_id,
            "current_days_held": position.days_held,
            "optimal_holding_days": optimal_exit_days,
            "recommended_exit_date": datetime.now(timezone.utc) + timedelta(days=optimal_exit_days),
            "current_expected_value": current_ev,
            "ev_at_optimal_exit": ev_at_optimal,
            "cumulative_theta_to_optimal": cumulative_theta,
            "daily_theta": analysis.expected_daily_theta,
            "optionality_remaining": analysis.remaining_optionality,
            "should_exit_now": analysis.should_exit,
            "exit_reason": analysis.exit_reason
        }
    
    def _calculate_position_ev(self, position: Position) -> float:
        """Calculate expected value of a position."""
        # EV = P(win) * win_amount - P(lose) * lose_amount
        p_win = position.current_price
        win_amount = position.size * ((1 - position.entry_price) / position.entry_price)
        lose_amount = position.size
        
        return p_win * win_amount - (1 - p_win) * lose_amount
    
    def get_exit_recommendations(
        self,
        positions: List[Position]
    ) -> List[Dict]:
        """
        Get exit recommendations for all positions.
        
        Args:
            positions: List of positions to evaluate
            
        Returns:
            List of exit recommendations
        """
        recommendations = []
        
        for position in positions:
            analysis = self.analyze_position_theta(position)
            
            if analysis.should_exit:
                recommendations.append({
                    "market_id": position.market_id,
                    "outcome_id": position.outcome_id,
                    "position_size": position.size,
                    "current_price": position.current_price,
                    "days_held": position.days_held,
                    "exit_reason": analysis.exit_reason,
                    "expected_daily_theta": analysis.expected_daily_theta,
                    "remaining_optionality": analysis.remaining_optionality,
                    "optionality_theta_ratio": analysis.optionality_to_theta_ratio,
                    "urgency": "HIGH" if analysis.optionality_to_theta_ratio < 2 else "MEDIUM"
                })
        
        # Sort by urgency and optionality ratio
        recommendations.sort(key=lambda x: (x["urgency"] == "HIGH", -x["optionality_theta_ratio"]), reverse=True)
        
        return recommendations
