"""
Repository pattern for database operations.

Provides clean interface for database queries and operations.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, desc, func
from sqlalchemy.orm import Session

from polytrader.core.exceptions import DataNotFoundError
from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar, Order, Position, RiskControl, Signal, Trade
from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome
from polytrader.data.storage.models import (
    AccountModel,
    AccountTransactionModel,
    MarketModel,
    OHLCVBarModel,
    OrderModel,
    OrderbookSnapshotModel,
    OutcomeModel,
    PositionModel,
    RiskControlModel,
    SignalModel,
    StrategyExecutionModel,
    StrategyHealthModel,
    StrategyPerformanceModel,
    StrategyResultModel,
    StrategyStateModel,
    TradeModel,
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

    def create(self, market: Market) -> MarketModel:
        """Create a new market.

        Args:
            market: Market model.

        Returns:
            Created market model.
        """
        db_market = MarketModel(
            id=market.id,
            slug=market.slug,
            question=market.question,
            description=market.description,
            category=market.category,
            status=market.status.value,
            market_type=market.market_type.value if market.market_type else None,
            start_date=market.start_date,
            end_date=market.end_date,
            resolution_date=market.resolution_date,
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

    def get_or_create(self, market: Market) -> MarketModel:
        """Get existing market or create new one.

        Args:
            market: Market model.

        Returns:
            Market model (existing or newly created).
        """
        db_market = self.get(market.id)
        if db_market:
            return db_market
        return self.create(market)

    def update(self, market: Market) -> MarketModel:
        """Update existing market.

        Args:
            market: Market model with updates.

        Returns:
            Updated market model.

        Raises:
            DataNotFoundError: If market not found.
        """
        db_market = self.get(market.id)
        if not db_market:
            raise DataNotFoundError(f"Market not found: {market.id}")

        db_market.slug = market.slug
        db_market.question = market.question
        db_market.description = market.description
        db_market.category = market.category
        db_market.status = market.status.value
        db_market.market_type = market.market_type.value if market.market_type else None
        db_market.start_date = market.start_date
        db_market.end_date = market.end_date
        db_market.resolution_date = market.resolution_date
        db_market.resolved_outcome_id = market.resolved_outcome_id
        db_market.volume_total = market.volume_total
        db_market.volume_24h = market.volume_24h
        db_market.liquidity = market.liquidity
        db_market.updated_at = datetime.utcnow()

        return db_market

    def list_open(self, category: Optional[str] = None, limit: int = 100) -> list[MarketModel]:
        """List open markets.

        Args:
            category: Filter by category (optional).
            limit: Maximum number of results.

        Returns:
            List of open market models.
        """
        query = self.session.query(MarketModel).filter(MarketModel.status == "open")
        if category:
            query = query.filter(MarketModel.category == category)
        return query.order_by(desc(MarketModel.volume_24h)).limit(limit).all()

    def list_open_paginated(
        self,
        page: int = 1,
        page_size: int = 100,
        category: Optional[str] = None
    ) -> tuple[list[MarketModel], int]:
        """List open markets with pagination.

        Args:
            page: Page number (1-indexed).
            page_size: Number of results per page.
            category: Filter by category (optional).

        Returns:
            Tuple of (markets, total_count).
        """
        query = self.session.query(MarketModel).filter(MarketModel.status == "open")
        if category:
            query = query.filter(MarketModel.category == category)
        
        # Get total count
        total_count = query.count()
        
        # Get paginated results
        offset = (page - 1) * page_size
        markets = query.order_by(desc(MarketModel.volume_24h)).limit(page_size).offset(offset).all()
        
        return markets, total_count

    def bulk_create(self, markets: list[Market]) -> list[MarketModel]:
        """Bulk insert markets in single query.

        Args:
            markets: List of Market models to create.

        Returns:
            List of created MarketModel instances.
        """
        if not markets:
            return []

        db_markets = [
            MarketModel(
                id=market.id,
                slug=market.slug,
                question=market.question,
                description=market.description,
                category=market.category,
                status=market.status.value,
                market_type=market.market_type.value if market.market_type else None,
                start_date=market.start_date,
                end_date=market.end_date,
                resolution_date=market.resolution_date,
                resolved_outcome_id=market.resolved_outcome_id,
                volume_total=market.volume_total,
                volume_24h=market.volume_24h,
                liquidity=market.liquidity,
            )
            for market in markets
        ]
        
        self.session.bulk_save_objects(db_markets, return_defaults=True)
        logger.info("bulk_create_markets", count=len(db_markets))
        return db_markets

    def bulk_update(self, markets: list[Market]) -> int:
        """Bulk update markets in efficient manner.

        Args:
            markets: List of Market models with updates.

        Returns:
            Number of markets updated.
        """
        if not markets:
            return 0

        # Build update mappings
        update_mappings = [
            {
                "id": market.id,
                "slug": market.slug,
                "question": market.question,
                "description": market.description,
                "category": market.category,
                "status": market.status.value,
                "market_type": market.market_type.value if market.market_type else None,
                "start_date": market.start_date,
                "end_date": market.end_date,
                "resolution_date": market.resolution_date,
                "resolved_outcome_id": market.resolved_outcome_id,
                "volume_total": market.volume_total,
                "volume_24h": market.volume_24h,
                "liquidity": market.liquidity,
                "updated_at": datetime.utcnow(),
            }
            for market in markets
        ]
        
        self.session.bulk_update_mappings(MarketModel, update_mappings)
        logger.info("bulk_update_markets", count=len(update_mappings))
        return len(update_mappings)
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
        """Get existing outcome or create new one.

        Args:
            outcome: Outcome model.

        Returns:
            Outcome model (existing or newly created).
        """
        db_outcome = self.get(outcome.id)
        if db_outcome:
            return db_outcome
        return self.create(outcome)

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
        db_outcome = self.get(outcome_id)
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

    def bulk_create(self, outcomes: list[Outcome]) -> list[OutcomeModel]:
        """Bulk insert outcomes in single query.

        Args:
            outcomes: List of Outcome models to create.

        Returns:
            List of created OutcomeModel instances.
        """
        if not outcomes:
            return []

        db_outcomes = [
            OutcomeModel(
                id=outcome.id,
                market_id=outcome.market_id,
                name=outcome.name,
                clob_token_id=outcome.clob_token_id,
                price=outcome.price,
                resolved_price=outcome.resolved_price,
                is_winning=outcome.is_winning,
            )
            for outcome in outcomes
        ]
        
        self.session.bulk_save_objects(db_outcomes, return_defaults=True)
        logger.info("bulk_create_outcomes", count=len(db_outcomes))
        return db_outcomes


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
        """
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
            bids=snapshot.bids if snapshot.bids else None,  # SQLAlchemy handles JSONB automatically
            asks=snapshot.asks if snapshot.asks else None,  # SQLAlchemy handles JSONB automatically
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
                bids=snapshot.bids if snapshot.bids else None,  # SQLAlchemy handles JSONB automatically
                asks=snapshot.asks if snapshot.asks else None,  # SQLAlchemy handles JSONB automatically
            )
            for snapshot in snapshots
        ]

        self.session.bulk_save_objects(db_snapshots)
        return db_snapshots


