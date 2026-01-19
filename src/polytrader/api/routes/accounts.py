"""
Account management API endpoints.
"""

from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from polytrader.api.models import AccountResponse
from polytrader.data.storage import AccountRepository, get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter()


class CreateAccountRequest(BaseModel):
    """Request to create a new account."""

    account_id: str
    initial_cash: Decimal


class UpdateAccountRequest(BaseModel):
    """Request to update an account."""

    equity: Optional[Decimal] = None
    cash: Optional[Decimal] = None
    margin_used: Optional[Decimal] = None
    margin_available: Optional[Decimal] = None
    unrealized_pnl: Optional[Decimal] = None
    realized_pnl: Optional[Decimal] = None


class UpdateCashRequest(BaseModel):
    """Request to update cash balance."""

    delta: Decimal


class UpdateEquityRequest(BaseModel):
    """Request to update equity."""

    equity: Decimal


@router.get("", response_model=list[AccountResponse])
async def list_accounts():
    """List all accounts."""
    try:
        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            # Get all accounts - we'll need to add a list_all method or query directly
            from polytrader.data.storage.models import AccountModel
            accounts = session.query(AccountModel).all()

            return [
                AccountResponse(
                    account_id=acc.account_id,
                    equity=float(acc.equity),
                    cash=float(acc.cash),
                    margin_used=float(acc.margin_used),
                    margin_available=float(acc.margin_available),
                    unrealized_pnl=float(acc.unrealized_pnl),
                    realized_pnl=float(acc.realized_pnl),
                    updated_at=acc.updated_at,
                )
                for acc in accounts
            ]
    except Exception as e:
        # If table doesn't exist, return empty list instead of error
        error_str = str(e).lower()
        if "does not exist" in error_str or "undefinedtable" in error_str:
            logger.warning("accounts_table_not_found", error=str(e))
            return []
        logger.error("list_accounts_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to list accounts: {str(e)}")


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(account_id: str):
    """Get account details."""
    try:
        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            account = repo.get(account_id)

            if not account:
                raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

            return AccountResponse(
                account_id=account.account_id,
                equity=float(account.equity),
                cash=float(account.cash),
                margin_used=float(account.margin_used),
                margin_available=float(account.margin_available),
                unrealized_pnl=float(account.unrealized_pnl),
                realized_pnl=float(account.realized_pnl),
                updated_at=account.updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_account_failed", account_id=account_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get account: {str(e)}")


@router.post("", response_model=AccountResponse)
async def create_account(request: CreateAccountRequest):
    """Create a new account."""
    try:
        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            account = repo.get_or_create(request.account_id, request.initial_cash)
            session.commit()
            session.refresh(account)

            return AccountResponse(
                account_id=account.account_id,
                equity=float(account.equity),
                cash=float(account.cash),
                margin_used=float(account.margin_used),
                margin_available=float(account.margin_available),
                unrealized_pnl=float(account.unrealized_pnl),
                realized_pnl=float(account.realized_pnl),
                updated_at=account.updated_at,
            )
    except Exception as e:
        logger.error("create_account_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to create account: {str(e)}")


@router.put("/{account_id}", response_model=AccountResponse)
async def update_account(account_id: str, request: UpdateAccountRequest):
    """Update an account."""
    try:
        from polytrader.core.models import Account

        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            existing = repo.get(account_id)

            if not existing:
                raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

            # Create Account model with updates
            account = Account(
                account_id=account_id,
                equity=request.equity if request.equity is not None else existing.equity,
                cash=request.cash if request.cash is not None else existing.cash,
                margin_used=request.margin_used if request.margin_used is not None else existing.margin_used,
                margin_available=request.margin_available if request.margin_available is not None else existing.margin_available,
                unrealized_pnl=request.unrealized_pnl if request.unrealized_pnl is not None else existing.unrealized_pnl,
                realized_pnl=request.realized_pnl if request.realized_pnl is not None else existing.realized_pnl,
            )

            updated = repo.update(account)
            session.commit()
            session.refresh(updated)

            return AccountResponse(
                account_id=updated.account_id,
                equity=float(updated.equity),
                cash=float(updated.cash),
                margin_used=float(updated.margin_used),
                margin_available=float(updated.margin_available),
                unrealized_pnl=float(updated.unrealized_pnl),
                realized_pnl=float(updated.realized_pnl),
                updated_at=updated.updated_at,
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("update_account_failed", account_id=account_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to update account: {str(e)}")


@router.post("/{account_id}/update-cash", response_model=AccountResponse)
async def update_account_cash(account_id: str, request: UpdateCashRequest):
    """Update account cash balance."""
    try:
        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            updated = repo.update_cash(account_id, request.delta)
            session.commit()
            session.refresh(updated)

            return AccountResponse(
                account_id=updated.account_id,
                equity=float(updated.equity),
                cash=float(updated.cash),
                margin_used=float(updated.margin_used),
                margin_available=float(updated.margin_available),
                unrealized_pnl=float(updated.unrealized_pnl),
                realized_pnl=float(updated.realized_pnl),
                updated_at=updated.updated_at,
            )
    except Exception as e:
        logger.error("update_cash_failed", account_id=account_id, error=str(e))
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        raise HTTPException(status_code=500, detail=f"Failed to update cash: {str(e)}")


@router.post("/{account_id}/update-equity", response_model=AccountResponse)
async def update_account_equity(account_id: str, request: UpdateEquityRequest):
    """Update account equity."""
    try:
        database = get_database()
        with database.session() as session:
            repo = AccountRepository(session)
            updated = repo.update_equity(account_id, request.equity)
            session.commit()
            session.refresh(updated)

            return AccountResponse(
                account_id=updated.account_id,
                equity=float(updated.equity),
                cash=float(updated.cash),
                margin_used=float(updated.margin_used),
                margin_available=float(updated.margin_available),
                unrealized_pnl=float(updated.unrealized_pnl),
                realized_pnl=float(updated.realized_pnl),
                updated_at=updated.updated_at,
            )
    except Exception as e:
        logger.error("update_equity_failed", account_id=account_id, error=str(e))
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        raise HTTPException(status_code=500, detail=f"Failed to update equity: {str(e)}")
