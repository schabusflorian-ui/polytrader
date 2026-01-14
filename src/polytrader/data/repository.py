"""Data repository interfaces and implementations."""

from abc import ABC, abstractmethod
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import aiosqlite
import structlog

from polytrader.core import (
    Market,
    MarketStatus,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    Quote,
    Trade,
)


log = structlog.get_logger()


class Repository(ABC):
    """Abstract base class for data repositories."""

    @abstractmethod
    async def connect(self) -> None:
        """Connect to the database."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the database."""
        ...

    @abstractmethod
    async def initialize(self) -> None:
        """Initialize database schema."""
        ...


class MarketRepository(Repository):
    """Repository for market data."""

    @abstractmethod
    async def save_market(self, market: Market) -> None:
        """Save a market."""
        ...

    @abstractmethod
    async def get_market(self, market_id: str) -> Market | None:
        """Get a market by ID."""
        ...

    @abstractmethod
    async def get_markets(
        self, exchange: str | None = None, status: MarketStatus | None = None
    ) -> list[Market]:
        """Get markets with optional filters."""
        ...


class QuoteRepository(Repository):
    """Repository for quote/price data."""

    @abstractmethod
    async def save_quote(self, quote: Quote) -> None:
        """Save a quote."""
        ...

    @abstractmethod
    async def get_quotes(
        self,
        market_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 1000,
    ) -> list[Quote]:
        """Get historical quotes for a market."""
        ...

    @abstractmethod
    async def get_latest_quote(self, market_id: str) -> Quote | None:
        """Get the most recent quote for a market."""
        ...


class TradeRepository(Repository):
    """Repository for trade data."""

    @abstractmethod
    async def save_trade(self, trade: Trade) -> None:
        """Save a trade."""
        ...

    @abstractmethod
    async def get_trades(
        self,
        market_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
    ) -> list[Trade]:
        """Get trades with optional filters."""
        ...


class OrderRepository(Repository):
    """Repository for order data."""

    @abstractmethod
    async def save_order(self, order: Order) -> None:
        """Save an order."""
        ...

    @abstractmethod
    async def get_order(self, order_id: UUID) -> Order | None:
        """Get an order by ID."""
        ...

    @abstractmethod
    async def get_orders(
        self,
        market_id: str | None = None,
        status: OrderStatus | None = None,
        limit: int = 100,
    ) -> list[Order]:
        """Get orders with optional filters."""
        ...


class PositionRepository(Repository):
    """Repository for position data."""

    @abstractmethod
    async def save_position(self, position: Position) -> None:
        """Save a position."""
        ...

    @abstractmethod
    async def get_position(self, market_id: str, exchange: str) -> Position | None:
        """Get a position by market and exchange."""
        ...

    @abstractmethod
    async def get_positions(self, exchange: str | None = None) -> list[Position]:
        """Get all positions with optional exchange filter."""
        ...