class OHLCVBarRepository:
    """Repository for OHLCV bar operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, bar: OHLCVBar) -> OHLCVBarModel:
        """Create a new OHLCV bar.

        Args:
            bar: OHLCVBar model.

        Returns:
            Created bar model.
        """
        db_bar = OHLCVBarModel(
            symbol=bar.symbol,
            market_id=bar.market_id,
            outcome_id=bar.outcome_id,
            timestamp=bar.timestamp,
            timeframe=bar.timeframe.value,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
        )
        self.session.add(db_bar)
        return db_bar

    def get_recent(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        symbol: Optional[str] = None,
        timeframe: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[OHLCVBarModel]:
        """Get recent OHLCV bars.

        Args:
            market_id: Market ID (for Polymarket).
            outcome_id: Outcome ID (for Polymarket).
            symbol: Symbol (for traditional trading).
            timeframe: Timeframe filter.
            limit: Maximum number of results.
            since: Get bars since this time (optional).

        Returns:
            List of bar models.
        """
        query = self.session.query(OHLCVBarModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    OHLCVBarModel.market_id == market_id,
                    OHLCVBarModel.outcome_id == outcome_id,
                )
            )
        elif symbol:
            query = query.filter(OHLCVBarModel.symbol == symbol)

        if timeframe:
            # Convert Timeframe enum to string value for database query
            timeframe_value = timeframe.value if hasattr(timeframe, 'value') else str(timeframe)
            query = query.filter(OHLCVBarModel.timeframe == timeframe_value)

        if since:
            query = query.filter(OHLCVBarModel.timestamp >= since)

        return query.order_by(desc(OHLCVBarModel.timestamp)).limit(limit).all()

    def bulk_create(self, bars: list[OHLCVBar]) -> list[OHLCVBarModel]:
        """Bulk create OHLCV bars.

        Args:
            bars: List of OHLCVBar models.

        Returns:
            List of created bar models.
        """
        db_bars = [
            OHLCVBarModel(
                symbol=bar.symbol,
                market_id=bar.market_id,
                outcome_id=bar.outcome_id,
                timestamp=bar.timestamp,
                timeframe=bar.timeframe.value,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
            for bar in bars
        ]

        self.session.bulk_save_objects(db_bars)
        return db_bars


class OrderRepository:
    """Repository for order operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, order: Order) -> OrderModel:
        """Create a new order.

        Args:
            order: Order model.

        Returns:
            Created order model.
        """
        db_order = OrderModel(
            id=order.id or f"order_{datetime.utcnow().timestamp()}",
            symbol=order.symbol,
            market_id=order.market_id,
            outcome_id=order.outcome_id,
            side=order.side.name,
            order_type=order.order_type.value,
            quantity=order.quantity,
            price=order.price,
            status=order.status.value,
            created_at=order.created_at,
            filled_quantity=order.filled_quantity,
            filled_price=order.filled_price,
            broker_order_id=order.broker_order_id,
            error_message=order.error_message,
        )
        self.session.add(db_order)
        return db_order

    def get(self, order_id: str) -> Optional[OrderModel]:
        """Get order by ID.

        Args:
            order_id: Order ID.

        Returns:
            Order model or None if not found.
        """
        return self.session.query(OrderModel).filter(OrderModel.id == order_id).first()

    def update_status(
        self,
        order_id: str,
        status: str,
        filled_quantity: Optional[Decimal] = None,
        filled_price: Optional[Decimal] = None,
    ) -> OrderModel:
        """Update order status.

        Args:
            order_id: Order ID.
            status: New status.
            filled_quantity: Filled quantity (optional).
            filled_price: Fill price (optional).

        Returns:
            Updated order model.

        Raises:
            DataNotFoundError: If order not found.
        """
        db_order = self.get(order_id)
        if not db_order:
            raise DataNotFoundError(f"Order not found: {order_id}")

        db_order.status = status
        if filled_quantity is not None:
            db_order.filled_quantity = filled_quantity
        if filled_price is not None:
            db_order.filled_price = filled_price

        return db_order


