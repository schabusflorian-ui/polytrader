"""
Repository for market, outcome, and orderbook snapshot operations.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional, Generator

from sqlalchemy import and_, desc, or_, text
from sqlalchemy.exc import IntegrityError, ProgrammingError, StatementError
from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.data.storage.latency_wrapper import track_query_latency
from polytrader.data.storage.models import (
    MarketAliasModel,
    MarketModel,
    OrderbookSnapshotModel,
    OutcomeModel,
)

logger = get_logger(__name__)


def _numeric_equal(db_val, new_val, tolerance=Decimal("0.0001")) -> bool:
    """Compare numeric values with tolerance to handle float/Decimal coercion.

    When SQLAlchemy loads a Numeric column it returns Decimal, but the API
    may provide float. Direct ``!=`` can flag unchanged values as dirty due
    to representation differences. Using a small tolerance avoids spurious
    UPDATEs (and thus unnecessary row locks).
    """
    if db_val is None and new_val is None:
        return True
    if db_val is None or new_val is None:
        return False
    try:
        return abs(Decimal(str(db_val)) - Decimal(str(new_val))) < tolerance
    except Exception:
        return db_val == new_val


class MarketRepository:
    """Repository for market operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    @staticmethod
    def _validate_market_id(market_id: str) -> None:
        """Validate that market ID is in correct format (numeric, not slug or condition_id).

        Args:
            market_id: Market ID to validate.

        Raises:
            ValueError: If market ID is in invalid format.
        """
        if not market_id:
            raise ValueError("Market ID cannot be empty")

        market_id_str = str(market_id)

        # Reject condition IDs (hex strings starting with 0x)
        if market_id_str.startswith("0x"):
            raise ValueError(
                f"Invalid market ID format: {market_id}. "
                f"Condition IDs (0x...) cannot be used as primary keys. "
                f"Use numeric Polymarket ID instead."
            )

        # Reject slugs (contain hyphens)
        if "-" in market_id_str:
            raise ValueError(
                f"Invalid market ID format: {market_id}. "
                f"Market slugs (e.g., 'will-khabib-win-his-ufc-254-fight') cannot be used as IDs. "
                f"Use numeric Polymarket ID instead."
            )

        # Verify it's a valid numeric or alphanumeric ID
        # Valid: "123456789", "abc123"
        # Invalid: "will-khabib-win" (already caught by hyphen check)
        try:
            # Must be convertible to int for numeric IDs
            int(market_id)
        except ValueError:
            # If not pure numeric, it might be alphanumeric (rare but possible)
            # Already checked for hyphens and 0x above
            if not market_id_str.isalnum():
                raise ValueError(
                    f"Invalid market ID format: {market_id}. "
                    f"Market ID must be numeric or alphanumeric without special characters."
                )

    @staticmethod
    def _is_hex_market_id(market_id: str) -> bool:
        """Return True if market_id looks like a condition_id (0x...)."""
        return bool(market_id and str(market_id).strip().startswith("0x"))

    def create(self, market: Market) -> MarketModel:
        """Create a new market.

        Args:
            market: Market model.

        Returns:
            Created market model.

        Raises:
            ValueError: If market ID is in condition_id format.
        """
        # Validate ID format - reject condition IDs as primary keys
        self._validate_market_id(market.id)

        start_date = market.start_date
        end_date = market.end_date
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        resolution_date = market.resolution_date
        if end_date is not None and resolution_date is not None and resolution_date < end_date:
            resolution_date = end_date  # satisfy check_market_resolution_date
        # Idempotent: if row already exists (e.g. concurrent upsert), update and return it
        existing = self.get(market.id)
        if existing is not None:
            return self._update_market_fields(existing, market)

        db_market = MarketModel(
            id=market.id,
            slug=market.slug,
            question=market.question,
            description=market.description,
            category=market.category,
            status=market.status.value,
            market_type=market.market_type.value if market.market_type else None,
            start_date=start_date,
            end_date=end_date,
            resolution_date=resolution_date,
            resolved_outcome_id=market.resolved_outcome_id,
            volume_total=market.volume_total,
            volume_24h=market.volume_24h,
            liquidity=market.liquidity,
        )
        self.session.add(db_market)
        return db_market

    def get(self, market_id: str) -> Optional[MarketModel]:
        """Get market by ID (resolves aliases: event_id, condition_id, etc.).

        Args:
            market_id: Market ID or any known alias.

        Returns:
            Market model or None if not found.
        """
        row = self.session.query(MarketModel).filter(MarketModel.id == market_id).first()
        if row is not None:
            return row
        try:
            with self.session.begin_nested():
                alias_row = (
                    self.session.query(MarketAliasModel)
                    .filter(MarketAliasModel.alias_id == market_id)
                    .first()
                )
                if alias_row is not None:
                    return (
                        self.session.query(MarketModel)
                        .filter(MarketModel.id == alias_row.canonical_market_id)
                        .first()
                    )
        except ProgrammingError as e:
            err = str(e).lower()
            if "does not exist" in err or "undefined" in err or "relation" in err:
                logger.debug(
                    "market_aliases not available, falling back to condition_id lookup: %s",
                    e,
                )
            else:
                raise
        if market_id and str(market_id).strip().lower().startswith("0x"):
            return (
                self.session.query(MarketModel)
                .filter(MarketModel.condition_id == market_id)
                .first()
            )
        return None

    def get_by_slug(self, slug: str) -> Optional[MarketModel]:
        """Get market by slug.

        Args:
            slug: Market slug.

        Returns:
            Market model or None if not found.
        """
        return self.session.query(MarketModel).filter(MarketModel.slug == slug).first()

    def get_by_condition_id(self, condition_id: str) -> Optional[MarketModel]:
        """Get market by condition_id (hex). Resolves via alias table or markets.condition_id."""
        return self.get(condition_id) if condition_id else None

    def resolve_to_db_market_id(self, wire_id: str) -> Optional[str]:
        """Resolve any wire/API market identifier to numeric DB market_id for FK writes.

        Returns None if wire_id is condition_id (0x...) but row is not yet canonicalized,
        or if market is not found. Callers must not persist condition_id as market_id.
        """
        if not wire_id or not str(wire_id).strip():
            return None
        wire = str(wire_id).strip().lower()
        if wire.startswith("0x"):
            row = self.get_by_condition_id(wire_id)
            if row is None:
                return None
            if self._is_hex_market_id(row.id):
                return None
            return row.id
        if "-" in wire and not wire.startswith("0x"):
            row = self.get_by_slug(wire_id)
            if row is None:
                return None
            if self._is_hex_market_id(row.id):
                return None
            return row.id
        row = self.get(wire_id)
        return row.id if row else None

    def _add_alias(
        self,
        canonical_market_id: str,
        alias_id: str,
        alias_type: Optional[str] = None,
    ) -> None:
        """Store an alias so get(alias_id) resolves to the canonical market. Idempotent."""
        if not alias_id or alias_id == canonical_market_id:
            return
        self.session.execute(
            text(
                """
                INSERT INTO market_aliases (canonical_market_id, alias_id, alias_type)
                VALUES (:canonical, :alias, :atype)
                ON CONFLICT (alias_id) DO NOTHING
                """
            ),
            {"canonical": canonical_market_id, "alias": alias_id, "atype": alias_type},
        )

    def get_or_create(self, market: Market) -> MarketModel:
        """Get existing market or create new one (idempotent on id and slug).

        Under concurrency, another session may insert the same market/slug
        before we do; we handle IntegrityError and return the existing row.

        Args:
            market: Market model.

        Returns:
            Market model (existing or newly created).

        Raises:
            ValueError: If market ID is in condition_id format.
        """
        # Validate ID format - reject condition IDs as primary keys
        self._validate_market_id(market.id)

        # Check by ID first
        db_market = self.get(market.id)
        if db_market:
            return db_market

        # Check by slug (unique constraint) - prevents duplicate slug errors
        if market.slug:
            db_market = self.get_by_slug(market.slug)
            if db_market:
                if self._is_hex_market_id(db_market.id) and not self._is_hex_market_id(market.id):
                    return self._canonicalize_market_id_to_numeric(db_market, market)
                logger.warning(
                    "market_slug_exists_different_id",
                    existing_id=db_market.id,
                    new_id=market.id,
                    slug=market.slug,
                )
                db_market.question = market.question
                db_market.description = market.description
                db_market.category = market.category
                db_market.status = market.status.value
                db_market.volume_total = market.volume_total
                db_market.volume_24h = market.volume_24h
                db_market.liquidity = market.liquidity
                db_market.updated_at = datetime.now(timezone.utc)
                self._add_alias(db_market.id, market.id, "gamma_id")
                if market.condition_id and market.condition_id != db_market.id:
                    self._add_alias(db_market.id, market.condition_id, "condition_id")
                return db_market

        # Try to create, handle race condition
        try:
            return self.create(market)
        except IntegrityError as e:
            self.session.rollback()
            # Another process may have inserted - try to find it
            if market.slug:
                db_market = self.get_by_slug(market.slug)
                if db_market:
                    logger.info(
                        "market_created_by_concurrent_process",
                        market_id=market.id,
                        slug=market.slug,
                    )
                    return db_market
            # Also check by ID in case that was the conflict
            db_market = self.get(market.id)
            if db_market:
                return db_market
            # Re-raise if we can't find the conflicting row
            logger.error(
                "market_integrity_error_unknown",
                market_id=market.id,
                slug=market.slug,
                error=str(e),
            )
            raise

    def upsert(self, market: Market) -> MarketModel:
        """Insert or update market (idempotent on id and slug).

        Unlike get_or_create, this always updates market data if found.
        Handles the case where Polymarket returns the same slug with a different ID.

        Args:
            market: Market model.

        Returns:
            Market model (existing updated or newly created).

        Raises:
            ValueError: If market ID is in condition_id format.
        """
        # Validate ID format - reject condition IDs as primary keys
        self._validate_market_id(market.id)

        # Check by ID first
        db_market = self.get(market.id)
        if db_market:
            return self._update_market_fields(db_market, market)

        # Check by slug (unique constraint) - handles relisted markets
        if market.slug:
            db_market = self.get_by_slug(market.slug)
            if db_market:
                if self._is_hex_market_id(db_market.id) and not self._is_hex_market_id(market.id):
                    return self._canonicalize_market_id_to_numeric(db_market, market)
                logger.warning(
                    "market_slug_exists_different_id",
                    existing_id=db_market.id,
                    new_id=market.id,
                    slug=market.slug,
                )
                self._add_alias(db_market.id, market.id, "gamma_id")
                if market.condition_id and market.condition_id != db_market.id:
                    self._add_alias(db_market.id, market.condition_id, "condition_id")
                return self._update_market_fields(db_market, market)

        # Try to create, handle race condition
        try:
            return self.create(market)
        except IntegrityError:
            self.session.rollback()
            # Refresh session so next read sees committed data from other process
            self.session.expire_all()
            # PK is string(255) - ensure lookup uses same type
            lookup_id = str(market.id)
            # Another process may have inserted - try to find and update
            if market.slug:
                db_market = self.get_by_slug(market.slug)
                if db_market:
                    logger.info(
                        "market_created_by_concurrent_process",
                        market_id=market.id,
                        slug=market.slug,
                    )
                    self._add_alias(db_market.id, market.id, "gamma_id")
                    if market.condition_id and market.condition_id != db_market.id:
                        self._add_alias(db_market.id, market.condition_id, "condition_id")
                    return self._update_market_fields(db_market, market)
            db_market = self.get(lookup_id)
            if db_market:
                return self._update_market_fields(db_market, market)
            # Re-raise if we can't find the conflicting row
            logger.error(
                "market_upsert_integrity_error_unknown",
                market_id=market.id,
                slug=market.slug,
            )
            raise

    def _update_market_fields(self, db_market: MarketModel, market: Market) -> MarketModel:
        """Update market fields from domain model.

        Only assigns attributes whose values actually changed so that
        SQLAlchemy's dirty-tracking can skip the UPDATE entirely when
        nothing is different.  This prevents unnecessary row locks that
        cause cross-service lock-timeout cascades.

        The ``updated_at`` column has an ``onupdate`` trigger on the model
        (models.py) that fires automatically whenever any other column is
        dirty, so we do NOT set it explicitly here.

        Args:
            db_market: Existing database market model.
            market: Domain market model with updated data.

        Returns:
            Updated market model.
        """
        # String / enum fields — simple equality
        if market.question and db_market.question != market.question:
            db_market.question = market.question
        if market.description is not None and db_market.description != market.description:
            db_market.description = market.description
        if market.category and db_market.category != market.category:
            db_market.category = market.category
        if market.status and db_market.status != market.status.value:
            db_market.status = market.status.value

        # Numeric fields — tolerance-based comparison for float/Decimal coercion
        if market.volume_total is not None and not _numeric_equal(db_market.volume_total, market.volume_total):
            db_market.volume_total = market.volume_total
        if market.volume_24h is not None and not _numeric_equal(db_market.volume_24h, market.volume_24h):
            db_market.volume_24h = market.volume_24h
        if market.liquidity is not None and not _numeric_equal(db_market.liquidity, market.liquidity):
            db_market.liquidity = market.liquidity

        if market.condition_id and db_market.condition_id != market.condition_id:
            db_market.condition_id = market.condition_id

        # Do NOT explicitly set updated_at — the column's onupdate trigger
        # handles it automatically when any field above is dirty.
        return db_market

    _TABLES_WITH_MARKET_ID_FK: list[tuple[str, str]] = [
        ("outcomes", "market_id"),
        ("orderbook_snapshots", "market_id"),
        ("ohlcv_bars", "market_id"),
        ("orders", "market_id"),
        ("positions", "market_id"),
        ("trades", "market_id"),
        ("signals", "market_id"),
        ("strategy_results", "market_id"),
        ("strategy_executions", "market_id"),
        ("market_metrics", "market_id"),
        ("unified_signals", "market_id"),
        ("news_events", "market_id"),
        ("social_sentiment", "market_id"),
        ("cross_platform_markets", "polymarket_market_id"),
        ("market_intelligence", "market_id"),
        ("trading_opportunities", "market_id"),
        ("risk_controls", "market_id"),
        ("trader_market_activity", "market_id"),
        ("market_success_metrics", "market_id"),
        ("market_flow_metrics", "market_id"),
        ("cross_market_correlations", "market_id_1"),
        ("cross_market_correlations", "market_id_2"),
        ("whale_alerts", "market_id"),
        ("bet_clv_tracking", "market_id"),
        ("bet_results", "market_id"),
        ("strategy_predictions", "market_id"),
        ("active_positions", "market_id"),
    ]


    def _canonicalize_market_id_to_numeric(
        self, db_market: MarketModel, market: Market
    ) -> MarketModel:
        """Change market row PK from hex (condition_id) to numeric id via INSERT new row, UPDATE children, DELETE old."""
        old_id = db_market.id
        new_id = market.id
        # If numeric row already exists (e.g. same slug discovered with numeric id), merge: repoint children and delete hex row.
        # Use direct SELECT to bypass session identity map so we see rows from same or other transactions.
        existing_row = self.session.execute(
            text("SELECT 1 FROM markets WHERE id = :id"),
            {"id": new_id},
        ).scalar()
        if existing_row is not None:
            for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
                try:
                    with self.session.begin_nested():
                        self.session.execute(
                            text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :old"),
                            {"new_id": new_id, "old": old_id},
                        )
                except (ProgrammingError, StatementError) as e:
                    err = str(e).lower()
                    if "does not exist" in err or "undefinedtable" in err or "relation" in err or "column" in err:
                        logger.debug(
                            "canonicalize_merge_skip_table_missing",
                            table=table_name,
                            error=err[:200],
                        )
                    else:
                        raise
            self.session.execute(text("DELETE FROM markets WHERE id = :old"), {"old": old_id})
            self._add_alias(new_id, old_id, "condition_id")
            self.session.flush()
            logger.info(
                "market_id_canonicalized_to_numeric_merge",
                slug=market.slug,
                old_id=old_id,
                new_id=new_id,
            )
            return self.get(new_id)
        now = datetime.now(timezone.utc)
        start_date = market.start_date
        end_date = market.end_date
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        resolution_date = market.resolution_date
        if end_date is not None and resolution_date is not None and resolution_date < end_date:
            resolution_date = end_date
        # Avoid UNIQUE(slug) conflict: old row still exists with same slug
        insert_slug = (market.slug or "") + "_canon_" + uuid.uuid4().hex if market.slug else ""
        created_at = getattr(db_market, "created_at", None) or now
        self.session.execute(
            text(
                "INSERT INTO markets (id, slug, question, description, category, status, market_type, "
                "start_date, end_date, resolution_date, resolved_outcome_id, volume_total, volume_24h, "
                "liquidity, condition_id, created_at, updated_at) "
                "VALUES (:id, :slug, :question, :description, :category, :status, :market_type, "
                ":start_date, :end_date, :resolution_date, :resolved_outcome_id, :volume_total, :volume_24h, "
                ":liquidity, :condition_id, :created_at, :updated_at)"
            ),
            {
                "id": new_id,
                "slug": insert_slug,
                "question": market.question,
                "description": market.description or "",
                "category": market.category or "",
                "status": market.status.value,
                "market_type": market.market_type.value if market.market_type else None,
                "start_date": start_date,
                "end_date": end_date,
                "resolution_date": resolution_date,
                "resolved_outcome_id": market.resolved_outcome_id,
                "volume_total": market.volume_total,
                "volume_24h": market.volume_24h,
                "liquidity": market.liquidity,
                "condition_id": old_id,
                "created_at": created_at,
                "updated_at": now,
            },
        )
        for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
            try:
                with self.session.begin_nested():
                    self.session.execute(
                        text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :old"),
                        {"new_id": new_id, "old": old_id},
                    )
            except (ProgrammingError, StatementError) as e:
                err = str(e).lower()
                if "does not exist" in err or "undefinedtable" in err or "relation" in err or "column" in err:
                    logger.debug(
                        "canonicalize_skip_table_missing",
                        table=table_name,
                        error=err[:200],
                    )
                else:
                    raise
        self.session.execute(text("DELETE FROM markets WHERE id = :old"), {"old": old_id})
        if market.slug and insert_slug:
            self.session.execute(
                text("UPDATE markets SET slug = :slug WHERE id = :id"),
                {"slug": market.slug, "id": new_id},
            )
        self.session.flush()
        logger.info(
            "market_id_canonicalized_to_numeric",
            slug=market.slug,
            old_id=old_id,
            new_id=new_id,
        )
        result = self.get(new_id)
        return result if result is not None else db_market

    def _canonicalize_market_id_batch(
        self,
        markets_to_canonicalize: list[tuple[MarketModel, Market]]  # (hex_db_market, numeric_market_obj)
    ) -> int:
        """Batch-canonicalize multiple markets in a single transaction.

        Reduces 28 * N separate transactions to 1 transaction with 28 batch UPDATEs.
        Uses CASE statements for efficient bulk updates.

        NOTE: This assumes numeric market rows already exist (created by caller).
        Only updates FKs, deletes old hex rows, and restores slugs.

        Args:
            markets_to_canonicalize: List of (hex_db_market_model, numeric_market_domain) tuples

        Returns:
            Number of markets successfully canonicalized
        """
        if not markets_to_canonicalize:
            return 0

        n = len(markets_to_canonicalize)
        old_ids = [db_market.id for db_market, _ in markets_to_canonicalize]
        new_ids = [market.id for _, market in markets_to_canonicalize]

        logger.info(
            "canonicalize_batch_start",
            batch_size=n,
            markets=[
                {"old": old_ids[i], "new": new_ids[i], "slug": markets_to_canonicalize[i][1].slug}
                for i in range(min(n, 5))  # Log first 5
            ]
        )

        canonicalized_count = 0

        try:
            # Update all FK tables with batch CASE statements
            for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
                try:
                    with self.session.begin_nested():
                        # Build CASE clauses
                        case_clauses = []
                        params = {"old_ids": old_ids}

                        for i, (db_market, market) in enumerate(markets_to_canonicalize):
                            case_clauses.append(f"WHEN {column_name} = :old_{i} THEN :new_{i}")
                            params[f"old_{i}"] = db_market.id
                            params[f"new_{i}"] = market.id

                        case_sql = " ".join(case_clauses)

                        # Execute batch update
                        self.session.execute(
                            text(
                                f"UPDATE {table_name} "
                                f"SET {column_name} = CASE {case_sql} END "
                                f"WHERE {column_name} = ANY(:old_ids)"
                            ),
                            params
                        )
                except (ProgrammingError, StatementError) as e:
                    err = str(e).lower()
                    if "does not exist" in err or "undefinedtable" in err or "relation" in err or "column" in err:
                        logger.debug(
                            "canonicalize_batch_skip_table_missing",
                            table=table_name,
                            batch_size=n,
                            error=err[:200],
                        )
                    else:
                        logger.error(
                            "canonicalize_batch_table_error",
                            table=table_name,
                            batch_size=n,
                            error=str(e)[:500],
                        )
                        raise

            # Delete old hex-based market rows
            self.session.execute(
                text("DELETE FROM markets WHERE id = ANY(:old_ids)"),
                {"old_ids": old_ids}
            )

            # Update slugs and add aliases
            for db_market, market in markets_to_canonicalize:
                if market.slug:
                    self.session.execute(
                        text("UPDATE markets SET slug = :slug WHERE id = :id"),
                        {"slug": market.slug, "id": market.id}
                    )
                # Add alias for old hex ID -> new numeric ID
                self._add_alias(market.id, db_market.id, "condition_id")

            self.session.flush()
            canonicalized_count = n

            logger.info(
                "canonicalize_batch_complete",
                batch_size=n,
                canonicalized_count=canonicalized_count,
            )

        except Exception as e:
            logger.error(
                "canonicalize_batch_failed",
                batch_size=n,
                error=str(e)[:500],
                exc_info=True,
            )
            raise

        return canonicalized_count

    # Number of existing-market updates between intermediate commits.
    # Keeps the row-lock window to ~50ms, preventing cross-service
    # lock-timeout cascades when data-collection and trading loop overlap.
    _UPDATE_COMMIT_CHUNK = 50

    def upsert_batch(self, markets: list[Market], batch_canonicalize: bool = True) -> list[MarketModel]:
        """Batch upsert multiple markets with optional batch canonicalization.

        This is a performance optimization over calling upsert() in a loop.
        When batch_canonicalize=True, markets needing canonicalization are grouped
        and processed together, reducing transaction overhead.

        Existing-market updates commit every ``_UPDATE_COMMIT_CHUNK`` rows so
        that row locks are released quickly, preventing lock-timeout cascades
        when multiple services update the ``markets`` table concurrently.

        Args:
            markets: List of Market domain objects to upsert
            batch_canonicalize: If True, batch-canonicalize hex->numeric markets (default: True)

        Returns:
            List of upserted MarketModel objects (in same order as input)
        """
        if not markets:
            return []

        results: list[MarketModel] = []
        markets_to_canonicalize: list[tuple[MarketModel, Market]] = []
        _existing_update_count = 0

        for market in markets:
            # Validate ID format
            self._validate_market_id(market.id)

            # Check by ID first
            db_market = self.get(market.id)
            if db_market:
                # Update existing market (change detection in _update_market_fields
                # avoids unnecessary UPDATEs for unchanged markets)
                results.append(self._update_market_fields(db_market, market))
                _existing_update_count += 1
                # Intermediate commit: release row locks every N markets so
                # concurrent writers don't wait for the entire batch.
                if _existing_update_count % self._UPDATE_COMMIT_CHUNK == 0:
                    self.session.commit()
                continue

            # Check by slug (handles relisted markets / hex-to-numeric conversion)
            if market.slug:
                db_market = self.get_by_slug(market.slug)
                if db_market:
                    # Hex market found with same slug, numeric ID available
                    if self._is_hex_market_id(db_market.id) and not self._is_hex_market_id(market.id):
                        # Create numeric market row first (will have _canon_ slug temporarily)
                        now = datetime.now(timezone.utc)
                        start_date = market.start_date
                        end_date = market.end_date
                        if start_date is not None and end_date is not None and start_date > end_date:
                            start_date, end_date = end_date, start_date
                        resolution_date = market.resolution_date
                        if end_date is not None and resolution_date is not None and resolution_date < end_date:
                            resolution_date = end_date

                        insert_slug = (market.slug or "") + "_canon_" + uuid.uuid4().hex if market.slug else ""
                        created_at = getattr(db_market, "created_at", None) or now

                        self.session.execute(
                            text(
                                "INSERT INTO markets (id, slug, question, description, category, status, market_type, "
                                "start_date, end_date, resolution_date, resolved_outcome_id, volume_total, volume_24h, "
                                "liquidity, condition_id, created_at, updated_at) "
                                "VALUES (:id, :slug, :question, :description, :category, :status, :market_type, "
                                ":start_date, :end_date, :resolution_date, :resolved_outcome_id, :volume_total, :volume_24h, "
                                ":liquidity, :condition_id, :created_at, :updated_at)"
                            ),
                            {
                                "id": market.id,
                                "slug": insert_slug,
                                "question": market.question,
                                "description": market.description or "",
                                "category": market.category or "",
                                "status": market.status.value,
                                "market_type": market.market_type.value if market.market_type else None,
                                "start_date": start_date,
                                "end_date": end_date,
                                "resolution_date": resolution_date,
                                "resolved_outcome_id": market.resolved_outcome_id,
                                "volume_total": market.volume_total,
                                "volume_24h": market.volume_24h,
                                "liquidity": market.liquidity,
                                "condition_id": db_market.id,  # Store old hex ID in condition_id
                                "created_at": created_at,
                                "updated_at": now,
                            },
                        )

                        # Accumulate for batch canonicalization
                        if batch_canonicalize:
                            markets_to_canonicalize.append((db_market, market))
                            # Add alias immediately so queries work before batch completes
                            self._add_alias(market.id, db_market.id, "gamma_id")
                            if market.condition_id and market.condition_id != market.id:
                                self._add_alias(market.id, market.condition_id, "condition_id")
                            # Return the numeric market (caller can continue working)
                            numeric_market = self.get(market.id)
                            results.append(numeric_market if numeric_market else db_market)
                        else:
                            # Fall back to synchronous canonicalization
                            results.append(self._canonicalize_market_id_to_numeric(db_market, market))
                        continue

                    # Different scenario: same slug, different ID (not hex conversion)
                    logger.warning(
                        "market_slug_exists_different_id",
                        existing_id=db_market.id,
                        new_id=market.id,
                        slug=market.slug,
                    )
                    self._add_alias(db_market.id, market.id, "gamma_id")
                    if market.condition_id and market.condition_id != db_market.id:
                        self._add_alias(db_market.id, market.condition_id, "condition_id")
                    results.append(self._update_market_fields(db_market, market))
                    continue

            # Market doesn't exist - create it
            try:
                results.append(self.create(market))
            except IntegrityError:
                self.session.rollback()
                # Race condition - another process created it
                db_market = self.get(market.id)
                if db_market:
                    results.append(db_market)
                else:
                    logger.error("market_upsert_batch_integrity_error_unknown", market_id=market.id)
                    raise

        # Commit any remaining existing-market updates before canonicalization
        if _existing_update_count % self._UPDATE_COMMIT_CHUNK != 0:
            self.session.commit()

        # Batch-canonicalize all accumulated markets (single transaction)
        if markets_to_canonicalize:
            self._canonicalize_market_id_batch(markets_to_canonicalize)
            logger.info(
                "upsert_batch_canonicalized",
                total_markets=len(markets),
                canonicalized=len(markets_to_canonicalize),
            )

        return results


    def list_open(self, category: Optional[str] = None, limit: int = 100) -> list[MarketModel]:
        """List open markets that haven't passed their end date.

        Args:
            category: Filter by category (optional).
            limit: Maximum number of markets to return.

        Returns:
            List of open market models.
        """
        now = datetime.now(timezone.utc)
        query = self.session.query(MarketModel).filter(
            and_(
                MarketModel.status == "open",
                ~MarketModel.id.like("0x%"),
                # Exclude markets that have passed their end_date
                # Markets with NULL end_date are included (no expiry)
                (MarketModel.end_date.is_(None)) | (MarketModel.end_date > now),
            )
        )
        if category:
            query = query.filter(MarketModel.category == category)
        return query.order_by(desc(MarketModel.volume_24h)).limit(limit).all()

    def list_open_excluding(
        self, exclude_ids: list[str], limit: int = 10
    ) -> list[MarketModel]:
        """List open markets not in exclude_ids, ordered by updated_at DESC.

        Used for market rotation: fetches recently-changed markets outside
        the primary volume-ranked pool, ensuring the signal pipeline
        eventually evaluates all open markets.

        Args:
            exclude_ids: Market IDs to exclude (already in primary pool).
            limit: Maximum number of markets to return.

        Returns:
            List of open market models ordered by most recently updated.
        """
        now = datetime.now(timezone.utc)
        query = self.session.query(MarketModel).filter(
            and_(
                MarketModel.status == "open",
                ~MarketModel.id.like("0x%"),
                (MarketModel.end_date.is_(None)) | (MarketModel.end_date > now),
            )
        )
        if exclude_ids:
            query = query.filter(~MarketModel.id.in_(exclude_ids))
        return query.order_by(desc(MarketModel.updated_at)).limit(limit).all()

    def list_active_by_volume(
        self,
        min_volume_24h: Decimal = Decimal("0"),
        min_liquidity: Decimal = Decimal("0"),
        category: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[MarketModel]:
        """List active markets filtered by volume and liquidity.

        Smart filtering that prioritizes markets with actual trading activity.
        Use this instead of loading ALL markets when you need tradeable markets.

        Args:
            min_volume_24h: Minimum 24h volume (default: 0, returns all).
            min_liquidity: Minimum liquidity (default: 0, returns all).
            category: Filter by category (optional).
            limit: Maximum markets to return (None = no limit).

        Returns:
            List of active market models, ordered by volume.
        """
        now = datetime.now(timezone.utc)
        query = self.session.query(MarketModel).filter(
            and_(
                MarketModel.status == "open",
                ~MarketModel.id.like("0x%"),
                or_(MarketModel.end_date.is_(None), MarketModel.end_date > now),
                MarketModel.volume_24h >= min_volume_24h,
                MarketModel.liquidity >= min_liquidity,
            )
        )

        if category:
            query = query.filter(MarketModel.category == category)

        query = query.order_by(desc(MarketModel.volume_24h))

        if limit:
            query = query.limit(limit)

        return query.all()

    def stream_all_markets(
        self,
        status: Optional[str] = None,
        min_volume_24h: Optional[Decimal] = None,
        batch_size: int = 5000,
    ) -> Generator[MarketModel, None, None]:
        """Stream all markets without loading into memory.

        Memory-efficient method for processing large numbers of markets.
        Uses server-side cursor to stream results.

        Args:
            status: Filter by status (e.g., "open", "resolved").
            min_volume_24h: Optional minimum volume filter.
            batch_size: Number of rows per server round-trip.

        Yields:
            MarketModel instances one at a time.
        """
        query = self.session.query(MarketModel)

        if status:
            query = query.filter(MarketModel.status == status)

        if min_volume_24h is not None:
            query = query.filter(MarketModel.volume_24h >= min_volume_24h)

        # Use yield_per for server-side cursor streaming
        for market in query.order_by(MarketModel.id).yield_per(batch_size):
            yield market

    def get_all_by_category(self, category: str, limit: int = 100) -> list[MarketModel]:
        """Get all markets in a category.

        Args:
            category: Category name.
            limit: Maximum number of markets to return.

        Returns:
            List of market models.
        """
        return (
            self.session.query(MarketModel)
            .filter(MarketModel.category == category)
            .order_by(desc(MarketModel.volume_24h))
            .limit(limit)
            .all()
        )

    def update(self, market: Market) -> MarketModel:
        """Update existing market.

        Args:
            market: Market model with updated data.

        Returns:
            Updated market model.

        Raises:
            DataNotFoundError: If market not found.
        """
        self._validate_market_id(market.id)
        db_market = self.get(market.id)
        if db_market is None:
            raise DataNotFoundError(f"Market not found: {market.id}")

        start_date = market.start_date
        end_date = market.end_date
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        resolution_date = market.resolution_date
        if end_date is not None and resolution_date is not None and resolution_date < end_date:
            resolution_date = end_date  # satisfy check_market_resolution_date
        db_market.slug = market.slug
        db_market.question = market.question
        db_market.description = market.description
        db_market.category = market.category
        db_market.status = market.status.value
        db_market.market_type = market.market_type.value if market.market_type else None
        db_market.start_date = start_date
        db_market.end_date = end_date
        db_market.resolution_date = resolution_date
        db_market.resolved_outcome_id = market.resolved_outcome_id
        db_market.volume_total = market.volume_total
        db_market.volume_24h = market.volume_24h
        db_market.liquidity = market.liquidity
        db_market.updated_at = datetime.now(timezone.utc)

        return db_market


class OutcomeRepository:
    """Repository for outcome operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, outcome: Outcome) -> OutcomeModel:
        """Create a new outcome.

        Args:
            outcome: Outcome model.

        Returns:
            Created outcome model.
        """
        db_outcome = OutcomeModel(
            id=outcome.id,
            market_id=outcome.market_id,
            name=outcome.name,
            clob_token_id=outcome.clob_token_id,
            price=outcome.price,
            resolved_price=outcome.resolved_price,
            is_winning=outcome.is_winning,
        )
        self.session.add(db_outcome)
        return db_outcome

    def get(self, outcome_id: str) -> Optional[OutcomeModel]:
        """Get outcome by ID.

        Args:
            outcome_id: Outcome ID.

        Returns:
            Outcome model or None if not found.
        """
        return self.session.query(OutcomeModel).filter(OutcomeModel.id == outcome_id).first()

    def get_by_clob_token_id(self, clob_token_id: str) -> Optional[OutcomeModel]:
        """Get outcome by CLOB token ID.

        Args:
            clob_token_id: CLOB token ID (large decimal number).

        Returns:
            Outcome model or None if not found.
        """
        return self.session.query(OutcomeModel).filter(OutcomeModel.clob_token_id == clob_token_id).first()

    def get_by_market_and_name(self, market_id: str, name: str) -> Optional[OutcomeModel]:
        """Get outcome by market_id and name (unique constraint).

        Args:
            market_id: Market ID.
            name: Outcome name (e.g. 'Yes', 'No').

        Returns:
            Outcome model or None if not found.
        """
        return (
            self.session.query(OutcomeModel)
            .filter(and_(OutcomeModel.market_id == market_id, OutcomeModel.name == name))
            .first()
        )

    def get_by_market(self, market_id: str) -> list[OutcomeModel]:
        """Get all outcomes for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of outcome models.
        """
        return self.session.query(OutcomeModel).filter(OutcomeModel.market_id == market_id).all()

    def get_by_markets_batch(self, market_ids: list[str]) -> dict[str, list[OutcomeModel]]:
        """Batch load outcomes for multiple markets in one query.
        
        LATENCY OPTIMIZATION: Reduces N queries to 1 query.
        
        Args:
            market_ids: List of market IDs.
            
        Returns:
            Dict mapping market_id → list of outcomes.
        """
        if not market_ids:
            return {}
        
        # Single query for all markets
        outcomes = (
            self.session.query(OutcomeModel)
            .filter(OutcomeModel.market_id.in_(market_ids))
            .all()
        )
        
        # Group by market_id
        result = {mid: [] for mid in market_ids}
        for outcome in outcomes:
            if outcome.market_id in result:
                result[outcome.market_id].append(outcome)
        
        return result

    def get_or_create(self, outcome: Outcome) -> OutcomeModel:
        """Get existing outcome or create new one (idempotent on market_id, name).

        Under concurrency, another session may insert the same (market_id, name)
        before we do; we handle IntegrityError and return the existing row.
        """
        db_outcome = self.get(outcome.id)
        if db_outcome:
            return db_outcome
        db_outcome = self.get_by_market_and_name(outcome.market_id, outcome.name)
        if db_outcome:
            # Optionally refresh price
            if db_outcome.price != outcome.price:
                db_outcome.price = outcome.price
                db_outcome.updated_at = datetime.now(timezone.utc)
            return db_outcome
        try:
            return self.create(outcome)
        except IntegrityError:
            self.session.rollback()
            db_outcome = self.get_by_market_and_name(outcome.market_id, outcome.name)
            if db_outcome:
                if db_outcome.price != outcome.price:
                    db_outcome.price = outcome.price
                    db_outcome.updated_at = datetime.now(timezone.utc)
                return db_outcome
            raise

    def upsert(self, outcome: Outcome) -> OutcomeModel:
        """Insert or update outcome atomically using ON CONFLICT.

        This is the production-grade solution for high-concurrency scenarios.
        Uses PostgreSQL's ON CONFLICT to avoid race conditions entirely.

        Args:
            outcome: Outcome model.

        Returns:
            Outcome model (created or updated).
        """
        from sqlalchemy import text

        # Use raw SQL with ON CONFLICT for atomic upsert
        # NOTE: Do NOT update 'id' on conflict - this would break FK references
        # from orderbook_snapshots which reference the existing outcome id
        query = text("""
            INSERT INTO outcomes (
                id, market_id, name, clob_token_id, price, resolved_price, is_winning, created_at, updated_at
            ) VALUES (
                :id, :market_id, :name, :clob_token_id, :price, :resolved_price, :is_winning, :created_at, :updated_at
            )
            ON CONFLICT (market_id, name)
            DO UPDATE SET
                clob_token_id = EXCLUDED.clob_token_id,
                price = EXCLUDED.price,
                resolved_price = EXCLUDED.resolved_price,
                is_winning = EXCLUDED.is_winning,
                updated_at = EXCLUDED.updated_at
            RETURNING id
        """)

        now = datetime.now(timezone.utc)
        params = {
            "id": outcome.id,
            "market_id": outcome.market_id,
            "name": outcome.name,
            "clob_token_id": outcome.clob_token_id,
            "price": outcome.price,
            "resolved_price": outcome.resolved_price,
            "is_winning": outcome.is_winning,
            "created_at": now,
            "updated_at": now,
        }

        result = self.session.execute(query, params)
        outcome_id = result.scalar()

        # Fetch and return the outcome model
        return self.get(outcome_id)

    def update_price(self, outcome_id: str, price: Decimal) -> OutcomeModel:
        """Update outcome price.

        Args:
            outcome_id: Outcome ID.
            price: New price.

        Returns:
            Updated outcome model.

        Raises:
            DataNotFoundError: If outcome not found.
        """
        db_outcome = self.get(outcome_id) or self.get_by_clob_token_id(outcome_id)
        if not db_outcome:
            raise DataNotFoundError(f"Outcome not found: {outcome_id}")

        db_outcome.price = price
        db_outcome.updated_at = datetime.now(timezone.utc)
        return db_outcome

    def bulk_update_prices(self, updates: list[tuple[str, Decimal]]) -> int:
        """Bulk update outcome prices.

        Args:
            updates: List of (outcome_id, price) tuples.

        Returns:
            Number of outcomes updated.
        """
        if not updates:
            return 0

        updated_count = 0
        for outcome_id, price in updates:
            try:
                self.update_price(outcome_id, price)
                updated_count += 1
            except DataNotFoundError:
                logger.warning("outcome_not_found_for_price_update", outcome_id=outcome_id)
                continue

        return updated_count


class OrderbookSnapshotRepository:
    """Repository for orderbook snapshot operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, snapshot: OrderbookSnapshot) -> OrderbookSnapshotModel:
        """Create a new orderbook snapshot.

        Args:
            snapshot: OrderbookSnapshot model.

        Returns:
            Created snapshot model.

        Raises:
            ValueError: If snapshot.market_id looks like condition_id (0x...);
                callers must resolve via MarketRepository.get_by_condition_id first.
        """
        market_id_str = str(snapshot.market_id).strip().lower()
        if market_id_str.startswith("0x"):
            raise ValueError(
                "market_id must be DB market id, got condition_id; "
                "resolve via MarketRepository.get_by_condition_id before calling create"
            )
        db_snapshot = OrderbookSnapshotModel(
            market_id=snapshot.market_id,
            outcome_id=snapshot.outcome_id,
            timestamp=snapshot.timestamp,
            best_bid_price=snapshot.best_bid_price,
            best_bid_size=snapshot.best_bid_size,
            best_ask_price=snapshot.best_ask_price,
            best_ask_size=snapshot.best_ask_size,
            midpoint=snapshot.midpoint,
            spread=snapshot.spread,
            bids=snapshot.bids if snapshot.bids else None,
            asks=snapshot.asks if snapshot.asks else None,
        )
        self.session.add(db_snapshot)
        return db_snapshot

    @track_query_latency("orderbook_get_latest")
    def get_latest(
        self, market_id: str, outcome_id: str
    ) -> Optional[OrderbookSnapshotModel]:
        """Get latest non-corrupted orderbook snapshot for market/outcome.

        Skips snapshots where best_bid and best_ask are present but the spread
        exceeds 0.50 — a reliable fingerprint of the corrupted "complement outcome"
        snapshots (bid=0.001, ask=0.999) that the orderbook-collection service
        occasionally writes for the wrong token ID.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Latest valid snapshot or None if not found.
        """
        from sqlalchemy import and_, or_

        return (
            self.session.query(OrderbookSnapshotModel)
            .filter(
                OrderbookSnapshotModel.market_id == market_id,
                OrderbookSnapshotModel.outcome_id == outcome_id,
                # Reject corrupted snapshots: skip when both bid and ask are
                # present but their spread exceeds 0.50 (bid=0.001/ask=0.999
                # pattern from the complement outcome being mis-stored).
                or_(
                    OrderbookSnapshotModel.best_bid_price == None,
                    OrderbookSnapshotModel.best_ask_price == None,
                    (OrderbookSnapshotModel.best_ask_price - OrderbookSnapshotModel.best_bid_price) <= 0.50,
                ),
            )
            .order_by(desc(OrderbookSnapshotModel.timestamp))
            .first()
        )

    def get_recent(
        self,
        market_id: str,
        outcome_id: str,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[OrderbookSnapshotModel]:
        """Get recent orderbook snapshots.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            limit: Maximum number of results.
            since: Get snapshots since this time (optional).

        Returns:
            List of snapshot models.
        """
        query = self.session.query(OrderbookSnapshotModel).filter(
            and_(
                OrderbookSnapshotModel.market_id == market_id,
                OrderbookSnapshotModel.outcome_id == outcome_id,
            )
        )

        if since:
            query = query.filter(OrderbookSnapshotModel.timestamp >= since)

        return query.order_by(desc(OrderbookSnapshotModel.timestamp)).limit(limit).all()

    def get_recent_top_of_book(
        self,
        market_id: str,
        outcome_id: str,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[OrderbookSnapshotModel]:
        """Get recent orderbook snapshots WITHOUT full orderbook JSONB data.

        This method excludes the large 'bids' and 'asks' JSONB columns,
        fetching only scalar fields (best_bid_price, best_ask_price, spread, etc.).

        Use this when you only need top-of-book data for spread analysis,
        percentile calculations, or similar operations that don't require
        full orderbook depth.

        Performance: ~90% reduction in data transfer vs get_recent()

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            limit: Maximum number of results.
            since: Get snapshots since this time (optional).

        Returns:
            List of snapshot models with JSONB columns set to None.
        """
        # Explicit column selection (excludes bids, asks JSONB)
        query = self.session.query(
            OrderbookSnapshotModel.id,
            OrderbookSnapshotModel.market_id,
            OrderbookSnapshotModel.outcome_id,
            OrderbookSnapshotModel.timestamp,
            OrderbookSnapshotModel.best_bid_price,
            OrderbookSnapshotModel.best_bid_size,
            OrderbookSnapshotModel.best_ask_price,
            OrderbookSnapshotModel.best_ask_size,
            OrderbookSnapshotModel.midpoint,
            OrderbookSnapshotModel.spread,
            OrderbookSnapshotModel.created_at,
        ).filter(
            and_(
                OrderbookSnapshotModel.market_id == market_id,
                OrderbookSnapshotModel.outcome_id == outcome_id,
            )
        )

        if since:
            query = query.filter(OrderbookSnapshotModel.timestamp >= since)

        # This will use the covering index: idx_orderbook_snapshots_price_covering
        # which already includes (market_id, outcome_id, timestamp DESC)
        # with INCLUDE (best_bid_price, best_ask_price, midpoint, spread)
        return query.order_by(desc(OrderbookSnapshotModel.timestamp)).limit(limit).all()

    def get_latest_batch(
        self, market_ids: list[str]
    ) -> dict[str, OrderbookSnapshotModel]:
        """Get latest orderbook snapshot for multiple markets in a single query.

        Uses a subquery to find the max timestamp per market, then fetches those
        snapshots. This is O(1) queries instead of O(N) for individual lookups.

        Args:
            market_ids: List of market IDs to fetch.

        Returns:
            Dictionary mapping market_id to latest snapshot (for primary outcome).
        """
        if not market_ids:
            return {}

        # Subquery: Find max timestamp per market
        from sqlalchemy import func

        max_ts_subquery = (
            self.session.query(
                OrderbookSnapshotModel.market_id,
                func.max(OrderbookSnapshotModel.timestamp).label("max_ts"),
            )
            .filter(OrderbookSnapshotModel.market_id.in_(market_ids))
            .group_by(OrderbookSnapshotModel.market_id)
            .subquery()
        )

        # Main query: Get snapshots at max timestamp per market
        snapshots = (
            self.session.query(OrderbookSnapshotModel)
            .join(
                max_ts_subquery,
                and_(
                    OrderbookSnapshotModel.market_id == max_ts_subquery.c.market_id,
                    OrderbookSnapshotModel.timestamp == max_ts_subquery.c.max_ts,
                ),
            )
            .all()
        )

        # Build result dict (first snapshot per market if multiple outcomes)
        result: dict[str, OrderbookSnapshotModel] = {}
        for snapshot in snapshots:
            if snapshot.market_id not in result:
                result[snapshot.market_id] = snapshot

        return result

    def bulk_create(self, snapshots: list[OrderbookSnapshot]) -> list[OrderbookSnapshotModel]:
        """Bulk create orderbook snapshots (optimized for high-frequency writes).

        Skips any snapshot whose market_id looks like condition_id (0x...); callers
        must resolve to DB market_id before passing. Logs skipped items at debug.

        Args:
            snapshots: List of OrderbookSnapshot models.

        Returns:
            List of created snapshot models.
        """
        kept = []
        for snapshot in snapshots:
            market_id_str = str(snapshot.market_id).strip().lower()
            if market_id_str.startswith("0x"):
                logger.debug(
                    "orderbook_bulk_create_skip_condition_id",
                    market_id=market_id_str[:32] + "..." if len(market_id_str) > 32 else market_id_str,
                )
                continue
            kept.append(snapshot)
        db_snapshots = [
            OrderbookSnapshotModel(
                market_id=snapshot.market_id,
                outcome_id=snapshot.outcome_id,
                timestamp=snapshot.timestamp,
                best_bid_price=snapshot.best_bid_price,
                best_bid_size=snapshot.best_bid_size,
                best_ask_price=snapshot.best_ask_price,
                best_ask_size=snapshot.best_ask_size,
                midpoint=snapshot.midpoint,
                spread=snapshot.spread,
                bids=snapshot.bids if snapshot.bids else None,
                asks=snapshot.asks if snapshot.asks else None,
            )
            for snapshot in kept
        ]
        if db_snapshots:
            self.session.bulk_save_objects(db_snapshots)
        return db_snapshots
