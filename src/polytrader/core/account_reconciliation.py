"""
Account balance reconciliation service.

Reconciles account balances by comparing transaction history with actual account state.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.account_service import AccountService
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories import AccountTransactionRepository

logger = get_logger(__name__)


@dataclass
class ReconciliationReport:
    """Reconciliation report results."""

    account_id: str
    reconciliation_date: datetime
    actual_balance: Decimal
    expected_balance: Decimal
    actual_equity: Decimal
    expected_equity: Decimal
    balance_discrepancy: Decimal
    equity_discrepancy: Decimal
    is_balanced: bool
    transaction_count: int
    discrepancies: list[dict]
    summary: str


class AccountReconciliationService:
    """Service for reconciling account balances."""

    def __init__(self, database: Optional[Database] = None) -> None:
        """Initialize reconciliation service.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.account_service = AccountService(database=self.database)

    def reconcile_account(
        self,
        account_id: str = "default",
        reconciliation_date: Optional[datetime] = None,
    ) -> ReconciliationReport:
        """Reconcile account balance for a specific date.

        Compares expected balance (calculated from transactions) with actual balance.

        Args:
            account_id: Account identifier.
            reconciliation_date: Date to reconcile (default: now).

        Returns:
            Reconciliation report.
        """
        if reconciliation_date is None:
            reconciliation_date = datetime.now(timezone.utc)

        # Get actual account state
        try:
            account = self.account_service.get_account(account_id)
            actual_balance = account.cash
            actual_equity = account.equity
        except Exception as e:
            logger.error("reconciliation_failed_get_account", account_id=account_id, error=str(e))
            raise

        # Get all transactions and process within session (ORM objects need active session)
        with self.database.session() as session:
            transaction_repo = AccountTransactionRepository(session)
            transactions = transaction_repo.get_by_account(
                account_id=account_id,
                end_date=reconciliation_date,
                limit=10000,
            )

            # Warn if transaction limit reached (reconciliation may be incomplete)
            if len(transactions) == 10000:
                logger.warning(
                    "reconciliation_transaction_limit_reached",
                    account_id=account_id,
                    limit=10000,
                    message="Transaction count may exceed limit - reconciliation incomplete"
                )

            # Calculate expected balance from transactions
            # Transactions are ordered by created_at DESC (newest first), reverse for chronological order
            transactions_chronological = list(reversed(transactions)) if transactions else []

            if transactions_chronological:
                # Get initial balance from oldest transaction (first in chronological list)
                initial_balance = transactions_chronological[0].balance_before
                # Sum all transaction amounts
                total_delta = sum(t.amount for t in transactions_chronological)
                expected_balance = initial_balance + total_delta

                # For equity, use the newest transaction's equity_after (last in chronological list)
                expected_equity = (
                    transactions_chronological[-1].equity_after
                    if transactions_chronological[-1].equity_after
                    else expected_balance
                )
            else:
                # No transactions, expected balance is current balance
                initial_balance = actual_balance
                expected_balance = actual_balance
                expected_equity = actual_equity

            # Calculate discrepancies
            balance_discrepancy = actual_balance - expected_balance
            equity_discrepancy = actual_equity - expected_equity

            # Check if balanced (allow small rounding differences)
            tolerance = Decimal("0.01")  # 1 cent tolerance
            is_balanced = abs(balance_discrepancy) <= tolerance and abs(equity_discrepancy) <= tolerance

            # Find discrepancies in transaction sequence
            discrepancies = []
            if not is_balanced and transactions_chronological:
                # Check each transaction for consistency
                running_balance = initial_balance
                for transaction in transactions_chronological:
                    if abs(transaction.balance_before - running_balance) > tolerance:
                        discrepancies.append(
                            {
                                "transaction_id": transaction.id,
                                "transaction_type": transaction.transaction_type,
                                "expected_balance_before": running_balance,
                                "actual_balance_before": transaction.balance_before,
                                "discrepancy": transaction.balance_before - running_balance,
                                "created_at": transaction.created_at.isoformat() if transaction.created_at else None,
                            }
                        )
                    running_balance = transaction.balance_after

            transaction_count = len(transactions)
        # Session closed — all ORM attribute access is done above

        # Generate summary (uses only plain Python values, no ORM access)
        if is_balanced:
            summary = f"Account {account_id} is balanced. Balance: {actual_balance}, Equity: {actual_equity}"
        else:
            summary = (
                f"Account {account_id} has discrepancies. "
                f"Balance: {balance_discrepancy}, Equity: {equity_discrepancy}. "
                f"Found {len(discrepancies)} transaction inconsistencies."
            )

        report = ReconciliationReport(
            account_id=account_id,
            reconciliation_date=reconciliation_date,
            actual_balance=actual_balance,
            expected_balance=expected_balance,
            actual_equity=actual_equity,
            expected_equity=expected_equity,
            balance_discrepancy=balance_discrepancy,
            equity_discrepancy=equity_discrepancy,
            is_balanced=is_balanced,
            transaction_count=transaction_count,
            discrepancies=discrepancies,
            summary=summary,
        )

        if is_balanced:
            logger.info(
                "reconciliation_passed",
                account_id=account_id,
                balance=actual_balance,
                equity=actual_equity,
            )
        else:
            logger.warning(
                "reconciliation_failed",
                account_id=account_id,
                balance_discrepancy=balance_discrepancy,
                equity_discrepancy=equity_discrepancy,
                discrepancies_count=len(discrepancies),
            )

        return report

    def reconcile_daily(self, account_id: str = "default", date: Optional[datetime] = None) -> ReconciliationReport:
        """Reconcile account for end of day.

        Args:
            account_id: Account identifier.
            date: Date to reconcile (default: today).

        Returns:
            Reconciliation report.
        """
        if date is None:
            from datetime import date as date_type

            date = datetime.combine(date_type.today(), datetime.max.time())

        return self.reconcile_account(account_id, date)

    def get_reconciliation_summary(self, account_id: str = "default") -> dict:
        """Get reconciliation summary for account.

        Args:
            account_id: Account identifier.

        Returns:
            Summary dictionary.
        """
        report = self.reconcile_account(account_id)

        return {
            "account_id": report.account_id,
            "is_balanced": report.is_balanced,
            "balance_discrepancy": str(report.balance_discrepancy),
            "equity_discrepancy": str(report.equity_discrepancy),
            "transaction_count": report.transaction_count,
            "discrepancies_count": len(report.discrepancies),
            "summary": report.summary,
        }