class PositionRepository:
    """Repository for position operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        symbol: Optional[str] = None,
    ) -> Optional[PositionModel]:
        """Get position.

        Args:
            market_id: Market ID (for Polymarket).
            outcome_id: Outcome ID (for Polymarket).
            symbol: Symbol (for traditional trading).

        Returns:
            Position model or None if not found.
        """
        query = self.session.query(PositionModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    PositionModel.market_id == market_id,
                    PositionModel.outcome_id == outcome_id,
                )
            )
        elif symbol:
            query = query.filter(PositionModel.symbol == symbol)
        else:
            return None

        return query.first()

    def get_by_market(self, market_id: str) -> list[PositionModel]:
        """Get all positions for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of position models for the market.
        """
        return (
            self.session.query(PositionModel)
            .filter(PositionModel.market_id == market_id)
            .all()
        )

    def get_all_active_positions(self) -> list[PositionModel]:
        """Get all active positions (non-zero quantity).

        Returns:
            List of active position models.
        """
        return (
            self.session.query(PositionModel)
            .filter(PositionModel.quantity != 0)
            .all()
        )

    def list_paginated(
        self,
        page: int = 1,
        page_size: int = 100,
        active_only: bool = False
    ) -> tuple[list[PositionModel], int]:
        """List positions with pagination.

        Args:
            page: Page number (1-indexed).
            page_size: Number of results per page.
            active_only: If True, only return non-zero positions.

        Returns:
            Tuple of (positions, total_count).
        """
        query = self.session.query(PositionModel)
        if active_only:
            query = query.filter(PositionModel.quantity != 0)
        
        total_count = query.count()
        offset = (page - 1) * page_size
        positions = query.limit(page_size).offset(offset).all()
        
        return positions, total_count

    def create_or_update(self, position: Position) -> PositionModel:
        """Create or update position.

        Args:
            position: Position model.

        Returns:
            Position model (created or updated).
        """
        db_position = self.get(
            market_id=position.market_id,
            outcome_id=position.outcome_id,
            symbol=position.symbol,
        )

        if db_position:
            db_position.quantity = position.quantity
            db_position.outcome_token_quantity = position.outcome_token_quantity
            db_position.entry_price = position.entry_price
            db_position.current_price = position.current_price
            db_position.updated_at = datetime.utcnow()
            return db_position
        else:
            db_position = PositionModel(
                symbol=position.symbol,
                market_id=position.market_id,
                outcome_id=position.outcome_id,
                quantity=position.quantity,
                outcome_token_quantity=position.outcome_token_quantity,
                entry_price=position.entry_price,
                current_price=position.current_price,
            )
            self.session.add(db_position)
            return db_position


class TradeRepository:
    """Repository for trade operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, trade: Trade) -> TradeModel:
        """Create a new trade.

        Args:
            trade: Trade model.

        Returns:
            Created trade model.
        """
        db_trade = TradeModel(
            id=trade.id or f"trade_{datetime.utcnow().timestamp()}",
            order_id=trade.order_id,
            symbol=trade.symbol,
            market_id=trade.market_id,
            outcome_id=trade.outcome_id,
            side=trade.side.name,
            quantity=trade.quantity,
            price=trade.price,
            fee=trade.fee,
            timestamp=trade.timestamp,
            broker_trade_id=trade.broker_trade_id,
        )
        self.session.add(db_trade)
        return db_trade

    def get_by_order(self, order_id: str) -> list[TradeModel]:
        """Get all trades for an order.

        Args:
            order_id: Order ID.

        Returns:
            List of trade models.
        """
        return self.session.query(TradeModel).filter(TradeModel.order_id == order_id).all()

    def get_all(self) -> list[TradeModel]:
        """Get all trades.

        Returns:
            List of trade models.
        """
        return self.session.query(TradeModel).all()

    def get_all_trades(self) -> list[TradeModel]:
        """Get all trades (alias for compatibility).

        Returns:
            List of trade models.
        """
        return self.get_all()


