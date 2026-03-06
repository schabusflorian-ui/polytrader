"""
Repository for account and account transaction operations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.data.storage.models import AccountModel, AccountTransactionModel

logger = get_logger(__name__)


class AccountRepository:
    """Repository for account operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, account_id: str, for_update: bool = False) -> Optional[AccountModel]:
        """Get account by ID with optional row-level locking.

        Args:
            account_id: Account identifier.
            for_update: If True, lock row with SELECT FOR UPDATE to prevent
                       concurrent modifications. Critical for preventing race
                       conditions when updating account balance.

        Returns:
            Account model or None if not found.
        """
        query = self.session.query(AccountModel).filter(AccountModel.account_id == account_id)

        if for_update:
            query = query.with_for_update()

        return query.first()

    def create(self, account: "Account") -> AccountModel:
        """Create a new account.

        Args:
            account: Account model.

        Returns:
            Created account model.
        """
        from polytrader.core.models import Account

        db_account = AccountModel(
            account_id=account.account_id,
            equity=account.equity,
            cash=account.cash,
            margin_used=account.margin_used,
            margin_available=account.margin_available,
            unrealized_pnl=account.unrealized_pnl,
            realized_pnl=account.realized_pnl,
        )
        self.session.add(db_account)
        return db_account

    def update(self, account: "Account") -> AccountModel:
        """Update existing account.

        Args:
            account: Account model with updates.

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        db_account = self.get(account.account_id)
        if not db_account:
            raise DataNotFoundError(f"Account not found: {account.account_id}")

        db_account.equity = account.equity
        db_account.cash = account.cash
        db_account.margin_used = account.margin_used
        db_account.margin_available = account.margin_available
        db_account.unrealized_pnl = account.unrealized_pnl
        db_account.realized_pnl = account.realized_pnl
        db_account.updated_at = datetime.now(timezone.utc)

        return db_account

    def get_or_create(self, account_id: str, initial_cash: Decimal) -> AccountModel:
        """Get existing account or create new one.

        Args:
            account_id: Account identifier.
            initial_cash: Initial cash balance.

        Returns:
            Account model (existing or newly created).
        """
        db_account = self.get(account_id)
        if db_account:
            return db_account

        db_account = AccountModel(
            account_id=account_id,
            equity=initial_cash,
            cash=initial_cash,
            margin_used=Decimal("0"),
            margin_available=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
        )
        self.session.add(db_account)
        return db_account

    def update_cash(self, account_id: str, delta: Decimal) -> AccountModel:
        """Update account cash balance.

        Args:
            account_id: Account identifier.
            delta: Cash delta (positive for credit, negative for debit).

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        db_account = self.get(account_id)
        if not db_account:
            raise DataNotFoundError(f"Account not found: {account_id}")

        db_account.cash += delta
        if db_account.cash < 0:
            logger.warning("account_cash_negative", account_id=account_id, cash=db_account.cash)
        db_account.updated_at = datetime.now(timezone.utc)

        return db_account

    def reset(self, account_id: str, initial_cash: Decimal) -> AccountModel:
        """Reset account to initial state (for paper trading bankruptcy reset).

        Directly sets all fields on the DB model, bypassing Pydantic validation
        (which has a cash >= 0 constraint that blocks delta-based updates when
        cash is deeply negative).

        Args:
            account_id: Account identifier.
            initial_cash: Cash to reset to.

        Returns:
            Reset account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        db_account = self.get(account_id, for_update=True)
        if not db_account:
            raise DataNotFoundError(f"Account not found: {account_id}")

        db_account.cash = initial_cash
        db_account.equity = initial_cash
        db_account.realized_pnl = Decimal("0")
        db_account.unrealized_pnl = Decimal("0")
        db_account.margin_used = Decimal("0")
        db_account.margin_available = Decimal("0")
        db_account.updated_at = datetime.now(timezone.utc)

        logger.info(
            "account_reset",
            account_id=account_id,
            initial_cash=str(initial_cash),
        )
        return db_account

    def update_equity(self, account_id: str, equity: Decimal) -> AccountModel:
        """Update account equity.

        Args:
            account_id: Account identifier.
            equity: New equity value.

        Returns:
            Updated account model.

        Raises:
            DataNotFoundError: If account not found.
        """
        db_account = self.get(account_id)
        if not db_account:
            raise DataNotFoundError(f"Account not found: {account_id}")

        db_account.equity = equity
        db_account.updated_at = datetime.now(timezone.utc)

        return db_account


class AccountTransactionRepository:
    """Repository for account transaction operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(
        self,
        account_id: str,
        transaction_type: str,
        amount: Decimal,
        balance_before: Decimal,
        balance_after: Decimal,
        equity_before: Optional[Decimal] = None,
        equity_after: Optional[Decimal] = None,
        reference_id: Optional[str] = None,
        description: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> AccountTransactionModel:
        """Create a new transaction record.

        Args:
            account_id: Account identifier.
            transaction_type: Type of transaction.
            amount: Transaction amount.
            balance_before: Cash balance before transaction.
            balance_after: Cash balance after transaction.
            equity_before: Equity before transaction (optional).
            equity_after: Equity after transaction (optional).
            reference_id: Reference ID (order_id, trade_id, etc.).
            description: Transaction description.
            metadata: Additional metadata.

        Returns:
            Created transaction model.
        """
        transaction = AccountTransactionModel(
            account_id=account_id,
            transaction_type=transaction_type,
            amount=amount,
            balance_before=balance_before,
            balance_after=balance_after,
            equity_before=equity_before,
            equity_after=equity_after,
            reference_id=reference_id,
            description=description,
            metadata=metadata,
        )
        self.session.add(transaction)
        return transaction

    def get_by_account(
        self,
        account_id: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[AccountTransactionModel]:
        """Get transactions for an account.

        Args:
            account_id: Account identifier.
            start_date: Start date filter (optional).
            end_date: End date filter (optional).
            limit: Maximum number of results.

        Returns:
            List of transaction models.
        """
        query = self.session.query(AccountTransactionModel).filter(
            AccountTransactionModel.account_id == account_id
        )

        if start_date:
            query = query.filter(AccountTransactionModel.created_at >= start_date)
        if end_date:
            query = query.filter(AccountTransactionModel.created_at <= end_date)

        return query.order_by(desc(AccountTransactionModel.created_at)).limit(limit).all()

    def get_by_reference(self, reference_id: str) -> list[AccountTransactionModel]:
        """Get transactions by reference ID.

        Args:
            reference_id: Reference ID (order_id, trade_id, etc.).

        Returns:
            List of transaction models.
        """
        return (
            self.session.query(AccountTransactionModel)
            .filter(AccountTransactionModel.reference_id == reference_id)
            .order_by(desc(AccountTransactionModel.created_at))
            .all()
        )

    def get_by_type(
        self,
        account_id: str,
        transaction_type: str,
        limit: int = 1000,
    ) -> list[AccountTransactionModel]:
        """Get transactions by type.

        Args:
            account_id: Account identifier.
            transaction_type: Transaction type.
            limit: Maximum number of results.

        Returns:
            List of transaction models.
        """
        return (
            self.session.query(AccountTransactionModel)
            .filter(
                AccountTransactionModel.account_id == account_id,
                AccountTransactionModel.transaction_type == transaction_type,
            )
            .order_by(desc(AccountTransactionModel.created_at))
            .limit(limit)
            .all()
        )

    def get_balance_at_date(self, account_id: str, date: datetime) -> Optional[Decimal]:
        """Get account balance at a specific date.

        Args:
            account_id: Account identifier.
            date: Date to get balance for.

        Returns:
            Balance at date, or None if no transactions before date.
        """
        transaction = (
            self.session.query(AccountTransactionModel)
            .filter(
                AccountTransactionModel.account_id == account_id,
                AccountTransactionModel.created_at <= date,
            )
            .order_by(desc(AccountTransactionModel.created_at))
            .first()
        )

        if transaction:
            return transaction.balance_after
        return None
