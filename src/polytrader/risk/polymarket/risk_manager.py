"""
Risk management for Polymarket prediction markets.

Handles unique risk considerations for prediction markets:
- Binary outcomes: Max loss = position size (if wrong outcome)
- Portfolio exposure per market category
- Time decay risk (markets approaching resolution)
- Liquidity risk (low volume markets)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.exceptions import InsufficientEquityError, RiskLimitExceededError
from polytrader.core.logging import get_logger, log_risk_block
from polytrader.core.models import Order, Position
from polytrader.core.models_polymarket import Market
from polytrader.core.types import OrderSide
from polytrader.data.storage import Database, PositionRepository, get_database
from polytrader.risk.polymarket.drawdown_protection import (
    DrawdownProtection,
    DrawdownStatus,
)

logger = get_logger(__name__)


class PolymarketRiskManager:
    """Risk manager for Polymarket prediction markets."""

    def __init__(
        self,
        database: Optional[Database] = None,
        drawdown_protection: Optional[DrawdownProtection] = None,
        liquidity_model: Optional["LiquidityModel"] = None,
    ) -> None:
        """Initialize risk manager.

        Args:
            database: Database instance (uses global if None).
            drawdown_protection: Optional drawdown protection (creates default if None).
            liquidity_model: Optional liquidity model for market impact analysis.
        """
        self.database = database or get_database()
        from polytrader.core.config import get_settings

        self.settings = get_settings()

        # Latency tracking
        from polytrader.core.latency_tracker import get_latency_tracker
        self.latency_tracker = get_latency_tracker()

        # Check if drawdown protection is enabled
        self.drawdown_protection_enabled = self.settings.drawdown_protection_enabled

        # Initialize drawdown protection (use config for cooldown hours)
        # CRITICAL: Pass database for state persistence across restarts
        self.drawdown_protection = drawdown_protection or DrawdownProtection(
            max_drawdown_threshold=float(self.settings.max_drawdown),
            hard_stop_threshold=float(self.settings.max_drawdown) * 1.25,  # 25% above max
            cooldown_hours=self.settings.drawdown_cooldown_hours,  # Use config (4h for paper, 24h for live)
            recovery_threshold=float(self.settings.max_drawdown) * 0.75,  # 75% of max
            database=self.database,  # Persist drawdown state across restarts
        )

        if not self.drawdown_protection_enabled:
            logger.info(
                "drawdown_protection_disabled",
                cooldown_hours=self.settings.drawdown_cooldown_hours,
                reason="Paper trading mode - drawdown protection disabled for maximum signal capture",
            )

        # Initialize liquidity model
        self.liquidity_model = liquidity_model

    def calculate_position_size(
        self,
        signal_strength: float,
        account_equity: Decimal,
        market: Market,
        outcome_id: str,
        entry_price: Decimal,
        edge: Optional[float] = None,
        kelly_fraction: Optional[float] = None,
    ) -> Decimal:
        """Calculate position size based on signal and risk parameters.

        For prediction markets:
        - Max loss = position size (if wrong outcome)
        - Risk per trade = risk_per_trade * equity
        - Position size = risk_per_trade / (1 - entry_price) for LONG
        - Position size = risk_per_trade / entry_price for SHORT

        Args:
            signal_strength: Signal strength (0.0 to 1.0) - legacy parameter.
            account_equity: Current account equity.
            market: Market being traded.
            outcome_id: Outcome ID.
            entry_price: Expected entry price.
            edge: Optional true edge (probability - market_price) for improved sizing.
            kelly_fraction: Optional Kelly fraction for optimal sizing.

        Returns:
            Calculated position size.

        Raises:
            InsufficientEquityError: If equity is insufficient.
        """
        # Use Kelly fraction if provided (world-class approach).
        # IMPORTANT: adjusted_risk is only defined in the else branch; do not use it after
        # this if/else or the Kelly path would raise NameError (M-007).
        if kelly_fraction is not None and kelly_fraction > 0:
            # Use fractional Kelly (50% of full Kelly for safety)
            fractional_kelly = kelly_fraction * 0.5
            position_size = account_equity * Decimal(str(fractional_kelly))

            logger.debug(
                "position_size_calculated_with_kelly",
                market_id=market.id,
                kelly_fraction=kelly_fraction,
                fractional_kelly=fractional_kelly,
                position_size=str(position_size),
            )
        else:
            # Legacy approach: base risk per trade; adjusted_risk used only here.
            base_risk = account_equity * self.settings.risk_per_trade

            # Scale by signal strength (or edge if provided)
            if edge is not None:
                # Use edge to scale risk (positive edge = larger position)
                edge_multiplier = max(0.0, min(2.0, 1.0 + edge * 2.0))  # Scale edge to [0, 2]
                adjusted_risk = base_risk * Decimal(str(edge_multiplier))
            else:
                # Scale by signal strength
                adjusted_risk = base_risk * Decimal(str(signal_strength))

            # For prediction markets, max loss = position size
            # If buying at price P, max loss = P * quantity (if outcome loses, price goes to 0)
            # If selling at price P, max loss = (1 - P) * quantity (if outcome wins, price goes to 1)

            # For LONG positions (buying outcome tokens):
            # Max loss = entry_price * quantity
            # quantity = adjusted_risk / entry_price

            # For SHORT positions (selling outcome tokens):
            # Max loss = (1 - entry_price) * quantity
            # quantity = adjusted_risk / (1 - entry_price)

            # For now, assume LONG position
            if entry_price > 0:
                position_size = adjusted_risk / entry_price
            else:
                position_size = Decimal("0")

        # Apply maximum position size limit (as percentage of equity)
        # Note: position_size is in SHARES, so we must convert max_size_dollars to shares
        max_size_dollars = self.settings.max_position_size_pct * account_equity

        # Apply absolute cap if configured (e.g., for regulatory limits)
        if self.settings.max_position_size:
            max_size_dollars = min(max_size_dollars, self.settings.max_position_size)

        # Convert dollar cap to shares (same units as position_size)
        max_size_shares = max_size_dollars / entry_price if entry_price > 0 else Decimal("0")

        # Apply the cap (both now in shares)
        capped = position_size > max_size_shares
        position_size = min(position_size, max_size_shares)

        logger.debug(
            "position_size_capped",
            market_id=market.id,
            calculated_shares=str(position_size),
            max_size_dollars=str(max_size_dollars),
            max_size_shares=str(max_size_shares),
            entry_price=str(entry_price),
            was_capped=capped,
            final_size=str(position_size),
        )

        # Apply liquidity constraints if liquidity model available
        if self.liquidity_model and market.liquidity > 0:
            from polytrader.core.types import OrderType
            
            # Adjust position size for liquidity constraints
            liquidity_adjusted_size = self.liquidity_model.calculate_liquidity_adjusted_size(
                desired_size=position_size,
                market=market,
                order_type=OrderType.LIMIT,
            )
            
            if liquidity_adjusted_size < position_size:
                logger.info(
                    "position_size_reduced_for_liquidity",
                    market_id=market.id,
                    original_size=str(position_size),
                    adjusted_size=str(liquidity_adjusted_size),
                )
                position_size = liquidity_adjusted_size

        # Check minimum position size
        min_size = Decimal("0.01")  # Minimum trade size
        if position_size < min_size:
            raise InsufficientEquityError(
                f"Calculated position size ({position_size}) below minimum ({min_size})"
            )

        logger.debug(
            "position_size_calculated",
            market_id=market.id,
            outcome_id=outcome_id,
            position_size=str(position_size),
            signal_strength=signal_strength,
        )

        return position_size

    def check_position_limits(
        self,
        market_id: str,
        outcome_id: str,
        new_position_size: Decimal,
        current_position: Optional[Position] = None,
    ) -> bool:
        """Check if new position would exceed limits.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            new_position_size: Proposed position size.
            current_position: Current position (if any).

        Returns:
            True if position is within limits.

        Raises:
            RiskLimitExceededError: If position exceeds limits.
        """
        # Check maximum position size (skip if not configured)
        if self.settings.max_position_size is not None and new_position_size > self.settings.max_position_size:
            log_risk_block(
                logger,
                rule_name="max_position_size",
                market_id=market_id,
                outcome_id=outcome_id,
                limit_value=self.settings.max_position_size,
                actual_value=new_position_size,
            )
            raise RiskLimitExceededError(
                f"Position size ({new_position_size}) exceeds maximum ({self.settings.max_position_size})"
            )

        # Check total exposure per market (skip if max_position_size not configured)
        total_exposure = self._calculate_market_exposure(market_id)
        if self.settings.max_position_size is not None and total_exposure + new_position_size > self.settings.max_position_size * Decimal("2"):
            log_risk_block(
                logger,
                rule_name="market_exposure",
                market_id=market_id,
                outcome_id=outcome_id,
                limit_value=self.settings.max_position_size * Decimal("2"),
                actual_value=total_exposure + new_position_size,
            )
            raise RiskLimitExceededError(
                f"Total market exposure ({total_exposure + new_position_size}) exceeds limit"
            )

        return True

    def check_category_exposure(
        self,
        category: str,
        new_position_size: Decimal,
    ) -> bool:
        """Check portfolio exposure per category.

        Args:
            category: Market category.
            new_position_size: Proposed position size.

        Returns:
            True if category exposure is within limits.

        Raises:
            RiskLimitExceededError: If category exposure exceeds limits.
        """
        category_exposure = self._calculate_category_exposure(category)

        # Skip category exposure check if max_position_size not configured
        if self.settings.max_position_size is None:
            return True

        max_category_exposure = self.settings.max_position_size * Decimal("5")  # 5x max position per category

        if category_exposure + new_position_size > max_category_exposure:
            log_risk_block(
                logger,
                rule_name="category_exposure",
                market_id=category,
                limit_value=max_category_exposure,
                actual_value=category_exposure + new_position_size,
            )
            raise RiskLimitExceededError(
                f"Category exposure ({category_exposure + new_position_size}) exceeds limit ({max_category_exposure})"
            )

        return True

    def check_time_decay_risk(
        self, market: Market, reference_time: Optional[datetime] = None,
    ) -> bool:
        """Check if market is too close to resolution (time decay risk).

        Args:
            market: Market to check.
            reference_time: If provided, use this instead of wall-clock time
                (e.g. simulation timestamp during backtesting).

        Returns:
            True if time decay risk is acceptable.

        Raises:
            RiskLimitExceededError: If time decay risk is too high.
        """
        if reference_time is not None and market.end_date is not None:
            # Normalize both to UTC-aware to avoid naive/aware subtraction errors
            end = market.end_date if market.end_date.tzinfo else market.end_date.replace(tzinfo=timezone.utc)
            ref = reference_time if reference_time.tzinfo else reference_time.replace(tzinfo=timezone.utc)
            time_to_close = (end - ref).total_seconds()
        else:
            time_to_close = market.time_until_close()
        if time_to_close is None:
            return True  # No end date, no time decay risk

        # Normalize to seconds (float): time_until_close() may return float or timedelta
        seconds_to_close: float = (
            time_to_close.total_seconds()
            if isinstance(time_to_close, timedelta)
            else float(time_to_close)
        )
        hours_to_close = seconds_to_close / 3600
        # In backtest/research mode, allow trading right up to resolution
        # (contrarian strategies deliberately target near-resolution markets)
        import os
        backtest_mode = os.environ.get("BACKTEST_RUN_MODE", "").lower()
        min_hours = 0.0 if backtest_mode in ("research", "q4", "backtest") else 1.0

        if hours_to_close < min_hours:
            log_risk_block(
                logger,
                rule_name="time_decay",
                market_id=market.id,
                limit_value=min_hours,
                actual_value=hours_to_close,
            )
            raise RiskLimitExceededError(
                f"Market closes in {hours_to_close:.1f} hours - time decay risk too high"
            )

        return True

    def check_liquidity_risk(
        self,
        market: Market,
        position_size: Decimal,
        entry_price: Optional[Decimal] = None,
    ) -> bool:
        """Check if market has sufficient liquidity for position size.

        Args:
            market: Market to check.
            position_size: Proposed position size in shares (outcome tokens).
            entry_price: Entry price per share. When provided, converts shares
                to dollar value for comparison with USD-denominated market.liquidity.

        Returns:
            True if liquidity is sufficient.

        Raises:
            RiskLimitExceededError: If liquidity is insufficient.
        """
        import os

        # Skip liquidity check in backtest mode (historical liquidity data is unreliable)
        backtest_mode = os.environ.get("BACKTEST_RUN_MODE", "").lower()
        if backtest_mode in ("research", "q4", "backtest"):
            logger.debug(
                "liquidity_check_skipped_backtest_mode",
                market_id=market.id,
                liquidity=market.liquidity,
                position_size=str(position_size),
                backtest_mode=backtest_mode,
            )
            return True

        # Skip liquidity check if market.liquidity is zero or None (backtesting/historical data)
        if market.liquidity is None or market.liquidity <= Decimal("0"):
            logger.debug(
                "liquidity_check_skipped_backtest",
                market_id=market.id,
                liquidity=market.liquidity,
                reason="zero_or_missing_liquidity_indicates_backtest_data",
            )
            return True

        # Convert share quantity to dollar value for apples-to-apples comparison
        # with USD-denominated market.liquidity from Gamma API.
        # Without entry_price, position_size (shares) is compared directly to
        # market.liquidity (USD), which falsely rejects low-price outcomes
        # (e.g., 73,236 shares at $0.04 = $2,929, not $73,236).
        position_value = position_size
        if entry_price is not None and entry_price > 0:
            position_value = position_size * entry_price

        min_liquidity_ratio = Decimal("0.5")  # Position should be < 50% of liquidity
        min_liquidity = position_value / min_liquidity_ratio

        if market.liquidity < min_liquidity:
            log_risk_block(
                logger,
                rule_name="liquidity",
                market_id=market.id,
                limit_value=min_liquidity,
                actual_value=market.liquidity,
                position_size=str(position_size),
                position_value=str(position_value),
                entry_price=str(entry_price) if entry_price else "None",
            )
            raise RiskLimitExceededError(
                f"Market liquidity ({market.liquidity}) insufficient for "
                f"position value ({position_value})"
            )

        return True

    def validate_order(
        self,
        order: Order,
        market: Market,
        current_equity: Optional[Decimal] = None,
        reference_time: Optional[datetime] = None,
    ) -> tuple[bool, Optional[Decimal]]:
        """Validate order against all risk rules.

        Args:
            order: Order to validate.
            market: Market being traded.
            current_equity: Current account equity (for drawdown check).

        Returns:
            Tuple of (is_valid, adjusted_quantity). adjusted_quantity is set if
            drawdown protection reduced the position size.

        Raises:
            RiskLimitExceededError: If order fails risk checks.
        """
        with self.latency_tracker.measure("risk_validation", metadata={"order_id": order.id}):
            adjusted_quantity: Optional[Decimal] = None

            # Check drawdown protection (if equity provided AND protection enabled)
            if current_equity is not None and self.drawdown_protection_enabled:
                with self.latency_tracker.measure_component("drawdown_check"):
                    drawdown_state = self.drawdown_protection.update_equity(current_equity)

                    if not self.drawdown_protection.should_allow_new_positions(drawdown_state):
                        raise RiskLimitExceededError(
                            f"Drawdown protection active: {drawdown_state.status.value}. "
                            f"Current drawdown: {drawdown_state.current_drawdown:.2%}. "
                            f"New positions not allowed."
                        )

                    # Calculate adjusted quantity if in warning (don't mutate order)
                    if self.drawdown_protection.should_reduce_positions(drawdown_state):
                        multiplier = self.drawdown_protection.get_position_size_multiplier(drawdown_state)
                        if multiplier < 1.0:
                            adjusted_quantity = order.quantity * Decimal(str(multiplier))
                            logger.warning(
                                "position_size_reduced_for_drawdown",
                                order_id=order.id,
                                original_quantity=str(order.quantity),
                                adjusted_quantity=str(adjusted_quantity),
                                multiplier=multiplier,
                                drawdown=drawdown_state.current_drawdown,
                            )
            elif current_equity is not None and not self.drawdown_protection_enabled:
                # Track drawdown for logging purposes but don't block trades
                with self.latency_tracker.measure_component("drawdown_check"):
                    drawdown_state = self.drawdown_protection.update_equity(current_equity)
                    if drawdown_state.current_drawdown > 0.15:  # Log warning above 15%
                        logger.warning(
                            "drawdown_tracking_only",
                            current_drawdown=f"{drawdown_state.current_drawdown:.2%}",
                            status=drawdown_state.status.value,
                            reason="Drawdown protection disabled - logging only",
                        )

            # Check time decay risk
            with self.latency_tracker.measure_component("time_decay_check"):
                self.check_time_decay_risk(market, reference_time=reference_time)

            # Check liquidity risk (use adjusted quantity if available)
            quantity_to_check = adjusted_quantity if adjusted_quantity is not None else order.quantity
            with self.latency_tracker.measure_component("liquidity_check"):
                self.check_liquidity_risk(market, quantity_to_check, entry_price=order.price)

            # Check position limits — cap to remaining capacity instead of rejecting
            with self.latency_tracker.measure_component("position_limits_check"):
                effective_quantity = adjusted_quantity if adjusted_quantity is not None else order.quantity
                if self.settings.max_position_size is not None:
                    with self.database.session() as session:
                        position_repo = PositionRepository(session)
                        current_position = position_repo.get(
                            market_id=order.market_id,
                            outcome_id=order.outcome_id,
                        )

                        current_qty = current_position.quantity if current_position else Decimal("0")

                        if order.side == OrderSide.BUY:
                            remaining_capacity = max(
                                Decimal("0"),
                                self.settings.max_position_size - current_qty,
                            )
                        else:
                            remaining_capacity = effective_quantity  # Sells not capped by position limit

                        if effective_quantity > remaining_capacity:
                            if remaining_capacity < Decimal("0.01"):
                                raise RiskLimitExceededError(
                                    f"No remaining position capacity for {order.market_id} "
                                    f"(current: {current_qty}, limit: {self.settings.max_position_size})"
                                )
                            adjusted_quantity = remaining_capacity
                            logger.info(
                                "order_capped_to_remaining_capacity",
                                order_id=order.id,
                                market_id=order.market_id,
                                original_quantity=str(effective_quantity),
                                adjusted_quantity=str(adjusted_quantity),
                                current_quantity=str(current_qty),
                                max_position_size=str(self.settings.max_position_size),
                            )

            # Check category exposure — cap to remaining category capacity
            if market.category and self.settings.max_position_size is not None:
                with self.latency_tracker.measure_component("category_exposure_check"):
                    effective_quantity = adjusted_quantity if adjusted_quantity is not None else order.quantity
                    category_exposure = self._calculate_category_exposure(market.category)
                    max_category = self.settings.max_position_size * Decimal("5")
                    category_remaining = max(Decimal("0"), max_category - category_exposure)

                    if effective_quantity > category_remaining:
                        if category_remaining < Decimal("0.01"):
                            raise RiskLimitExceededError(
                                f"Category '{market.category}' at capacity "
                                f"({category_exposure} / {max_category})"
                            )
                        adjusted_quantity = category_remaining
                        logger.info(
                            "order_capped_for_category_exposure",
                            order_id=order.id,
                            market_id=order.market_id,
                            category=market.category,
                            original_quantity=str(effective_quantity),
                            adjusted_quantity=str(adjusted_quantity),
                            category_exposure=str(category_exposure),
                            max_category_exposure=str(max_category),
                        )

            logger.info(
                "order_risk_validated",
                order_id=order.id,
                market_id=market.id,
                adjusted_quantity=str(adjusted_quantity) if adjusted_quantity else None,
            )
            return True, adjusted_quantity

    def _calculate_market_exposure(self, market_id: str) -> Decimal:
        """Calculate total exposure for a market.

        Args:
            market_id: Market ID.

        Returns:
            Total exposure in base currency.
        """
        with self.latency_tracker.measure_component("market_exposure_query"):
            with self.database.session() as session:
                from polytrader.data.storage.models import PositionModel

                positions = session.query(PositionModel).filter(
                    PositionModel.market_id == market_id
                ).all()

                total = Decimal("0")
                for pos in positions:
                    # Use current price if available, otherwise entry price, otherwise 0
                    price = pos.current_price if pos.current_price else (pos.entry_price if pos.entry_price else Decimal("0"))
                    # Calculate exposure as absolute value of position value
                    position_value = abs(pos.quantity * price)
                    total += position_value

                return total

    def _calculate_category_exposure(self, category: str) -> Decimal:
        """Calculate total exposure for a category.

        Args:
            category: Market category.

        Returns:
            Total exposure in base currency.
        """
        with self.latency_tracker.measure_component("category_exposure_query"):
            with self.database.session() as session:
                from polytrader.data.storage.models import PositionModel, MarketModel

                # Join positions with markets to filter by category
                positions = (
                    session.query(PositionModel)
                    .join(MarketModel, PositionModel.market_id == MarketModel.id)
                    .filter(MarketModel.category == category)
                    .all()
                )

                total = Decimal("0")
                for pos in positions:
                    price = pos.current_price if pos.current_price else (pos.entry_price if pos.entry_price else Decimal("0"))
                    position_value = abs(pos.quantity * price)
                    total += position_value

                return total