class SignalRepository:
    """Repository for signal operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, signal: Signal) -> SignalModel:
        """Create a new signal.

        Args:
            signal: Signal model.

        Returns:
            Created signal model.
        """
        import json

        db_signal = SignalModel(
            symbol=signal.symbol,
            market_id=signal.market_id,
            outcome_id=signal.outcome_id,
            outcome_direction=signal.outcome_direction,
            direction=signal.direction.value,
            strength=signal.strength,
            timestamp=signal.timestamp,
            source=signal.source,
            signal_metadata=json.dumps(signal.metadata) if signal.metadata else None,
        )
        self.session.add(db_signal)
        return db_signal

    def get_recent(
        self,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[SignalModel]:
        """Get recent signals.

        Args:
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            limit: Maximum number of results.
            since: Get signals since this time (optional).

        Returns:
            List of signal models.
        """
        query = self.session.query(SignalModel)

        if market_id and outcome_id:
            query = query.filter(
                and_(
                    SignalModel.market_id == market_id,
                    SignalModel.outcome_id == outcome_id,
                )
            )

        if since:
            query = query.filter(SignalModel.timestamp >= since)

        return query.order_by(desc(SignalModel.timestamp)).limit(limit).all()


class StrategyPerformanceRepository:
    """Repository for strategy performance operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, strategy_name: str) -> Optional[StrategyPerformanceModel]:
        """Get performance metrics for strategy.

        Args:
            strategy_name: Strategy name.

        Returns:
            Performance model or None if not found.
        """
        return self.session.query(StrategyPerformanceModel).filter(
            StrategyPerformanceModel.strategy_name == strategy_name
        ).first()

    def get_or_create(self, strategy_name: str) -> StrategyPerformanceModel:
        """Get or create performance metrics.

        Args:
            strategy_name: Strategy name.

        Returns:
            Performance model.
        """
        perf = self.get(strategy_name)
        if not perf:
            perf = StrategyPerformanceModel(strategy_name=strategy_name)
            self.session.add(perf)
        return perf

    def update(
        self,
        strategy_name: str,
        total_signals: Optional[int] = None,
        total_trades: Optional[int] = None,
        profitable_trades: Optional[int] = None,
        total_pnl: Optional[Decimal] = None,
        win_rate: Optional[float] = None,
        average_pnl: Optional[Decimal] = None,
        last_signal_time: Optional[datetime] = None,
        last_trade_time: Optional[datetime] = None,
        performance_by_condition: Optional[dict] = None,
    ) -> StrategyPerformanceModel:
        """Update performance metrics.

        Args:
            strategy_name: Strategy name.
            total_signals: Total signals (optional).
            total_trades: Total trades (optional).
            profitable_trades: Profitable trades (optional).
            total_pnl: Total P&L (optional).
            win_rate: Win rate (optional).
            average_pnl: Average P&L (optional).
            last_signal_time: Last signal time (optional).
            last_trade_time: Last trade time (optional).
            performance_by_condition: Performance by condition (optional).

        Returns:
            Updated performance model.
        """
        perf = self.get_or_create(strategy_name)
        
        if total_signals is not None:
            perf.total_signals = total_signals
        if total_trades is not None:
            perf.total_trades = total_trades
        if profitable_trades is not None:
            perf.profitable_trades = profitable_trades
        if total_pnl is not None:
            perf.total_pnl = total_pnl
        if win_rate is not None:
            perf.win_rate = Decimal(str(win_rate))
        if average_pnl is not None:
            perf.average_pnl = average_pnl
        if last_signal_time is not None:
            perf.last_signal_time = last_signal_time
        if last_trade_time is not None:
            perf.last_trade_time = last_trade_time
        if performance_by_condition is not None:
            perf.performance_by_condition = performance_by_condition
        
        perf.updated_at = datetime.utcnow()
        return perf

    def get_all(self) -> list[StrategyPerformanceModel]:
        """Get all performance metrics.

        Returns:
            List of performance models.
        """
        return self.session.query(StrategyPerformanceModel).all()

    def get_top_by_win_rate(self, limit: int = 10) -> list[StrategyPerformanceModel]:
        """Get top strategies by win rate.

        Args:
            limit: Maximum number of results.

        Returns:
            List of performance models.
        """
        return (
            self.session.query(StrategyPerformanceModel)
            .filter(StrategyPerformanceModel.total_trades > 0)
            .order_by(desc(StrategyPerformanceModel.win_rate))
            .limit(limit)
            .all()
        )


