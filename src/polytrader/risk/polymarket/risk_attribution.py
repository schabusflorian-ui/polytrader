"""
Risk Attribution & P&L Decomposition.

Tracks P&L and risk by strategy, market, and category for professional traders.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import Order, Position, Trade
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import Database, PositionRepository, TradeRepository, OrderRepository, get_database

logger = get_logger(__name__)


@dataclass
class StrategyAttribution:
    """Attribution metrics for a strategy."""

    strategy_name: str
    """Strategy/agent name."""

    realized_pnl: Decimal
    """Realized P&L."""

    unrealized_pnl: Decimal
    """Unrealized P&L."""

    total_pnl: Decimal
    """Total P&L (realized + unrealized)."""

    exposure: Decimal
    """Current exposure."""

    risk_contribution: float
    """Percent of portfolio risk contributed by this strategy (0.0 to 1.0)."""

    position_count: int
    """Number of positions."""

    trade_count: int
    """Number of trades."""


@dataclass
class CategoryAttribution:
    """Attribution metrics for a category."""

    category: str
    """Market category."""

    realized_pnl: Decimal
    """Realized P&L."""

    unrealized_pnl: Decimal
    """Unrealized P&L."""

    total_pnl: Decimal
    """Total P&L."""

    exposure: Decimal
    """Current exposure."""

    position_count: int
    """Number of positions."""


@dataclass
class AttributionReport:
    """Risk and P&L attribution report."""

    timestamp: datetime
    """Report timestamp."""

    strategy_attributions: dict[str, StrategyAttribution]
    """Attribution by strategy."""

    category_attributions: dict[str, CategoryAttribution]
    """Attribution by category."""

    total_realized_pnl: Decimal
    """Total realized P&L."""

    total_unrealized_pnl: Decimal
    """Total unrealized P&L."""

    total_pnl: Decimal
    """Total P&L."""

    total_exposure: Decimal
    """Total portfolio exposure."""

    concentration_metrics: dict[str, float] = field(default_factory=dict)
    """Concentration metrics (HHI, top N exposure, etc.)."""


class RiskAttribution:
    """Risk attribution and P&L decomposition.

    Tracks P&L and risk by strategy, market, and category.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        account_id: str = "default",
    ):
        """Initialize risk attribution.

        Args:
            database: Database instance (uses global if None).
            account_id: Account identifier.
        """
        self.database = database or get_database()
        self.account_id = account_id

    def calculate_attribution(
        self,
        strategy_map: Optional[dict[str, str]] = None,
    ) -> AttributionReport:
        """Calculate risk and P&L attribution.

        Args:
            strategy_map: Optional mapping of position_id/order_id -> strategy_name.
                         If None, will try to infer from signals/orders.

        Returns:
            AttributionReport with attribution breakdown.
        """
        with self.database.session() as session:
            position_repo = PositionRepository(session)
            trade_repo = TradeRepository(session)
            order_repo = OrderRepository(session)

            # Get all positions
            positions = position_repo.get_all_active_positions()

            # Get all trades for realized P&L
            trades = trade_repo.get_all_trades()

            # Build strategy map if not provided
            if strategy_map is None:
                strategy_map = self._build_strategy_map(session, positions, trades)

            # Calculate attribution by strategy
            strategy_attributions = self._calculate_strategy_attribution(
                positions, trades, strategy_map, session
            )

            # Calculate attribution by category
            category_attributions = self._calculate_category_attribution(positions, trades, session)

            # Calculate totals
            total_realized_pnl = sum(attr.realized_pnl for attr in strategy_attributions.values())
            total_unrealized_pnl = sum(attr.unrealized_pnl for attr in strategy_attributions.values())
            total_pnl = total_realized_pnl + total_unrealized_pnl
            total_exposure = sum(attr.exposure for attr in strategy_attributions.values())

            # Calculate concentration metrics
            concentration_metrics = self._calculate_concentration_metrics(strategy_attributions, total_exposure)

            # Calculate risk contribution
            portfolio_risk = self._calculate_portfolio_risk(positions)
            for strategy_name, attr in strategy_attributions.items():
                strategy_risk = self._calculate_strategy_risk(
                    [p for p in positions if strategy_map.get(str(p.id), "") == strategy_name]
                )
                attr.risk_contribution = float(strategy_risk / portfolio_risk) if portfolio_risk > 0 else 0.0

            return AttributionReport(
                timestamp=datetime.now(timezone.utc),
                strategy_attributions=strategy_attributions,
                category_attributions=category_attributions,
                total_realized_pnl=total_realized_pnl,
                total_unrealized_pnl=total_unrealized_pnl,
                total_pnl=total_pnl,
                total_exposure=total_exposure,
                concentration_metrics=concentration_metrics,
            )

    def _build_strategy_map(
        self, session, positions: list, trades: list
    ) -> dict[str, str]:
        """Build strategy map from signals/orders.

        Args:
            session: Database session.
            positions: List of positions.
            trades: List of trades.

        Returns:
            Dict mapping position_id/order_id -> strategy_name.
        """
        strategy_map = {}

        # Try to get strategy from orders via signals
        from polytrader.data.storage.repositories import SignalRepository

        signal_repo = SignalRepository(session)

        for trade in trades:
            if trade.order_id:
                # Get signal for this order
                signals = signal_repo.get_by_market(
                    market_id=trade.market_id, limit=1
                )
                if signals and signals[0].source:
                    strategy_map[trade.order_id] = signals[0].source

        # Map positions to strategies via orders
        for position in positions:
            # Try to find order for this position
            trades_for_position = [t for t in trades if t.market_id == position.market_id]
            for trade in trades_for_position:
                if trade.order_id in strategy_map:
                    strategy_map[str(position.id)] = strategy_map[trade.order_id]
                    break

        return strategy_map

    def _calculate_realized_pnl_from_trades(self, trades: list) -> Decimal:
        """Calculate realized P&L from matched BUY/SELL trade pairs.
        
        Groups trades by market_id + outcome_id, then calculates:
        - Total entry cost (BUY trades)
        - Total exit value (SELL trades)
        - Realized P&L = exit value - entry cost - fees
        
        For prediction markets, this works because:
        - BUY trades represent entering a position (cost basis)
        - SELL trades represent exiting a position (exit value)
        - The difference minus fees is the realized P&L
        
        Args:
            trades: List of Trade objects.
            
        Returns:
            Total realized P&L from closed positions.
        """
        from polytrader.core.types import OrderSide
        
        if not trades:
            return Decimal("0")
        
        # Group trades by (market_id, outcome_id)
        trade_groups: dict[tuple, list] = {}
        for trade in trades:
            if not trade.market_id or not trade.outcome_id:
                continue
            key = (trade.market_id, trade.outcome_id)
            if key not in trade_groups:
                trade_groups[key] = []
            trade_groups[key].append(trade)
        
        total_realized_pnl = Decimal("0")
        
        for (market_id, outcome_id), group_trades in trade_groups.items():
            # Separate BUY and SELL trades
            buy_trades = [t for t in group_trades if t.side == OrderSide.BUY]
            sell_trades = [t for t in group_trades if t.side == OrderSide.SELL]
            
            # Calculate totals
            total_buy_quantity = sum(t.quantity for t in buy_trades)
            total_sell_quantity = sum(t.quantity for t in sell_trades)
            
            # Calculate entry cost (what we paid to buy)
            entry_cost = sum(t.quantity * t.price for t in buy_trades)
            
            # Calculate exit value (what we received from selling)
            exit_value = sum(t.quantity * t.price for t in sell_trades)
            
            # Calculate fees
            total_fees = sum(t.fee for t in buy_trades) + sum(t.fee for t in sell_trades)
            
            # Realized P&L for closed portion
            # If we bought 100 and sold 80, only 80 are "realized"
            closed_quantity = min(total_buy_quantity, total_sell_quantity)
            
            if closed_quantity > 0 and total_buy_quantity > 0 and total_sell_quantity > 0:
                # Calculate average entry and exit prices
                avg_entry_price = entry_cost / total_buy_quantity
                avg_exit_price = exit_value / total_sell_quantity
                
                # Realized P&L = (exit_price - entry_price) * closed_quantity - fees (proportional)
                realized_pnl = (avg_exit_price - avg_entry_price) * closed_quantity
                
                # Subtract proportional fees
                fee_proportion = closed_quantity / max(total_buy_quantity, total_sell_quantity)
                realized_pnl -= total_fees * fee_proportion
                
                total_realized_pnl += realized_pnl
                
                logger.debug(
                    "realized_pnl_calculated",
                    market_id=market_id[:16] if market_id else None,
                    outcome_id=outcome_id[:16] if outcome_id else None,
                    entry_cost=str(entry_cost),
                    exit_value=str(exit_value),
                    realized_pnl=str(realized_pnl),
                )
        
        return total_realized_pnl

    def _calculate_strategy_attribution(
        self,
        positions: list,
        trades: list,
        strategy_map: dict[str, str],
        session,
    ) -> dict[str, StrategyAttribution]:
        """Calculate attribution by strategy.

        Args:
            positions: List of positions.
            trades: List of trades.
            strategy_map: Mapping of position_id/order_id -> strategy_name.
            session: Database session.

        Returns:
            Dict mapping strategy_name -> StrategyAttribution.
        """
        from polytrader.data.storage.repositories import MarketRepository

        market_repo = MarketRepository(session)
        attributions: dict[str, StrategyAttribution] = {}

        # Group positions by strategy
        strategy_positions: dict[str, list] = {}
        for position in positions:
            strategy_name = strategy_map.get(str(position.id), "unknown")
            if strategy_name not in strategy_positions:
                strategy_positions[strategy_name] = []
            strategy_positions[strategy_name].append(position)

        # Group trades by strategy
        strategy_trades: dict[str, list] = {}
        for trade in trades:
            strategy_name = strategy_map.get(trade.order_id, "unknown")
            if strategy_name not in strategy_trades:
                strategy_trades[strategy_name] = []
            strategy_trades[strategy_name].append(trade)

        # Calculate attribution for each strategy
        for strategy_name in set(list(strategy_positions.keys()) + list(strategy_trades.keys())):
            strategy_positions_list = strategy_positions.get(strategy_name, [])
            strategy_trades_list = strategy_trades.get(strategy_name, [])

            # Calculate unrealized P&L
            unrealized_pnl = Decimal("0")
            exposure = Decimal("0")
            for position in strategy_positions_list:
                if position.unrealized_pnl():
                    unrealized_pnl += position.unrealized_pnl()

                # Calculate exposure
                if position.current_price and position.quantity:
                    exposure += abs(position.current_price * position.quantity)

            # Calculate realized P&L from closed trades
            # Group trades by market_id + outcome_id, then compute P&L from matched BUY/SELL pairs
            realized_pnl = self._calculate_realized_pnl_from_trades(strategy_trades_list)

            total_pnl = realized_pnl + unrealized_pnl

            attributions[strategy_name] = StrategyAttribution(
                strategy_name=strategy_name,
                realized_pnl=realized_pnl,
                unrealized_pnl=unrealized_pnl,
                total_pnl=total_pnl,
                exposure=exposure,
                risk_contribution=0.0,  # Will be calculated later
                position_count=len(strategy_positions_list),
                trade_count=len(strategy_trades_list),
            )

        return attributions

    def _calculate_category_attribution(
        self,
        positions: list,
        trades: list,
        session,
    ) -> dict[str, CategoryAttribution]:
        """Calculate attribution by category.

        Args:
            positions: List of positions.
            trades: List of trades.
            session: Database session.

        Returns:
            Dict mapping category -> CategoryAttribution.
        """
        from polytrader.data.storage.repositories import MarketRepository

        market_repo = MarketRepository(session)
        attributions: dict[str, CategoryAttribution] = {}

        # Cache market categories to avoid repeated lookups
        market_categories: dict[str, str] = {}
        
        def get_market_category(market_id: str) -> Optional[str]:
            if market_id not in market_categories:
                market = market_repo.get(market_id)
                market_categories[market_id] = market.category if market else None
            return market_categories[market_id]

        # Group positions by category
        category_positions: dict[str, list] = {}
        for position in positions:
            if position.market_id:
                category = get_market_category(position.market_id)
                if category:
                    if category not in category_positions:
                        category_positions[category] = []
                    category_positions[category].append(position)

        # Group trades by category
        category_trades: dict[str, list] = {}
        for trade in trades:
            if trade.market_id:
                category = get_market_category(trade.market_id)
                if category:
                    if category not in category_trades:
                        category_trades[category] = []
                    category_trades[category].append(trade)

        # Calculate attribution for each category
        all_categories = set(list(category_positions.keys()) + list(category_trades.keys()))
        
        for category in all_categories:
            category_positions_list = category_positions.get(category, [])
            category_trades_list = category_trades.get(category, [])
            
            # Calculate unrealized P&L
            unrealized_pnl = Decimal("0")
            exposure = Decimal("0")
            for position in category_positions_list:
                if position.unrealized_pnl():
                    unrealized_pnl += position.unrealized_pnl()

                if position.current_price and position.quantity:
                    exposure += abs(position.current_price * position.quantity)

            # Calculate realized P&L from trades
            realized_pnl = self._calculate_realized_pnl_from_trades(category_trades_list)
            total_pnl = realized_pnl + unrealized_pnl

            attributions[category] = CategoryAttribution(
                category=category,
                realized_pnl=realized_pnl,
                unrealized_pnl=unrealized_pnl,
                total_pnl=total_pnl,
                exposure=exposure,
                position_count=len(category_positions_list),
            )

        return attributions

    def _calculate_concentration_metrics(
        self,
        strategy_attributions: dict[str, StrategyAttribution],
        total_exposure: Decimal,
    ) -> dict[str, float]:
        """Calculate concentration metrics.

        Args:
            strategy_attributions: Strategy attributions.
            total_exposure: Total portfolio exposure.

        Returns:
            Dict with concentration metrics.
        """
        if not strategy_attributions or total_exposure == 0:
            return {}

        # Calculate HHI (Herfindahl-Hirschman Index)
        exposures = [float(attr.exposure / total_exposure) for attr in strategy_attributions.values()]
        hhi = sum(e**2 for e in exposures)

        # Top 3 exposure
        sorted_exposures = sorted(exposures, reverse=True)
        top_3_exposure = sum(sorted_exposures[:3])

        # Top 5 exposure
        top_5_exposure = sum(sorted_exposures[:5])

        return {
            "hhi": hhi,  # 0.0 to 1.0, higher = more concentrated
            "top_3_exposure": top_3_exposure,
            "top_5_exposure": top_5_exposure,
            "num_strategies": len(strategy_attributions),
        }

    def _calculate_portfolio_risk(self, positions: list) -> Decimal:
        """Calculate portfolio risk (simplified - sum of position values).

        Args:
            positions: List of positions.

        Returns:
            Portfolio risk.
        """
        risk = Decimal("0")
        for position in positions:
            if position.current_price and position.quantity:
                # Risk = position value
                risk += abs(position.current_price * position.quantity)
        return risk

    def _calculate_strategy_risk(self, positions: list) -> Decimal:
        """Calculate strategy risk.

        Args:
            positions: List of positions for strategy.

        Returns:
            Strategy risk.
        """
        return self._calculate_portfolio_risk(positions)