class SQLiteRepository(
    MarketRepository, QuoteRepository, TradeRepository, OrderRepository, PositionRepository
):
    """SQLite implementation of all repositories.

    Designed with TimescaleDB migration in mind:
    - Uses timestamp-based partitioning patterns
    - Stores all decimals as TEXT for precision
    - Uses ISO format for timestamps
    """

    def __init__(self, db_path: str = "polytrader.db") -> None:
        """Initialize SQLite repository.

        Args:
            db_path: Path to SQLite database file.
        """
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Connect to SQLite database."""
        self._conn = await aiosqlite.connect(self._db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        log.info("Connected to SQLite database", path=self._db_path)

    async def disconnect(self) -> None:
        """Disconnect from database."""
        if self._conn:
            await self._conn.close()
            self._conn = None
            log.info("Disconnected from SQLite database")

    async def initialize(self) -> None:
        """Create database schema."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        await self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS markets (
                id TEXT PRIMARY KEY,
                exchange TEXT NOT NULL,
                question TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                outcome TEXT,
                end_date TEXT,
                created_at TEXT NOT NULL,
                metadata TEXT DEFAULT '{}'
            );

            CREATE INDEX IF NOT EXISTS idx_markets_exchange ON markets(exchange);
            CREATE INDEX IF NOT EXISTS idx_markets_status ON markets(status);

            CREATE TABLE IF NOT EXISTS quotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                bid TEXT,
                ask TEXT,
                last TEXT,
                volume_24h TEXT DEFAULT '0',
                FOREIGN KEY (market_id) REFERENCES markets(id)
            );

            CREATE INDEX IF NOT EXISTS idx_quotes_market_time
                ON quotes(market_id, timestamp DESC);

            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                client_order_id TEXT,
                market_id TEXT NOT NULL,
                exchange TEXT NOT NULL,
                side TEXT NOT NULL,
                order_type TEXT NOT NULL,
                size TEXT NOT NULL,
                price TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                filled_size TEXT DEFAULT '0',
                average_fill_price TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                exchange_order_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_orders_market ON orders(market_id);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);

            CREATE TABLE IF NOT EXISTS trades (
                id TEXT PRIMARY KEY,
                order_id TEXT NOT NULL,
                market_id TEXT NOT NULL,
                exchange TEXT NOT NULL,
                side TEXT NOT NULL,
                size TEXT NOT NULL,
                price TEXT NOT NULL,
                fee TEXT DEFAULT '0',
                timestamp TEXT NOT NULL,
                exchange_trade_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_trades_market_time
                ON trades(market_id, timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_trades_order ON trades(order_id);

            CREATE TABLE IF NOT EXISTS positions (
                market_id TEXT NOT NULL,
                exchange TEXT NOT NULL,
                size TEXT NOT NULL DEFAULT '0',
                average_entry_price TEXT,
                realized_pnl TEXT DEFAULT '0',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (market_id, exchange)
            );
        """)
        await self._conn.commit()
        log.info("Database schema initialized")

    # Market methods
    async def save_market(self, market: Market) -> None:
        """Save a market."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        import json

        await self._conn.execute(
            """
            INSERT OR REPLACE INTO markets
            (id, exchange, question, description, status, outcome, end_date, created_at, metadata)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                market.id,
                market.exchange,
                market.question,
                market.description,
                market.status.value,
                market.outcome.value if market.outcome else None,
                market.end_date.isoformat() if market.end_date else None,
                market.created_at.isoformat(),
                json.dumps(market.metadata),
            ),
        )
        await self._conn.commit()

    async def get_market(self, market_id: str) -> Market | None:
        """Get a market by ID."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        cursor = await self._conn.execute(
            "SELECT * FROM markets WHERE id = ?", (market_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return self._row_to_market(row)

    async def get_markets(
        self, exchange: str | None = None, status: MarketStatus | None = None
    ) -> list[Market]:
        """Get markets with optional filters."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        query = "SELECT * FROM markets WHERE 1=1"
        params: list[Any] = []

        if exchange:
            query += " AND exchange = ?"
            params.append(exchange)
        if status:
            query += " AND status = ?"
            params.append(status.value)

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_market(row) for row in rows]

    def _row_to_market(self, row: aiosqlite.Row) -> Market:
        """Convert database row to Market."""
        import json
        from polytrader.core import MarketOutcome

        return Market(
            id=row["id"],
            exchange=row["exchange"],
            question=row["question"],
            description=row["description"],
            status=MarketStatus(row["status"]),
            outcome=MarketOutcome(row["outcome"]) if row["outcome"] else None,
            end_date=datetime.fromisoformat(row["end_date"]) if row["end_date"] else None,
            created_at=datetime.fromisoformat(row["created_at"]),
            metadata=json.loads(row["metadata"]) if row["metadata"] else {},
        )

    # Quote methods
    async def save_quote(self, quote: Quote) -> None:
        """Save a quote."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        await self._conn.execute(
            """
            INSERT INTO quotes (market_id, timestamp, bid, ask, last, volume_24h)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                quote.market_id,
                quote.timestamp.isoformat(),
                str(quote.bid) if quote.bid else None,
                str(quote.ask) if quote.ask else None,
                str(quote.last) if quote.last else None,
                str(quote.volume_24h),
            ),
        )
        await self._conn.commit()

    async def get_quotes(
        self,
        market_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 1000,
    ) -> list[Quote]:
        """Get historical quotes for a market."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        query = "SELECT * FROM quotes WHERE market_id = ?"
        params: list[Any] = [market_id]

        if start:
            query += " AND timestamp >= ?"
            params.append(start.isoformat())
        if end:
            query += " AND timestamp <= ?"
            params.append(end.isoformat())

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_quote(row) for row in rows]

    async def get_latest_quote(self, market_id: str) -> Quote | None:
        """Get the most recent quote for a market."""
        quotes = await self.get_quotes(market_id, limit=1)
        return quotes[0] if quotes else None

    def _row_to_quote(self, row: aiosqlite.Row) -> Quote:
        """Convert database row to Quote."""
        return Quote(
            market_id=row["market_id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            bid=Decimal(row["bid"]) if row["bid"] else None,
            ask=Decimal(row["ask"]) if row["ask"] else None,
            last=Decimal(row["last"]) if row["last"] else None,
            volume_24h=Decimal(row["volume_24h"]) if row["volume_24h"] else Decimal("0"),
        )

    # Trade methods
    async def save_trade(self, trade: Trade) -> None:
        """Save a trade."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        await self._conn.execute(
            """
            INSERT OR REPLACE INTO trades
            (id, order_id, market_id, exchange, side, size, price, fee, timestamp, exchange_trade_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(trade.id),
                str(trade.order_id),
                trade.market_id,
                trade.exchange,
                trade.side.value,
                str(trade.size),
                str(trade.price),
                str(trade.fee),
                trade.timestamp.isoformat(),
                trade.exchange_trade_id,
            ),
        )
        await self._conn.commit()

    async def get_trades(
        self,
        market_id: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
    ) -> list[Trade]:
        """Get trades with optional filters."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        query = "SELECT * FROM trades WHERE 1=1"
        params: list[Any] = []

        if market_id:
            query += " AND market_id = ?"
            params.append(market_id)
        if start:
            query += " AND timestamp >= ?"
            params.append(start.isoformat())
        if end:
            query += " AND timestamp <= ?"
            params.append(end.isoformat())

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_trade(row) for row in rows]

    def _row_to_trade(self, row: aiosqlite.Row) -> Trade:
        """Convert database row to Trade."""
        return Trade(
            id=UUID(row["id"]),
            order_id=UUID(row["order_id"]),
            market_id=row["market_id"],
            exchange=row["exchange"],
            side=OrderSide(row["side"]),
            size=Decimal(row["size"]),
            price=Decimal(row["price"]),
            fee=Decimal(row["fee"]),
            timestamp=datetime.fromisoformat(row["timestamp"]),
            exchange_trade_id=row["exchange_trade_id"],
        )

    # Order methods
    async def save_order(self, order: Order) -> None:
        """Save an order."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        await self._conn.execute(
            """
            INSERT OR REPLACE INTO orders
            (id, client_order_id, market_id, exchange, side, order_type, size, price,
             status, filled_size, average_fill_price, created_at, updated_at, exchange_order_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(order.id),
                order.client_order_id,
                order.market_id,
                order.exchange,
                order.side.value,
                order.order_type.value,
                str(order.size),
                str(order.price) if order.price else None,
                order.status.value,
                str(order.filled_size),
                str(order.average_fill_price) if order.average_fill_price else None,
                order.created_at.isoformat(),
                order.updated_at.isoformat(),
                order.exchange_order_id,
            ),
        )
        await self._conn.commit()

    async def get_order(self, order_id: UUID) -> Order | None:
        """Get an order by ID."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        cursor = await self._conn.execute(
            "SELECT * FROM orders WHERE id = ?", (str(order_id),)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return self._row_to_order(row)

    async def get_orders(
        self,
        market_id: str | None = None,
        status: OrderStatus | None = None,
        limit: int = 100,
    ) -> list[Order]:
        """Get orders with optional filters."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        query = "SELECT * FROM orders WHERE 1=1"
        params: list[Any] = []

        if market_id:
            query += " AND market_id = ?"
            params.append(market_id)
        if status:
            query += " AND status = ?"
            params.append(status.value)

        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_order(row) for row in rows]

    def _row_to_order(self, row: aiosqlite.Row) -> Order:
        """Convert database row to Order."""
        return Order(
            id=UUID(row["id"]),
            client_order_id=row["client_order_id"],
            market_id=row["market_id"],
            exchange=row["exchange"],
            side=OrderSide(row["side"]),
            order_type=OrderType(row["order_type"]),
            size=Decimal(row["size"]),
            price=Decimal(row["price"]) if row["price"] else None,
            status=OrderStatus(row["status"]),
            filled_size=Decimal(row["filled_size"]),
            average_fill_price=Decimal(row["average_fill_price"])
            if row["average_fill_price"]
            else None,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            exchange_order_id=row["exchange_order_id"],
        )

    # Position methods
    async def save_position(self, position: Position) -> None:
        """Save a position."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        await self._conn.execute(
            """
            INSERT OR REPLACE INTO positions
            (market_id, exchange, size, average_entry_price, realized_pnl, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                position.market_id,
                position.exchange,
                str(position.size),
                str(position.average_entry_price) if position.average_entry_price else None,
                str(position.realized_pnl),
                position.created_at.isoformat(),
                position.updated_at.isoformat(),
            ),
        )
        await self._conn.commit()

    async def get_position(self, market_id: str, exchange: str) -> Position | None:
        """Get a position by market and exchange."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        cursor = await self._conn.execute(
            "SELECT * FROM positions WHERE market_id = ? AND exchange = ?",
            (market_id, exchange),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return self._row_to_position(row)

    async def get_positions(self, exchange: str | None = None) -> list[Position]:
        """Get all positions with optional exchange filter."""
        if not self._conn:
            raise RuntimeError("Not connected to database")

        if exchange:
            query = "SELECT * FROM positions WHERE exchange = ? AND size != '0'"
            params: tuple[Any, ...] = (exchange,)
        else:
            query = "SELECT * FROM positions WHERE size != '0'"
            params = ()

        cursor = await self._conn.execute(query, params)
        rows = await cursor.fetchall()
        return [self._row_to_position(row) for row in rows]

    def _row_to_position(self, row: aiosqlite.Row) -> Position:
        """Convert database row to Position."""
        return Position(
            market_id=row["market_id"],
            exchange=row["exchange"],
            size=Decimal(row["size"]),
            average_entry_price=Decimal(row["average_entry_price"])
            if row["average_entry_price"]
            else None,
            realized_pnl=Decimal(row["realized_pnl"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