class StrategyHealthRepository:
    """Repository for strategy health operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, strategy_name: str) -> Optional[StrategyHealthModel]:
        """Get health metrics for strategy.

        Args:
            strategy_name: Strategy name.

        Returns:
            Health model or None if not found.
        """
        return self.session.query(StrategyHealthModel).filter(
            StrategyHealthModel.strategy_name == strategy_name
        ).first()

    def get_or_create(self, strategy_name: str) -> StrategyHealthModel:
        """Get or create health metrics.

        Args:
            strategy_name: Strategy name.

        Returns:
            Health model.
        """
        health = self.get(strategy_name)
        if not health:
            health = StrategyHealthModel(strategy_name=strategy_name)
            self.session.add(health)
        return health

    def update(
        self,
        strategy_name: str,
        status: Optional[str] = None,
        total_executions: Optional[int] = None,
        error_count: Optional[int] = None,
        success_count: Optional[int] = None,
        average_latency_ms: Optional[float] = None,
        last_error_time: Optional[datetime] = None,
        last_success_time: Optional[datetime] = None,
        circuit_breaker_opened_at: Optional[datetime] = None,
    ) -> StrategyHealthModel:
        """Update health metrics.

        Args:
            strategy_name: Strategy name.
            status: Health status (optional).
            total_executions: Total executions (optional).
            error_count: Error count (optional).
            success_count: Success count (optional).
            average_latency_ms: Average latency (optional).
            last_error_time: Last error time (optional).
            last_success_time: Last success time (optional).
            circuit_breaker_opened_at: Circuit breaker opened time (optional).

        Returns:
            Updated health model.
        """
        health = self.get_or_create(strategy_name)
        
        if status is not None:
            health.status = status
        if total_executions is not None:
            health.total_executions = total_executions
        if error_count is not None:
            health.error_count = error_count
        if success_count is not None:
            health.success_count = success_count
        if average_latency_ms is not None:
            health.average_latency_ms = Decimal(str(average_latency_ms))
        if last_error_time is not None:
            health.last_error_time = last_error_time
        if last_success_time is not None:
            health.last_success_time = last_success_time
        if circuit_breaker_opened_at is not None:
            health.circuit_breaker_opened_at = circuit_breaker_opened_at
        
        health.updated_at = datetime.utcnow()
        return health

    def get_all(self) -> list[StrategyHealthModel]:
        """Get all health metrics.

        Returns:
            List of health models.
        """
        return self.session.query(StrategyHealthModel).all()

    def get_unhealthy(self) -> list[StrategyHealthModel]:
        """Get unhealthy strategies.

        Returns:
            List of unhealthy health models.
        """
        return (
            self.session.query(StrategyHealthModel)
            .filter(StrategyHealthModel.status.in_(["degraded", "unhealthy", "circuit_open"]))
            .all()
        )


class StrategyResultRepository:
    """Repository for strategy result operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, result) -> StrategyResultModel:
        """Create strategy result.

        Args:
            result: StrategyResult object.

        Returns:
            Created result model.
        """
        import json

        db_result = StrategyResultModel(
            strategy_name=result.strategy_name,
            market_id=result.signals[0].market_id if result.signals else None,
            outcome_id=result.signals[0].outcome_id if result.signals else None,
            signals_generated=len(result.signals),
            confidence=Decimal(str(result.confidence)),
            market_conditions=result.market_conditions if result.market_conditions else None,
            metadata=result.metadata if result.metadata else None,
            execution_latency_ms=Decimal(str(result.execution_latency_ms)),
            timestamp=result.timestamp,
        )
        self.session.add(db_result)
        return db_result

    def bulk_create(self, results: list) -> list[StrategyResultModel]:
        """Bulk create strategy results (optimized for high-frequency writes).

        Args:
            results: List of StrategyResult objects.

        Returns:
            List of created result models.
        """
        import json

        db_results = []
        for result in results:
            db_result = StrategyResultModel(
                strategy_name=result.strategy_name,
                market_id=result.signals[0].market_id if result.signals else None,
                outcome_id=result.signals[0].outcome_id if result.signals else None,
                signals_generated=len(result.signals),
                confidence=Decimal(str(result.confidence)),
                market_conditions=result.market_conditions if result.market_conditions else None,
                metadata=result.metadata if result.metadata else None,
                execution_latency_ms=Decimal(str(result.execution_latency_ms)),
                timestamp=result.timestamp,
            )
            db_results.append(db_result)

        self.session.bulk_save_objects(db_results)
        return db_results

    def get_recent(
        self,
        strategy_name: Optional[str] = None,
        market_id: Optional[str] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[StrategyResultModel]:
        """Get recent strategy results.

        Args:
            strategy_name: Strategy name (optional).
            market_id: Market ID (optional).
            limit: Maximum number of results.
            since: Get results since this time (optional).

        Returns:
            List of result models.
        """
        query = self.session.query(StrategyResultModel)

        if strategy_name:
            query = query.filter(StrategyResultModel.strategy_name == strategy_name)
        if market_id:
            query = query.filter(StrategyResultModel.market_id == market_id)
        if since:
            query = query.filter(StrategyResultModel.timestamp >= since)

        return query.order_by(desc(StrategyResultModel.timestamp)).limit(limit).all()


class StrategyExecutionRepository:
    """Repository for strategy execution history operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(
        self,
        strategy_name: str,
        execution_time_ms: float,
        success: bool,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        error_message: Optional[str] = None,
        error_type: Optional[str] = None,
        signals_generated: int = 0,
    ) -> StrategyExecutionModel:
        """Create execution record.

        Args:
            strategy_name: Strategy name.
            execution_time_ms: Execution time in milliseconds.
            success: Whether execution succeeded.
            market_id: Market ID (optional).
            outcome_id: Outcome ID (optional).
            error_message: Error message (optional).
            error_type: Error type (optional).
            signals_generated: Number of signals generated.

        Returns:
            Created execution model.
        """
        db_execution = StrategyExecutionModel(
            strategy_name=strategy_name,
            market_id=market_id,
            outcome_id=outcome_id,
            execution_time_ms=Decimal(str(execution_time_ms)),
            success=success,
            error_message=error_message,
            error_type=error_type,
            signals_generated=signals_generated,
            timestamp=datetime.utcnow(),
        )
        self.session.add(db_execution)
        return db_execution

    def bulk_create(self, executions: list[dict]) -> list[StrategyExecutionModel]:
        """Bulk create execution records (optimized for high-frequency writes).

        Args:
            executions: List of execution dictionaries.

        Returns:
            List of created execution models.
        """
        db_executions = []
        for exec_data in executions:
            db_execution = StrategyExecutionModel(
                strategy_name=exec_data["strategy_name"],
                market_id=exec_data.get("market_id"),
                outcome_id=exec_data.get("outcome_id"),
                execution_time_ms=Decimal(str(exec_data["execution_time_ms"])),
                success=exec_data["success"],
                error_message=exec_data.get("error_message"),
                error_type=exec_data.get("error_type"),
                signals_generated=exec_data.get("signals_generated", 0),
                timestamp=exec_data.get("timestamp", datetime.utcnow()),
            )
            db_executions.append(db_execution)

        self.session.bulk_save_objects(db_executions)
        return db_executions

    def get_recent(
        self,
        strategy_name: Optional[str] = None,
        market_id: Optional[str] = None,
        success: Optional[bool] = None,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> list[StrategyExecutionModel]:
        """Get recent execution records.

        Args:
            strategy_name: Strategy name (optional).
            market_id: Market ID (optional).
            success: Success filter (optional).
            limit: Maximum number of results.
            since: Get executions since this time (optional).

        Returns:
            List of execution models.
        """
        query = self.session.query(StrategyExecutionModel)

        if strategy_name:
            query = query.filter(StrategyExecutionModel.strategy_name == strategy_name)
        if market_id:
            query = query.filter(StrategyExecutionModel.market_id == market_id)
        if success is not None:
            query = query.filter(StrategyExecutionModel.success == success)
        if since:
            query = query.filter(StrategyExecutionModel.timestamp >= since)

        return query.order_by(desc(StrategyExecutionModel.timestamp)).limit(limit).all()

    def get_error_rate(
        self,
        strategy_name: str,
        since: Optional[datetime] = None,
    ) -> float:
        """Get error rate for strategy.

        Args:
            strategy_name: Strategy name.
            since: Calculate since this time (optional).

        Returns:
            Error rate (0.0 to 1.0).
        """
        query = self.session.query(StrategyExecutionModel).filter(
            StrategyExecutionModel.strategy_name == strategy_name
        )

        if since:
            query = query.filter(StrategyExecutionModel.timestamp >= since)

        total = query.count()
        if total == 0:
            return 0.0

        errors = query.filter(StrategyExecutionModel.success == False).count()
        return errors / total


class StrategyStateRepository:
    """Repository for strategy state persistence."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def save_state(
        self,
        strategy_name: str,
        strategy_version: str,
        state_data: dict,
        state_version: str = "1.0.0",
    ) -> StrategyStateModel:
        """Save or update strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.
            state_data: Strategy-specific state data (must be JSON-serializable).
            state_version: State schema version for migration support.

        Returns:
            Saved strategy state model.
        """
        existing = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if existing:
            existing.state_data = state_data
            existing.state_version = state_version
            existing.updated_at = datetime.utcnow()
            return existing
        else:
            new_state = StrategyStateModel(
                strategy_name=strategy_name,
                strategy_version=strategy_version,
                state_data=state_data,
                state_version=state_version,
            )
            self.session.add(new_state)
            return new_state

    def load_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> Optional[dict]:
        """Load strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.

        Returns:
            State data dictionary or None if not found.
        """
        state = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if state:
            return state.state_data
        return None

    def delete_state(
        self,
        strategy_name: str,
        strategy_version: str,
    ) -> bool:
        """Delete strategy state.

        Args:
            strategy_name: Strategy name.
            strategy_version: Strategy version.

        Returns:
            True if deleted, False if not found.
        """
        state = (
            self.session.query(StrategyStateModel)
            .filter(
                StrategyStateModel.strategy_name == strategy_name,
                StrategyStateModel.strategy_version == strategy_version,
            )
            .first()
        )

        if state:
            self.session.delete(state)
            return True
        return False

    def list_states(self, strategy_name: Optional[str] = None) -> list[StrategyStateModel]:
        """List all strategy states.

        Args:
            strategy_name: Filter by strategy name (optional).

        Returns:
            List of strategy state models.
        """
        query = self.session.query(StrategyStateModel)
        if strategy_name:
            query = query.filter(StrategyStateModel.strategy_name == strategy_name)
        return query.order_by(desc(StrategyStateModel.updated_at)).all()


