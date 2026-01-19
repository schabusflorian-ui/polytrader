"""
Multi-Strategy Risk Budgeting.

Allocates and manages risk budgets across multiple strategies/agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from polytrader.data.storage import Database
from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.performance_attribution import PerformanceAttributor

logger = get_logger(__name__)


@dataclass
class StrategyRiskBudget:
    """Risk budget allocation for a strategy."""

    strategy_id: str
    """Strategy identifier."""

    max_exposure: Decimal
    """Maximum exposure allowed."""

    max_var: Decimal
    """Maximum Value at Risk (VaR)."""

    max_drawdown: float
    """Maximum drawdown threshold."""

    max_leverage: float
    """Maximum leverage allowed."""

    allocated_capital: Decimal
    """Capital allocated to strategy."""

    current_exposure: Decimal = Decimal("0")
    """Current exposure."""

    current_var: Decimal = Decimal("0")
    """Current VaR."""

    current_drawdown: float = 0.0
    """Current drawdown."""

    utilization_pct: float = 0.0
    """Budget utilization percentage."""


@dataclass
class RiskBudgetAllocation:
    """Overall risk budget allocation across strategies."""

    total_capital: Decimal
    """Total capital available."""

    total_max_exposure: Decimal
    """Total maximum exposure."""

    strategy_budgets: dict[str, StrategyRiskBudget] = field(default_factory=dict)
    """Risk budgets by strategy."""

    rebalance_threshold: float = 0.2
    """Threshold for triggering rebalance (20% deviation)."""


class RiskBudgetManager:
    """Manage risk budgets across multiple strategies.

    Allocates capital and risk limits, monitors utilization, and rebalances.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        performance_attributor: Optional[PerformanceAttributor] = None,
    ):
        """Initialize risk budget manager.

        Args:
            database: Database instance.
            performance_attributor: Performance attributor for calculating metrics.
        """
        self.database = database or Database()
        self.performance_attributor = performance_attributor or PerformanceAttributor(database=self.database)
        self.current_allocation: Optional[RiskBudgetAllocation] = None

    def create_equal_allocation(
        self,
        strategy_ids: list[str],
        total_capital: Decimal,
        max_exposure_per_strategy: Optional[Decimal] = None,
    ) -> RiskBudgetAllocation:
        """Create equal allocation across strategies.

        Args:
            strategy_ids: List of strategy IDs.
            total_capital: Total capital to allocate.
            max_exposure_per_strategy: Max exposure per strategy (defaults to capital / num_strategies).

        Returns:
            RiskBudgetAllocation with equal weights.
        """
        num_strategies = len(strategy_ids)
        if num_strategies == 0:
            logger.warning("no_strategies_for_allocation")
            return RiskBudgetAllocation(
                total_capital=total_capital,
                total_max_exposure=Decimal("0"),
            )

        capital_per_strategy = total_capital / num_strategies
        if max_exposure_per_strategy is None:
            max_exposure_per_strategy = capital_per_strategy

        strategy_budgets = {}
        for strategy_id in strategy_ids:
            strategy_budgets[strategy_id] = StrategyRiskBudget(
                strategy_id=strategy_id,
                max_exposure=max_exposure_per_strategy,
                max_var=capital_per_strategy * Decimal("0.05"),  # 5% VaR
                max_drawdown=0.1,  # 10% drawdown
                max_leverage=2.0,  # 2x leverage
                allocated_capital=capital_per_strategy,
            )

        allocation = RiskBudgetAllocation(
            total_capital=total_capital,
            total_max_exposure=max_exposure_per_strategy * num_strategies,
            strategy_budgets=strategy_budgets,
        )

        self.current_allocation = allocation
        logger.info(
            "equal_allocation_created",
            num_strategies=num_strategies,
            capital_per_strategy=str(capital_per_strategy),
        )

        return allocation

    def create_performance_weighted_allocation(
        self,
        strategy_ids: list[str],
        total_capital: Decimal,
    ) -> RiskBudgetAllocation:
        """Create allocation weighted by past performance (Sharpe ratio).

        Args:
            strategy_ids: List of strategy IDs.
            total_capital: Total capital to allocate.

        Returns:
            RiskBudgetAllocation weighted by performance.
        """
        if not strategy_ids:
            return RiskBudgetAllocation(
                total_capital=total_capital,
                total_max_exposure=Decimal("0"),
            )

        # Calculate Sharpe ratios for each strategy
        strategy_sharpes = {}
        for strategy_id in strategy_ids:
            try:
                attribution = self.performance_attributor.calculate_strategy_performance(strategy_id)
                sharpe = max(0.0, attribution.metrics.sharpe_ratio)  # Clamp to 0
                strategy_sharpes[strategy_id] = sharpe
            except Exception as e:
                logger.warning("failed_to_calculate_sharpe", strategy_id=strategy_id, error=str(e))
                strategy_sharpes[strategy_id] = 0.0

        # If all Sharpes are 0, fall back to equal weighting
        total_sharpe = sum(strategy_sharpes.values())
        if total_sharpe <= 0:
            logger.info("no_positive_sharpes_using_equal_weights")
            return self.create_equal_allocation(strategy_ids, total_capital)

        # Allocate based on Sharpe ratio weights
        strategy_budgets = {}
        for strategy_id in strategy_ids:
            weight = strategy_sharpes[strategy_id] / total_sharpe
            allocated_capital = total_capital * Decimal(str(weight))
            max_exposure = allocated_capital  # 1:1 exposure to capital

            strategy_budgets[strategy_id] = StrategyRiskBudget(
                strategy_id=strategy_id,
                max_exposure=max_exposure,
                max_var=allocated_capital * Decimal("0.05"),
                max_drawdown=0.1,
                max_leverage=2.0,
                allocated_capital=allocated_capital,
            )

        allocation = RiskBudgetAllocation(
            total_capital=total_capital,
            total_max_exposure=sum(b.max_exposure for b in strategy_budgets.values()),
            strategy_budgets=strategy_budgets,
        )

        self.current_allocation = allocation
        logger.info(
            "performance_weighted_allocation_created",
            num_strategies=len(strategy_ids),
            total_sharpe=total_sharpe,
        )

        return allocation

    def create_risk_parity_allocation(
        self,
        strategy_ids: list[str],
        total_capital: Decimal,
    ) -> RiskBudgetAllocation:
        """Create risk parity allocation (equal risk contribution).

        Args:
            strategy_ids: List of strategy IDs.
            total_capital: Total capital to allocate.

        Returns:
            RiskBudgetAllocation with equal risk contribution.
        """
        if not strategy_ids:
            return RiskBudgetAllocation(
                total_capital=total_capital,
                total_max_exposure=Decimal("0"),
            )

        # Calculate volatility for each strategy
        strategy_vols = {}
        for strategy_id in strategy_ids:
            try:
                attribution = self.performance_attributor.calculate_strategy_performance(strategy_id)
                vol = max(0.01, attribution.metrics.volatility)  # Minimum 1% vol
                strategy_vols[strategy_id] = vol
            except Exception as e:
                logger.warning("failed_to_calculate_volatility", strategy_id=strategy_id, error=str(e))
                strategy_vols[strategy_id] = 0.2  # Default 20% vol

        # Inverse volatility weighting
        inv_vols = {sid: 1.0 / vol for sid, vol in strategy_vols.items()}
        total_inv_vol = sum(inv_vols.values())

        # Allocate capital inversely to volatility
        strategy_budgets = {}
        for strategy_id in strategy_ids:
            weight = inv_vols[strategy_id] / total_inv_vol
            allocated_capital = total_capital * Decimal(str(weight))
            max_exposure = allocated_capital

            strategy_budgets[strategy_id] = StrategyRiskBudget(
                strategy_id=strategy_id,
                max_exposure=max_exposure,
                max_var=allocated_capital * Decimal("0.05"),
                max_drawdown=0.1,
                max_leverage=2.0,
                allocated_capital=allocated_capital,
            )

        allocation = RiskBudgetAllocation(
            total_capital=total_capital,
            total_max_exposure=sum(b.max_exposure for b in strategy_budgets.values()),
            strategy_budgets=strategy_budgets,
        )

        self.current_allocation = allocation
        logger.info(
            "risk_parity_allocation_created",
            num_strategies=len(strategy_ids),
        )

        return allocation

    def update_utilization(
        self,
        allocation: RiskBudgetAllocation,
    ) -> RiskBudgetAllocation:
        """Update budget utilization based on current positions.

        Args:
            allocation: Current allocation to update.

        Returns:
            Updated allocation with current utilization.
        """
        from polytrader.core.account_service import AccountService

        account_service = AccountService(database=self.database)

        for strategy_id, budget in allocation.strategy_budgets.items():
            try:
                # Get current positions for strategy
                positions = account_service.get_positions_for_strategy(strategy_id)
                
                # Calculate current exposure
                current_exposure = sum((p.quantity * p.current_price for p in positions), Decimal("0"))
                budget.current_exposure = current_exposure

                # Calculate utilization
                budget.utilization_pct = float(current_exposure / budget.max_exposure) if budget.max_exposure > 0 else 0.0

                logger.debug(
                    "budget_utilization_updated",
                    strategy_id=strategy_id,
                    current_exposure=str(current_exposure),
                    utilization_pct=budget.utilization_pct,
                )

            except Exception as e:
                logger.warning("failed_to_update_utilization", strategy_id=strategy_id, error=str(e))

        return allocation

    def should_rebalance(
        self,
        allocation: RiskBudgetAllocation,
    ) -> bool:
        """Check if allocation should be rebalanced.

        Args:
            allocation: Current allocation.

        Returns:
            True if rebalancing is needed.
        """
        # Check if any strategy has exceeded rebalance threshold
        for budget in allocation.strategy_budgets.values():
            deviation = abs(budget.utilization_pct - 1.0)
            if deviation > allocation.rebalance_threshold:
                logger.info(
                    "rebalance_needed",
                    strategy_id=budget.strategy_id,
                    utilization_pct=budget.utilization_pct,
                    deviation=deviation,
                )
                return True

        return False

    def get_available_budget(
        self,
        strategy_id: str,
        allocation: Optional[RiskBudgetAllocation] = None,
    ) -> Decimal:
        """Get available budget for a strategy.

        Args:
            strategy_id: Strategy ID.
            allocation: Allocation to check (uses current if None).

        Returns:
            Available budget (max exposure - current exposure).
        """
        if allocation is None:
            allocation = self.current_allocation

        if allocation is None or strategy_id not in allocation.strategy_budgets:
            logger.warning("no_budget_for_strategy", strategy_id=strategy_id)
            return Decimal("0")

        budget = allocation.strategy_budgets[strategy_id]
        available = budget.max_exposure - budget.current_exposure

        return max(Decimal("0"), available)
