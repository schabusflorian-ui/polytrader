"""
Account management API endpoints.

NOTE: Database operations use asyncio.to_thread() to prevent blocking the event loop.
"""

import asyncio
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from polytrader.api.models import AccountResponse
from polytrader.data.storage import AccountRepository, get_database
from polytrader.core.logging import get_logger

logger = get_logger(__name__)
router = APIRouter()


def _get_db():
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()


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


def _list_accounts_sync(limit: int) -> list[AccountResponse]:
    """Synchronous helper for listing accounts (runs in thread pool)."""
    from polytrader.data.storage.models import AccountModel
    
    database = _get_db()
    with database.session() as session:
        accounts = session.query(AccountModel).limit(limit).all()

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


@router.get("", response_model=list[AccountResponse])
async def list_accounts(
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of results"),
):
    """List all accounts with pagination."""
    try:
        return await asyncio.to_thread(_list_accounts_sync, limit)
    except Exception as e:
        # If table doesn't exist, return empty list instead of error
        error_str = str(e).lower()
        if "does not exist" in error_str or "undefinedtable" in error_str:
            logger.warning("accounts_table_not_found", error=str(e))
            return []
        logger.error("list_accounts_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to list accounts: {str(e)}")


def _get_account_sync(account_id: str) -> Optional[AccountResponse]:
    """Synchronous helper for getting an account (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get(account_id)

        if not account:
            return None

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


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(account_id: str):
    """Get account details."""
    try:
        result = await asyncio.to_thread(_get_account_sync, account_id)

        if not result:
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_account_failed", account_id=account_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to get account: {str(e)}")


def _create_account_sync(account_id: str, initial_cash: Decimal) -> AccountResponse:
    """Synchronous helper for creating an account (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = AccountRepository(session)
        account = repo.get_or_create(account_id, initial_cash)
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


@router.post("", response_model=AccountResponse)
async def create_account(request: CreateAccountRequest):
    """Create a new account."""
    try:
        return await asyncio.to_thread(_create_account_sync, request.account_id, request.initial_cash)
    except Exception as e:
        logger.error("create_account_failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to create account: {str(e)}")


def _update_account_sync(account_id: str, request: UpdateAccountRequest) -> Optional[AccountResponse]:
    """Synchronous helper for updating an account (runs in thread pool)."""
    from polytrader.core.models import Account

    database = _get_db()
    with database.session() as session:
        repo = AccountRepository(session)
        existing = repo.get(account_id)

        if not existing:
            return None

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


@router.put("/{account_id}", response_model=AccountResponse)
async def update_account(account_id: str, request: UpdateAccountRequest):
    """Update an account."""
    try:
        result = await asyncio.to_thread(_update_account_sync, account_id, request)

        if not result:
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")

        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.error("update_account_failed", account_id=account_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to update account: {str(e)}")


def _update_cash_sync(account_id: str, delta: Decimal) -> AccountResponse:
    """Synchronous helper for updating cash (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = AccountRepository(session)
        updated = repo.update_cash(account_id, delta)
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


@router.post("/{account_id}/update-cash", response_model=AccountResponse)
async def update_account_cash(account_id: str, request: UpdateCashRequest):
    """Update account cash balance."""
    try:
        return await asyncio.to_thread(_update_cash_sync, account_id, request.delta)
    except Exception as e:
        logger.error("update_cash_failed", account_id=account_id, error=str(e))
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        raise HTTPException(status_code=500, detail=f"Failed to update cash: {str(e)}")


def _update_equity_sync(account_id: str, equity: Decimal) -> AccountResponse:
    """Synchronous helper for updating equity (runs in thread pool)."""
    database = _get_db()
    with database.session() as session:
        repo = AccountRepository(session)
        updated = repo.update_equity(account_id, equity)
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


@router.post("/{account_id}/update-equity", response_model=AccountResponse)
async def update_account_equity(account_id: str, request: UpdateEquityRequest):
    """Update account equity."""
    try:
        return await asyncio.to_thread(_update_equity_sync, account_id, request.equity)
    except Exception as e:
        logger.error("update_equity_failed", account_id=account_id, error=str(e))
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        raise HTTPException(status_code=500, detail=f"Failed to update equity: {str(e)}")