class AccountRepository:
    """Repository for account operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def get(self, account_id: str) -> Optional[AccountModel]:
        """Get account by ID.

        Args:
            account_id: Account identifier.

        Returns:
            Account model or None if not found.
        """
        return self.session.query(AccountModel).filter(AccountModel.account_id == account_id).first()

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
        db_account.updated_at = datetime.utcnow()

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
        db_account.updated_at = datetime.utcnow()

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
        db_account.updated_at = datetime.utcnow()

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


class RiskControlRepository:
    """Repository for risk control operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, risk_control: RiskControl) -> RiskControlModel:
        """Create a new risk control.

        Args:
            risk_control: RiskControl domain model.

        Returns:
            Created risk control model.
        """
        db_control = RiskControlModel(
            control_id=risk_control.control_id,
            position_id=risk_control.position_id,
            market_id=risk_control.market_id,
            outcome_id=risk_control.outcome_id,
            control_type=risk_control.control_type.value,
            trigger_price=risk_control.trigger_price,
            trigger_pnl_pct=Decimal(str(risk_control.trigger_pnl_pct)) if risk_control.trigger_pnl_pct else None,
            trailing_distance=risk_control.trailing_distance,
            trailing_high_water_mark=risk_control.trailing_high_water_mark,
            time_based_exit_at=risk_control.time_based_exit_at,
            status=risk_control.status.value,
            created_at=risk_control.created_at,
            triggered_at=risk_control.triggered_at,
            trigger_reason=risk_control.trigger_reason,
            exit_order_id=risk_control.exit_order_id,
            metadata=risk_control.metadata,
        )

        self.session.add(db_control)
        self.session.flush()

        logger.info("risk_control_created", control_id=risk_control.control_id, type=risk_control.control_type)
        return db_control

    def get(self, control_id: str) -> Optional[RiskControlModel]:
        """Get risk control by ID.

        Args:
            control_id: Control identifier.

        Returns:
            Risk control model or None.
        """
        return self.session.query(RiskControlModel).filter(
            RiskControlModel.control_id == control_id
        ).first()

    def get_by_position(self, position_id: str, active_only: bool = False) -> list[RiskControlModel]:
        """Get all risk controls for a position.

        Args:
            position_id: Position identifier.
            active_only: If True, only return active controls.

        Returns:
            List of risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.position_id == position_id
        )

        if active_only:
            query = query.filter(RiskControlModel.status == "active")

        return query.order_by(RiskControlModel.created_at).all()

    def get_active_controls(self, limit: Optional[int] = None) -> list[RiskControlModel]:
        """Get all active risk controls across all positions.

        Args:
            limit: Maximum number of results (optional).

        Returns:
            List of active risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.status == "active"
        ).order_by(RiskControlModel.created_at)

        if limit:
            query = query.limit(limit)

        return query.all()

    def update(self, risk_control: RiskControl) -> RiskControlModel:
        """Update an existing risk control.

        Args:
            risk_control: RiskControl domain model.

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(risk_control.control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {risk_control.control_id}",
                context={"control_id": risk_control.control_id},
            )

        # Update fields
        db_control.status = risk_control.status.value
        db_control.trigger_price = risk_control.trigger_price
        db_control.trailing_high_water_mark = risk_control.trailing_high_water_mark
        db_control.triggered_at = risk_control.triggered_at
        db_control.trigger_reason = risk_control.trigger_reason
        db_control.exit_order_id = risk_control.exit_order_id
        db_control.metadata = risk_control.metadata

        self.session.flush()

        logger.info("risk_control_updated", control_id=risk_control.control_id, status=risk_control.status)
        return db_control

    def cancel(self, control_id: str) -> RiskControlModel:
        """Cancel a risk control.

        Args:
            control_id: Control identifier.

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {control_id}",
                context={"control_id": control_id},
            )

        db_control.status = "cancelled"
        self.session.flush()

        logger.info("risk_control_cancelled", control_id=control_id)
        return db_control

    def trigger(
        self,
        control_id: str,
        trigger_reason: str,
        exit_order_id: Optional[str] = None,
    ) -> RiskControlModel:
        """Mark a risk control as triggered.

        Args:
            control_id: Control identifier.
            trigger_reason: Reason for trigger.
            exit_order_id: Exit order ID (if applicable).

        Returns:
            Updated risk control model.

        Raises:
            DataNotFoundError: If control not found.
        """
        db_control = self.get(control_id)
        if not db_control:
            raise DataNotFoundError(
                f"Risk control not found: {control_id}",
                context={"control_id": control_id},
            )

        db_control.status = "triggered"
        db_control.triggered_at = datetime.utcnow()
        db_control.trigger_reason = trigger_reason
        db_control.exit_order_id = exit_order_id
        self.session.flush()

        logger.info("risk_control_triggered", control_id=control_id, reason=trigger_reason)
        return db_control

    def get_by_market(self, market_id: str, outcome_id: str, active_only: bool = False) -> list[RiskControlModel]:
        """Get risk controls for a specific market/outcome.

        Args:
            market_id: Market identifier.
            outcome_id: Outcome identifier.
            active_only: If True, only return active controls.

        Returns:
            List of risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.market_id == market_id,
            RiskControlModel.outcome_id == outcome_id,
        )

        if active_only:
            query = query.filter(RiskControlModel.status == "active")

        return query.order_by(RiskControlModel.created_at).all()

    def get_triggered_controls(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 1000,
    ) -> list[RiskControlModel]:
        """Get triggered risk controls within date range.

        Args:
            start_date: Start date (optional).
            end_date: End date (optional).
            limit: Maximum number of results.

        Returns:
            List of triggered risk control models.
        """
        query = self.session.query(RiskControlModel).filter(
            RiskControlModel.status == "triggered"
        )

        if start_date:
            query = query.filter(RiskControlModel.triggered_at >= start_date)

        if end_date:
            query = query.filter(RiskControlModel.triggered_at <= end_date)

        return query.order_by(desc(RiskControlModel.triggered_at)).limit(limit).all()

    def count_active(self) -> int:
        """Count active risk controls.

        Returns:
            Number of active controls.
        """
        return self.session.query(func.count(RiskControlModel.control_id)).filter(
            RiskControlModel.status == "active"
        ).scalar() or 0


# ============================================================================
# UMA Resolution Intelligence Repositories
# ============================================================================


class UMADisputeRepository:
    """Repository for UMA dispute operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, dispute: "UMADispute") -> "UMADisputeModel":
        """Create a new dispute.

        Args:
            dispute: UMADispute domain model.

        Returns:
            Created dispute model.
        """
        from polytrader.data.storage.models import UMADisputeModel

        db_dispute = UMADisputeModel(
            dispute_id=dispute.dispute_id,
            market_id=dispute.market_id,
            disputed_at=dispute.disputed_at,
            resolved_at=dispute.resolved_at,
            disputer_address=dispute.disputer_address,
            original_outcome=dispute.original_outcome,
            disputed_outcome=dispute.disputed_outcome,
            final_outcome=dispute.final_outcome,
            bond_amount=dispute.bond_amount,
            status=dispute.status,
            voting_ends_at=dispute.voting_ends_at,
            total_votes_for=dispute.total_votes_for,
            total_votes_against=dispute.total_votes_against,
            votes_revealed=dispute.votes_revealed,
            votes_unrevealed=dispute.votes_unrevealed,
            evidence_for=dispute.evidence_for,
            evidence_against=dispute.evidence_against,
            metadata=dispute.metadata,
        )
        self.session.add(db_dispute)
        self.session.flush()
        return db_dispute

    def get(self, dispute_id: str) -> Optional["UMADisputeModel"]:
        """Get a dispute by ID.

        Args:
            dispute_id: Dispute ID.

        Returns:
            Dispute model or None.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.dispute_id == dispute_id
        ).first()

    def get_active_disputes(self) -> list["UMADisputeModel"]:
        """Get all active disputes.

        Returns:
            List of active disputes.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.status.in_(["active", "voting"])
        ).order_by(desc(UMADisputeModel.disputed_at)).all()

    def get_by_market(self, market_id: str) -> list["UMADisputeModel"]:
        """Get all disputes for a market.

        Args:
            market_id: Market ID.

        Returns:
            List of disputes.
        """
        from polytrader.data.storage.models import UMADisputeModel

        return self.session.query(UMADisputeModel).filter(
            UMADisputeModel.market_id == market_id
        ).order_by(desc(UMADisputeModel.disputed_at)).all()

    def update(self, dispute: "UMADispute") -> Optional["UMADisputeModel"]:
        """Update an existing dispute.

        Args:
            dispute: Updated UMADispute.

        Returns:
            Updated model or None if not found.
        """
        db_dispute = self.get(dispute.dispute_id)
        if not db_dispute:
            return None

        db_dispute.total_votes_for = dispute.total_votes_for
        db_dispute.total_votes_against = dispute.total_votes_against
        db_dispute.votes_revealed = dispute.votes_revealed
        db_dispute.votes_unrevealed = dispute.votes_unrevealed
        db_dispute.status = dispute.status
        db_dispute.final_outcome = dispute.final_outcome
        db_dispute.resolved_at = dispute.resolved_at
        db_dispute.evidence_for = dispute.evidence_for
        db_dispute.evidence_against = dispute.evidence_against
        db_dispute.metadata = dispute.metadata
        db_dispute.updated_at = datetime.utcnow()

        self.session.flush()
        return db_dispute


