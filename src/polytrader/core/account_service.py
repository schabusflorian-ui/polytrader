"""
Account service for managing account state and bankroll.

Provides high-level interface for account operations including cash updates,
equity calculations, and account initialization.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import Account
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import AccountRepository, AccountTransactionRepository, PositionRepository

logger = get_logger(__name__)


class AccountService:
    """Service for managing account state and bankroll."""

    def __init__(self, database: Optional[Database] = None, validate_price_freshness: bool = True) -> None:
        """Initialize account service.

        Args:
            database: Database instance (uses global if None).
            validate_price_freshness: Enable price freshness validation (default: True).
        """
        self.database = database or get_database()
        self.settings = get_settings()
        self.validate_price_freshness = validate_price_freshness
        self._freshness_validator = None  # Lazy initialization to avoid circular import

    def get_account(self, account_id: str = "default") -> Account:
        """Get account by ID.

        Args:
            account_id: Account identifier (default: "default").

        Returns:
            Account model.

        Raises:
            DataNotFoundError: If account not found.
            ValueError: If account_id is not a string.
        """
        from polytrader.core.exceptions import DataNotFoundError

        # Validate account_id is a string (fixes bug where Session object was passed)
        if not isinstance(account_id, str):
            raise ValueError(
                f"account_id must be a string, got {type(account_id).__name__}. "
                f"Did you accidentally pass a session object? Use account_id='default' instead."
            )

        with self.database.session() as session:
            account_repo = AccountRepository(session)
            db_account = account_repo.get(account_id)

            if not db_account:
                raise DataNotFoundError(f"Account not found: {account_id}")

            return Account(
                account_id=db_account.account_id,
                equity=db_account.equity,
                cash=db_account.cash,
                margin_used=db_account.margin_used,
                margin_available=db_account.margin_available,
                unrealized_pnl=db_account.unrealized_pnl,
                realized_pnl=db_account.realized_pnl,
                updated_at=db_account.updated_at,
            )

    def initialize_account(self, account_id: str = "default", initial_cash: Optional[Decimal] = None) -> Account:
        """Initialize account if it doesn't exist.

        Args:
            account_id: Account identifier (default: "default").
            initial_cash: Initial cash balance (uses default from config if None).

        Returns:
            Account model (existing or newly created).

        Raises:
            ValueError: If account_id is not a string.
        """
        # Validate account_id is a string
        if not isinstance(account_id, str):
            raise ValueError(
                f"account_id must be a string, got {type(account_id).__name__}. "
                f"Did you accidentally pass a session object? Use account_id='default' instead."
            )

        if initial_cash is None:
            # Default to 10000 if not specified
            initial_cash = Decimal("10000")

        with self.database.session() as session:
            account_repo = AccountRepository(session)
            db_account = account_repo.get_or_create(account_id, initial_cash)

            # Check if account already existed (updated_at will be different from initial creation)
            existing = db_account.updated_at != datetime.now(timezone.utc).replace(microsecond=0)

            logger.info(
                "account_initialized",
                account_id=account_id,
                initial_cash=str(initial_cash),
                existing=existing,
            )

            return Account(
                account_id=db_account.account_id,
                equity=db_account.equity,
                cash=db_account.cash,
                margin_used=db_account.margin_used,
                margin_available=db_account.margin_available,
                unrealized_pnl=db_account.unrealized_pnl,
                realized_pnl=db_account.realized_pnl,
                updated_at=db_account.updated_at,
            )

    def update_cash(
        self,
        account_id: str,
        delta: Decimal,
        reason: str = "",
        transaction_type: str = "TRADE",
        reference_id: Optional[str] = None,
        metadata: Optional[dict] = None,
        session: Optional[any] = None,
    ) -> Account:
        """Update account cash balance.

        Args:
            account_id: Account identifier.
            delta: Cash delta (positive for credit, negative for debit).
            reason: Reason for cash update (for logging).
            transaction_type: Type of transaction (TRADE, RESOLUTION, etc.).
            reference_id: Reference ID (order_id, trade_id, market_id).
            metadata: Additional transaction metadata.
            session: Optional existing database session to participate in same transaction.

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        from polytrader.core.exceptions import DataNotFoundError

        # Use provided session or create new one
        if session is not None:
            # Use existing session (caller manages transaction)
            return self._update_cash_in_session(
                session, account_id, delta, reason, transaction_type, reference_id, metadata
            )

        # Create new session (this method manages transaction)
        with self.database.session() as session:
            return self._update_cash_in_session(
                session, account_id, delta, reason, transaction_type, reference_id, metadata
            )

    def _update_cash_in_session(
        self,
        session: any,
        account_id: str,
        delta: Decimal,
        reason: str,
        transaction_type: str,
        reference_id: Optional[str],
        metadata: Optional[dict],
    ) -> Account:
        """Internal method to update cash within an existing session.

        Args:
            session: Database session to use.
            account_id: Account identifier.
            delta: Cash delta (positive for credit, negative for debit).
            reason: Reason for cash update.
            transaction_type: Type of transaction.
            reference_id: Reference ID (optional).
            metadata: Additional metadata (optional).

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        from polytrader.core.exceptions import DataNotFoundError

        account_repo = AccountRepository(session)
        transaction_repo = AccountTransactionRepository(session)

        # Get account before update with row-level lock to prevent race conditions
        # CRITICAL: for_update=True acquires SELECT FOR UPDATE lock, preventing
        # concurrent trades from overwriting each other's balance updates
        db_account_before = account_repo.get(account_id, for_update=True)
        if not db_account_before:
            raise DataNotFoundError(f"Account not found: {account_id}")

        balance_before = db_account_before.cash
        equity_before = db_account_before.equity

        # Update cash
        db_account = account_repo.update_cash(account_id, delta)
        balance_after = db_account.cash

        # Recalculate equity within the SAME session to avoid self-deadlock.
        # Before this fix, calculate_equity() opened a second session that tried
        # to UPDATE the accounts row while this session held a FOR UPDATE lock,
        # causing LockNotAvailable on every trade.
        equity_after = self.calculate_equity(account_id, session=session)
        db_account = account_repo.update_equity(account_id, equity_after)

        # Log transaction
        transaction_repo.create(
            account_id=account_id,
            transaction_type=transaction_type,
            amount=delta,
            balance_before=balance_before,
            balance_after=balance_after,
            equity_before=equity_before,
            equity_after=equity_after,
            reference_id=reference_id,
            description=reason or f"{transaction_type}: {delta}",
            metadata=metadata,
        )

        logger.info(
            "account_cash_updated",
            account_id=account_id,
            delta=str(delta),
            new_cash=str(balance_after),
            reason=reason,
        )

        return Account(
            account_id=db_account.account_id,
            equity=db_account.equity,
            cash=db_account.cash,
            margin_used=db_account.margin_used,
            margin_available=db_account.margin_available,
            unrealized_pnl=db_account.unrealized_pnl,
            realized_pnl=db_account.realized_pnl,
            updated_at=db_account.updated_at,
        )

    def update_equity(
        self,
        account_id: str,
        equity: Decimal,
        reason: str = "",
        reference_id: Optional[str] = None,
    ) -> Account:
        """Update account equity.

        Args:
            account_id: Account identifier.
            equity: New equity value.
            reason: Reason for equity update (for logging).
            reference_id: Reference ID (optional).

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        from polytrader.core.exceptions import DataNotFoundError

        with self.database.session() as session:
            account_repo = AccountRepository(session)
            transaction_repo = AccountTransactionRepository(session)

            # Get account before update
            db_account_before = account_repo.get(account_id)
            if not db_account_before:
                raise DataNotFoundError(f"Account not found: {account_id}")

            balance_before = db_account_before.cash
            equity_before = db_account_before.equity

            # Update equity
            db_account = account_repo.update_equity(account_id, equity)
            equity_after = equity

            # Log transaction if equity changed
            if equity_before != equity_after:
                transaction_repo.create(
                    account_id=account_id,
                    transaction_type="EQUITY_UPDATE",
                    amount=equity_after - equity_before,
                    balance_before=balance_before,
                    balance_after=balance_before,  # Cash unchanged
                    equity_before=equity_before,
                    equity_after=equity_after,
                    reference_id=reference_id,
                    description=reason or f"Equity update: {equity_before} -> {equity_after}",
                    metadata=None,
                )

            logger.debug(
                "account_equity_updated",
                account_id=account_id,
                equity=str(equity),
            )

            return Account(
                account_id=db_account.account_id,
                equity=db_account.equity,
                cash=db_account.cash,
                margin_used=db_account.margin_used,
                margin_available=db_account.margin_available,
                unrealized_pnl=db_account.unrealized_pnl,
                realized_pnl=db_account.realized_pnl,
                updated_at=db_account.updated_at,
            )

    def calculate_equity(self, account_id: str, session=None) -> Decimal:
        """Calculate account equity from cash and position market values.

        Equity = cash + sum(current_price * qty for all positions)

        Args:
            account_id: Account identifier.
            session: Optional existing database session. When provided, operates
                within the caller's transaction (avoids opening a second session
                that would deadlock against a FOR UPDATE lock held by the caller).

        Returns:
            Calculated equity.
        """
        if session is not None:
            return self._calculate_equity_in_session(session, account_id)

        with self.database.session() as new_session:
            return self._calculate_equity_in_session(new_session, account_id)

    def _calculate_equity_in_session(self, session, account_id: str) -> Decimal:
        """Calculate equity within an existing session.

        Updates unrealized_pnl as a side effect on the account ORM object.
        The caller (or context manager) is responsible for committing.
        """
        account_repo = AccountRepository(session)
        position_repo = PositionRepository(session)

        # Get account cash
        db_account = account_repo.get(account_id)
        if not db_account:
            return Decimal("0")

        cash = db_account.cash

        # Get all positions and calculate their value and unrealized P&L
        positions = position_repo.get_all_active_positions()
        positions_value = Decimal("0")
        unrealized_pnl = Decimal("0")

        for position in positions:
            # Use outcome_token_quantity (Polymarket tokens) with fallback to quantity
            qty = position.outcome_token_quantity or position.quantity
            if position.current_price and qty:
                # Validate price freshness before using it
                if self.validate_price_freshness:
                    # Lazy import to avoid circular dependency
                    if self._freshness_validator is None:
                        from polytrader.execution.polymarket.price_freshness import PriceFreshnessValidator
                        self._freshness_validator = PriceFreshnessValidator()

                    is_fresh = self._freshness_validator.validate_position_price(
                        position_id=position.id,
                        position_current_price=position.current_price,
                        position_updated_at=position.updated_at,
                        raise_on_stale=False,  # Log warnings but don't fail equity calculation
                    )
                    if not is_fresh:
                        logger.warning(
                            "position_price_stale_using_last_known",
                            position_id=position.id,
                            market_id=position.market_id,
                            outcome_id=position.outcome_id,
                            current_price=str(position.current_price),
                            updated_at=str(position.updated_at),
                            message="Using last-known price for equity (stale but better than skipping)",
                        )
                        # Continue with stale price — understating equity by
                        # skipping positions entirely is worse than using a
                        # slightly outdated price.

                # Position value = current_price * quantity
                position_value = position.current_price * qty
                positions_value += position_value

                # Unrealized P&L = (current_price - entry_price) * quantity
                if position.entry_price:
                    position_pnl = (position.current_price - position.entry_price) * qty
                    unrealized_pnl += position_pnl

        # Equity = cash + market value of positions
        # positions_value (current_price * qty) already includes unrealized P&L,
        # so we must NOT add unrealized_pnl separately (that would double-count).
        equity = cash + positions_value

        # Update account unrealized_pnl field (committed by caller or context manager)
        db_account.unrealized_pnl = unrealized_pnl

        logger.debug(
            "equity_calculated",
            account_id=account_id,
            cash=str(cash),
            positions_value=str(positions_value),
            unrealized_pnl=str(unrealized_pnl),
            equity=str(equity),
        )

        return equity

    def get_buying_power(self, account_id: str) -> Decimal:
        """Get account buying power.

        Buying power = cash + margin_available

        Args:
            account_id: Account identifier.

        Returns:
            Buying power.
        """
        account = self.get_account(account_id)
        return account.buying_power()

    def get_transaction_history(
        self,
        account_id: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[dict]:
        """Get transaction history for an account.

        Args:
            account_id: Account identifier.
            start_date: Start date filter (optional).
            end_date: End date filter (optional).
            limit: Maximum number of results.

        Returns:
            List of transaction dictionaries.
        """
        with self.database.session() as session:
            transaction_repo = AccountTransactionRepository(session)
            transactions = transaction_repo.get_by_account(account_id, start_date, end_date, limit)

            return [
                {
                    "id": t.id,
                    "account_id": t.account_id,
                    "transaction_type": t.transaction_type,
                    "amount": t.amount,
                    "balance_before": t.balance_before,
                    "balance_after": t.balance_after,
                    "equity_before": t.equity_before,
                    "equity_after": t.equity_after,
                    "reference_id": t.reference_id,
                    "description": t.description,
                    "metadata": t.metadata,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                }
                for t in transactions
            ]

    def get_all_positions(self, account_id: str) -> list:
        """Get all active positions for an account.

        Args:
            account_id: Account identifier.

        Returns:
            List of Position models.
        """
        from polytrader.core.models import Position

        with self.database.session() as session:
            position_repo = PositionRepository(session)
            db_positions = position_repo.get_all_active_positions()

            # Filter by account_id if needed (depends on schema)
            # For now, return all positions as we have a single account
            return [
                Position(
                    market_id=p.market_id,
                    outcome_id=p.outcome_id,
                    quantity=p.quantity or Decimal("0"),
                    outcome_token_quantity=p.outcome_token_quantity,
                    entry_price=p.entry_price,
                    current_price=p.current_price,
                    strategy_id=p.strategy_id if hasattr(p, "strategy_id") else None,
                    updated_at=p.updated_at or datetime.now(timezone.utc),
                )
                for p in db_positions
            ]

    def get_positions_for_strategy(self, strategy_id: str) -> list:
        """Get all active positions for a specific strategy.

        Args:
            strategy_id: Strategy identifier.

        Returns:
            List of Position models for the strategy.
        """
        from polytrader.core.models import Position

        with self.database.session() as session:
            position_repo = PositionRepository(session)
            db_positions = position_repo.get_all_active_positions()

            # Filter by strategy_id
            strategy_positions = [
                Position(
                    market_id=p.market_id,
                    outcome_id=p.outcome_id,
                    quantity=p.quantity or Decimal("0"),
                    outcome_token_quantity=p.outcome_token_quantity,
                    entry_price=p.entry_price,
                    current_price=p.current_price,
                    strategy_id=p.strategy_id if hasattr(p, "strategy_id") else None,
                    updated_at=p.updated_at or datetime.now(timezone.utc),
                )
                for p in db_positions
                if hasattr(p, "strategy_id") and p.strategy_id == strategy_id
            ]

            return strategy_positions

