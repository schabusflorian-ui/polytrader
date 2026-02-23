"""
Repository for market, outcome, and orderbook snapshot operations.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional, Generator

from sqlalchemy import and_, desc, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.data.storage.models import (
    MarketModel,
    OrderbookSnapshotModel,
    OutcomeModel,
)

logger = get_logger(__name__)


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
        """Get market by ID.

        Args:
            market_id: Market ID.

        Returns:
            Market model or None if not found.
        """
        return self.session.query(MarketModel).filter(MarketModel.id == market_id).first()

    def get_by_slug(self, slug: str) -> Optional[MarketModel]:
        """Get market by slug.

        Args:
            slug: Market slug.

        Returns:
            Market model or None if not found.
        """
        return self.session.query(MarketModel).filter(MarketModel.slug == slug).first()

    def get_by_condition_id(self, condition_id: str) -> Optional[MarketModel]:
        """Get market by condition_id (hex, e.g. from CLOB/WebSocket).

        Use this to resolve wire identifiers to DB market id before writing
        orderbook_snapshots or other FKs that reference markets.id.

        Args:
            condition_id: Ethereum condition ID (0x...).

        Returns:
            Market model or None if not found.
        """
        if not condition_id:
            return None
        return (
            self.session.query(MarketModel)
            .filter(MarketModel.condition_id == condition_id)
            .first()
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
                db_market.updated_at = datetime.utcnow()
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
                return self._update_market_fields(db_market, market)

        # Try to create, handle race condition
        try:
            return self.create(market)
        except IntegrityError:
            self.session.rollback()
            # Another process may have inserted - try to find and update
            if market.slug:
                db_market = self.get_by_slug(market.slug)
                if db_market:
                    logger.info(
                        "market_created_by_concurrent_process",
                        market_id=market.id,
                        slug=market.slug,
                    )
                    return self._update_market_fields(db_market, market)
            db_market = self.get(market.id)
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

        Args:
            db_market: Existing database market model.
            market: Domain market model with updated data.

        Returns:
            Updated market model.
        """
        db_market.question = market.question
        db_market.description = market.description
        db_market.category = market.category
        db_market.status = market.status.value
        db_market.volume_total = market.volume_total
        db_market.volume_24h = market.volume_24h
        db_market.liquidity = market.liquidity
        # Only update condition_id if we have a new value
        if market.condition_id:
            db_market.condition_id = market.condition_id
        db_market.updated_at = datetime.utcnow()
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
        ("kelly_bet_sizing_history", "market_id"),
        ("market_metrics", "market_id"),
        ("unified_signals", "market_id"),
        ("news_events", "market_id"),
        ("social_sentiment", "market_id"),
        ("cross_platform_prices", "polymarket_market_id"),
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
        """Change market row PK from hex (condition_id) to numeric id; update all child FKs."""
        old_id = db_market.id
        new_id = market.id
        temp_id = "_m_" + uuid.uuid4().hex

        self.session.execute(
            text("UPDATE markets SET id = :temp WHERE id = :old"),
            {"temp": temp_id, "old": old_id},
        )
        for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
            self.session.execute(
                text("UPDATE " + table_name + " SET " + column_name + " = :temp WHERE " + column_name + " = :old"),
                {"temp": temp_id, "old": old_id},
            )
        start_date = market.start_date
        end_date = market.end_date
        if start_date is not None and end_date is not None and start_date > end_date:
            start_date, end_date = end_date, start_date
        resolution_date = market.resolution_date
        if end_date is not None and resolution_date is not None and resolution_date < end_date:
            resolution_date = end_date
        self.session.execute(
            text(
                "UPDATE markets SET id = :new_id, slug = :slug, question = :question, "
                "description = :description, category = :category, status = :status, "
                "market_type = :market_type, start_date = :start_date, end_date = :end_date, "
                "resolution_date = :resolution_date, resolved_outcome_id = :resolved_outcome_id, "
                "volume_total = :volume_total, volume_24h = :volume_24h, liquidity = :liquidity, "
                "condition_id = :condition_id, updated_at = :updated_at WHERE id = :temp"
            ),
            {
                "new_id": new_id,
                "slug": market.slug or "",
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
                "updated_at": datetime.utcnow(),
                "temp": temp_id,
            },
        )
        for table_name, column_name in self._TABLES_WITH_MARKET_ID_FK:
            self.session.execute(
                text("UPDATE " + table_name + " SET " + column_name + " = :new_id WHERE " + column_name + " = :temp"),
                {"new_id": new_id, "temp": temp_id},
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


    def list_open(self, category: Optional[str] = None, limit: int = 100) -> list[MarketModel]:
        """List open markets that haven't passed their end date.

        Args:
            category: Filter by category (optional).
            limit: Maximum number of markets to return.

        Returns:
            List of open market models.
        """
        now = datetime.utcnow()
        query = self.session.query(MarketModel).filter(
            and_(
                MarketModel.status == "open",
                # Exclude markets that have passed their end_date
                # Markets with NULL end_date are included (no expiry)
                (MarketModel.end_date.is_(None)) | (MarketModel.end_date > now),
            )
        )
        if category:
            query = query.filter(MarketModel.category == category)
        return query.order_by(desc(MarketModel.volume_24h)).limit(limit).all()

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
        now = datetime.utcnow()
        query = self.session.query(MarketModel).filter(
            and_(
                MarketModel.status == "open",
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
        db_market.updated_at = datetime.utcnow()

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
                db_outcome.updated_at = datetime.utcnow()
            return db_outcome
        try:
            return self.create(outcome)
        except IntegrityError:
            self.session.rollback()
            db_outcome = self.get_by_market_and_name(outcome.market_id, outcome.name)
            if db_outcome:
                if db_outcome.price != outcome.price:
                    db_outcome.price = outcome.price
                    db_outcome.updated_at = datetime.utcnow()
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

        now = datetime.utcnow()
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
        db_outcome.updated_at = datetime.utcnow()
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

    def get_latest(
        self, market_id: str, outcome_id: str
    ) -> Optional[OrderbookSnapshotModel]:
        """Get latest orderbook snapshot for market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.

        Returns:
            Latest snapshot or None if not found.
        """
        return (
            self.session.query(OrderbookSnapshotModel)
            .filter(
                OrderbookSnapshotModel.market_id == market_id,
                OrderbookSnapshotModel.outcome_id == outcome_id,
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

        Args:
            snapshots: List of OrderbookSnapshot models.

        Returns:
            List of created snapshot models.
        """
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
            for snapshot in snapshots
        ]

        self.session.bulk_save_objects(db_snapshots)
        return db_snapshots