class UMAVoterRepository:
    """Repository for UMA voter operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create_or_update(self, voter: "UMAVoter") -> "UMAVoterModel":
        """Create or update a voter.

        Args:
            voter: UMAVoter domain model.

        Returns:
            Voter model.
        """
        from polytrader.data.storage.models import UMAVoterModel

        db_voter = self.get(voter.voter_address)

        if db_voter:
            # Update existing
            db_voter.uma_token_balance = voter.uma_token_balance
            db_voter.voting_power = voter.voting_power
            db_voter.total_votes_cast = voter.total_votes_cast
            db_voter.total_votes_revealed = voter.total_votes_revealed
            db_voter.total_votes_won = voter.total_votes_won
            db_voter.reveal_rate = voter.reveal_rate
            db_voter.alignment_with_majority = voter.alignment_with_majority
            db_voter.is_whale = voter.is_whale
            db_voter.is_delegate = voter.is_delegate
            db_voter.likely_polymarket_affiliated = voter.likely_polymarket_affiliated
            db_voter.avg_time_to_vote_seconds = (
                int(voter.avg_time_to_vote.total_seconds()) if voter.avg_time_to_vote else None
            )
            db_voter.last_updated = datetime.utcnow()
        else:
            # Create new
            db_voter = UMAVoterModel(
                voter_address=voter.voter_address,
                uma_token_balance=voter.uma_token_balance,
                voting_power=voter.voting_power,
                total_votes_cast=voter.total_votes_cast,
                total_votes_revealed=voter.total_votes_revealed,
                total_votes_won=voter.total_votes_won,
                reveal_rate=voter.reveal_rate,
                alignment_with_majority=voter.alignment_with_majority,
                is_whale=voter.is_whale,
                is_delegate=voter.is_delegate,
                likely_polymarket_affiliated=voter.likely_polymarket_affiliated,
                avg_time_to_vote_seconds=(
                    int(voter.avg_time_to_vote.total_seconds()) if voter.avg_time_to_vote else None
                ),
            )
            self.session.add(db_voter)

        self.session.flush()
        return db_voter

    def get(self, voter_address: str) -> Optional["UMAVoterModel"]:
        """Get a voter by address.

        Args:
            voter_address: Voter address.

        Returns:
            Voter model or None.
        """
        from polytrader.data.storage.models import UMAVoterModel

        return self.session.query(UMAVoterModel).filter(
            UMAVoterModel.voter_address == voter_address
        ).first()

    def get_whale_voters(self, min_voting_power: float = 0.05) -> list["UMAVoterModel"]:
        """Get whale voters.

        Args:
            min_voting_power: Minimum voting power threshold.

        Returns:
            List of whale voters.
        """
        from polytrader.data.storage.models import UMAVoterModel

        return self.session.query(UMAVoterModel).filter(
            UMAVoterModel.voting_power >= min_voting_power
        ).order_by(desc(UMAVoterModel.voting_power)).all()


class ResolutionRiskRepository:
    """Repository for resolution risk assessment operations."""

    def __init__(self, session: Session) -> None:
        """Initialize repository with session.

        Args:
            session: Database session.
        """
        self.session = session

    def create(self, assessment: "ResolutionRiskAssessment") -> "ResolutionRiskAssessmentModel":
        """Create a new risk assessment.

        Args:
            assessment: ResolutionRiskAssessment domain model.

        Returns:
            Created assessment model.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel
        import uuid

        db_assessment = ResolutionRiskAssessmentModel(
            id=str(uuid.uuid4()),
            market_id=assessment.market_id,
            assessed_at=assessment.assessed_at,
            dispute_probability=assessment.dispute_probability,
            ambiguity_score=assessment.ambiguity_score,
            controversy_level=assessment.controversy_level,
            predicted_outcome=assessment.predicted_outcome,
            outcome_confidence=assessment.outcome_confidence,
            risk_factors=assessment.risk_factors,
            protective_actions=assessment.protective_actions,
            objectivity_score=assessment.objectivity_score,
            measurability_score=assessment.measurability_score,
            data_availability_score=assessment.data_availability_score,
            precedent_score=assessment.precedent_score,
            metadata=assessment.metadata,
        )
        self.session.add(db_assessment)
        self.session.flush()
        return db_assessment

    def get_latest_for_market(self, market_id: str) -> Optional["ResolutionRiskAssessmentModel"]:
        """Get latest risk assessment for a market.

        Args:
            market_id: Market ID.

        Returns:
            Latest assessment or None.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel

        return self.session.query(ResolutionRiskAssessmentModel).filter(
            ResolutionRiskAssessmentModel.market_id == market_id
        ).order_by(desc(ResolutionRiskAssessmentModel.assessed_at)).first()

    def get_high_risk_markets(
        self,
        min_dispute_prob: float = 0.7,
        min_ambiguity: float = 0.7,
    ) -> list["ResolutionRiskAssessmentModel"]:
        """Get high-risk markets.

        Args:
            min_dispute_prob: Minimum dispute probability.
            min_ambiguity: Minimum ambiguity score.

        Returns:
            List of high-risk assessments.
        """
        from polytrader.data.storage.models import ResolutionRiskAssessmentModel
        from sqlalchemy import or_

        return self.session.query(ResolutionRiskAssessmentModel).filter(
            or_(
                ResolutionRiskAssessmentModel.dispute_probability >= min_dispute_prob,
                ResolutionRiskAssessmentModel.ambiguity_score >= min_ambiguity,
            )
        ).order_by(desc(ResolutionRiskAssessmentModel.assessed_at)).all()
