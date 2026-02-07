"""
Risk Advisor.

Provides risk recommendations and advisory warnings (non-blocking).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Order
from polytrader.core.models_polymarket import Market
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager
from polytrader.risk.polymarket.risk_enforcer import RiskEnforcer

logger = get_logger(__name__)


@dataclass
class RiskRecommendation:
    """Risk recommendation."""

    type: str
    """Recommendation type: 'position_size', 'diversification', 'exposure', etc."""

    severity: str
    """Severity: 'warning', 'info'."""

    message: str
    """Recommendation message."""

    suggested_action: Optional[str] = None
    """Suggested action to take."""

    alternative_suggestions: list[str] = field(default_factory=list)
    """Alternative suggestions."""


@dataclass
class RiskAdvisory:
    """Risk advisory for a proposed trade."""

    risk_score: float
    """Risk score (0.0 to 1.0, higher = riskier)."""

    approved: bool
    """Whether trade is approved (advisory only, not enforcement)."""

    warnings: list[str] = field(default_factory=list)
    """List of warnings."""

    recommendations: list[RiskRecommendation] = field(default_factory=list)
    """List of recommendations."""

    risk_factors: dict[str, float] = field(default_factory=dict)
    """Risk factors contributing to score."""


class RiskAdvisor:
    """Risk advisor providing recommendations and warnings.

    Provides non-blocking risk analysis and recommendations.
    Does not enforce limits (that's the RiskEnforcer's job).
    """

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        risk_enforcer: Optional[RiskEnforcer] = None,
    ):
        """Initialize risk advisor.

        Args:
            policy_manager: Risk policy manager (creates default if None).
            risk_enforcer: Risk enforcer (creates default if None).
        """
        self.policy_manager = policy_manager or RiskPolicyManager()
        self.risk_enforcer = risk_enforcer or RiskEnforcer(
            policy_manager=self.policy_manager
        )

    def analyze_trade(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        account_id: str = "default",
    ) -> RiskAdvisory:
        """Analyze proposed trade for risk.

        Args:
            order: Proposed order.
            market: Market being traded.
            current_equity: Current account equity.
            account_id: Account identifier.

        Returns:
            RiskAdvisory with risk score and recommendations.
        """
        policy = self.policy_manager.get_active_policy()
        warnings = []
        recommendations = []
        risk_factors = {}

        # Calculate risk score (0.0 to 1.0)
        risk_score = 0.0

        # 1. Position size risk
        position_size_risk = self._calculate_position_size_risk(order, policy)
        risk_factors["position_size"] = position_size_risk
        risk_score += position_size_risk * 0.3

        if position_size_risk > 0.7:
            warnings.append("Position size is relatively large")
            recommendations.append(
                RiskRecommendation(
                    type="position_size",
                    severity="warning",
                    message=f"Consider reducing position size to reduce risk",
                    suggested_action="Reduce position size by 20-30%",
                )
            )

        # 2. Portfolio concentration risk
        concentration_risk = self._calculate_concentration_risk(order, market, account_id, policy)
        risk_factors["concentration"] = concentration_risk
        risk_score += concentration_risk * 0.2

        if concentration_risk > 0.7:
            warnings.append("High portfolio concentration")
            recommendations.append(
                RiskRecommendation(
                    type="diversification",
                    severity="warning",
                    message="Portfolio is concentrated in this market/category",
                    suggested_action="Consider diversifying across different markets/categories",
                )
            )

        # 3. Category exposure risk
        category_risk = self._calculate_category_risk(order, market, account_id, policy)
        risk_factors["category_exposure"] = category_risk
        risk_score += category_risk * 0.15

        if category_risk > 0.8:
            warnings.append("High category exposure")
            recommendations.append(
                RiskRecommendation(
                    type="exposure",
                    severity="warning",
                    message=f"Category '{market.category}' exposure is high",
                    suggested_action="Reduce exposure to this category",
                )
            )

        # 4. Liquidity risk
        liquidity_risk = self._calculate_liquidity_risk(order, market, policy)
        risk_factors["liquidity"] = liquidity_risk
        risk_score += liquidity_risk * 0.15

        if liquidity_risk > 0.7:
            warnings.append("Low liquidity for position size")
            recommendations.append(
                RiskRecommendation(
                    type="liquidity",
                    severity="warning",
                    message="Position size is large relative to market liquidity",
                    suggested_action="Reduce position size or wait for better liquidity",
                )
            )

        # 5. Time decay risk
        time_decay_risk = self._calculate_time_decay_risk(market, policy)
        risk_factors["time_decay"] = time_decay_risk
        risk_score += time_decay_risk * 0.1

        if time_decay_risk > 0.7:
            warnings.append("High time decay risk")
            recommendations.append(
                RiskRecommendation(
                    type="time_decay",
                    severity="warning",
                    message="Market is close to resolution",
                    suggested_action="Consider waiting or reducing position size",
                )
            )

        # 6. Drawdown risk
        if current_equity is not None:
            drawdown_risk = self._calculate_drawdown_risk(current_equity, policy)
            risk_factors["drawdown"] = drawdown_risk
            risk_score += drawdown_risk * 0.1

            if drawdown_risk > 0.7:
                warnings.append("Account is in drawdown")
                recommendations.append(
                    RiskRecommendation(
                        type="drawdown",
                        severity="warning",
                        message="Account equity is below peak",
                        suggested_action="Consider reducing position sizes until recovery",
                    )
                )

        # Normalize risk score to [0, 1]
        risk_score = min(1.0, risk_score)

        # Determine approval (advisory only)
        approved = risk_score < 0.8  # Approve if risk score < 0.8

        return RiskAdvisory(
            risk_score=risk_score,
            approved=approved,
            warnings=warnings,
            recommendations=recommendations,
            risk_factors=risk_factors,
        )

    def _calculate_position_size_risk(self, order: Order, policy: RiskPolicy) -> float:
        """Calculate position size risk.

        Args:
            order: Order.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        if policy.max_position_size <= 0:
            return 0.0

        utilization = float(order.quantity / policy.max_position_size)
        return min(1.0, utilization)

    def _calculate_concentration_risk(
        self, order: Order, market: Market, account_id: str, policy: RiskPolicy
    ) -> float:
        """Calculate portfolio concentration risk.

        Args:
            order: Order.
            market: Market.
            account_id: Account identifier.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        total_exposure = self.risk_enforcer._calculate_portfolio_exposure(account_id)
        order_exposure = self.risk_enforcer._calculate_order_exposure(order, market)

        if total_exposure <= 0:
            return 0.0

        concentration = float(order_exposure / (total_exposure + order_exposure))
        return min(1.0, concentration * 2.0)  # Scale up for visibility

    def _calculate_category_risk(
        self, order: Order, market: Market, account_id: str, policy: RiskPolicy
    ) -> float:
        """Calculate category exposure risk.

        Args:
            order: Order.
            market: Market.
            account_id: Account identifier.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        if not market.category:
            return 0.0

        category_exposure = self.risk_enforcer._calculate_category_exposure(
            market.category, account_id
        )
        order_exposure = self.risk_enforcer._calculate_order_exposure(order, market)
        category_limit = policy.get_category_limit(market.category)

        if category_limit <= 0:
            return 0.0

        utilization = float((category_exposure + order_exposure) / category_limit)
        return min(1.0, utilization)

    def _calculate_liquidity_risk(self, order: Order, market: Market, policy: RiskPolicy) -> float:
        """Calculate liquidity risk.

        Args:
            order: Order.
            market: Market.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        if market.liquidity <= 0:
            return 1.0  # Maximum risk if no liquidity

        order_exposure = self.risk_enforcer._calculate_order_exposure(order, market)
        utilization = float(order_exposure / market.liquidity)

        # Risk increases as utilization approaches max_liquidity_utilization
        if utilization > policy.max_liquidity_utilization:
            return 1.0

        return min(1.0, utilization / policy.max_liquidity_utilization)

    def _calculate_time_decay_risk(self, market: Market, policy: RiskPolicy) -> float:
        """Calculate time decay risk.

        Args:
            market: Market.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        time_to_close = market.time_until_close()
        if time_to_close is None:
            return 0.0

        hours_to_close = time_to_close / 3600  # time_to_close is already seconds (float)
        min_hours = policy.min_time_to_resolution.total_seconds() / 3600

        if hours_to_close < min_hours:
            return 1.0  # Maximum risk

        # Risk increases as time to close decreases
        # Scale so risk = 0.5 at 2x min_hours, 1.0 at min_hours
        if hours_to_close < min_hours * 2:
            return 0.5 + (0.5 * (1.0 - (hours_to_close - min_hours) / min_hours))

        return 0.0

    def _calculate_drawdown_risk(self, current_equity: Decimal, policy: RiskPolicy) -> float:
        """Calculate drawdown risk.

        Args:
            current_equity: Current account equity.
            policy: Risk policy.

        Returns:
            Risk score (0.0 to 1.0).
        """
        # This is a simplified calculation
        # In practice, would use drawdown protection state
        # For now, return 0.0 (would need access to peak equity)
        return 0.0
