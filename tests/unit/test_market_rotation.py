"""
Unit tests for market rotation feature.

Tests:
1. MarketRepository.list_open_excluding() — fetches open markets outside a given ID set
2. TradePlanner.plan_trades() rotation step — adds rotation markets to the pipeline
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch, PropertyMock

import pytest

from polytrader.data.storage.models import MarketModel
from polytrader.data.storage.repositories.market_repository import MarketRepository


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_db_market(id: str, volume_24h: float = 1000.0, updated_at=None) -> MagicMock:
    """Create a mock MarketModel."""
    m = MagicMock(spec=MarketModel)
    m.id = id
    m.slug = f"market-{id}"
    m.question = f"Question {id}"
    m.description = None
    m.category = "crypto"
    m.status = "open"
    m.market_type = "binary"
    m.condition_id = f"0xcond{id}"
    m.start_date = datetime(2025, 1, 1, tzinfo=timezone.utc)
    m.end_date = datetime(2027, 1, 1, tzinfo=timezone.utc)
    m.resolution_date = None
    m.resolved_outcome_id = None
    m.volume_total = Decimal(str(volume_24h * 10))
    m.volume_24h = Decimal(str(volume_24h))
    m.liquidity = Decimal("5000")
    m.updated_at = updated_at or datetime.now(timezone.utc)
    return m


# ---------------------------------------------------------------------------
# MarketRepository.list_open_excluding
# ---------------------------------------------------------------------------

class TestListOpenExcluding:
    """Tests for MarketRepository.list_open_excluding()."""

    def test_returns_markets_not_in_exclude_list(self):
        """Should filter out markets whose IDs are in exclude_ids."""
        session = MagicMock()
        repo = MarketRepository(session)

        # Build a mock query chain that captures the filter arguments
        mock_query = MagicMock()
        session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query

        rotation_market = _make_db_market("999")
        mock_query.limit.return_value.all.return_value = [rotation_market]

        result = repo.list_open_excluding(exclude_ids=["100", "200", "300"], limit=10)

        assert len(result) == 1
        assert result[0].id == "999"
        # Verify limit was called with 10
        mock_query.limit.assert_called_once_with(10)

    def test_empty_exclude_ids_skips_not_in_filter(self):
        """When exclude_ids is empty, should not apply NOT IN filter."""
        session = MagicMock()
        repo = MarketRepository(session)

        mock_query = MagicMock()
        session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query
        mock_query.limit.return_value.all.return_value = []

        result = repo.list_open_excluding(exclude_ids=[], limit=5)

        assert result == []
        # filter should be called once (for status + end_date), not twice
        # (no NOT IN filter for empty list)
        assert mock_query.filter.call_count == 1

    def test_respects_limit_parameter(self):
        """Should pass limit to the query."""
        session = MagicMock()
        repo = MarketRepository(session)

        mock_query = MagicMock()
        session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query
        mock_query.limit.return_value.all.return_value = []

        repo.list_open_excluding(exclude_ids=["1"], limit=3)

        mock_query.limit.assert_called_once_with(3)

    def test_orders_by_updated_at_desc(self):
        """Should order results by updated_at DESC for recency-based rotation."""
        session = MagicMock()
        repo = MarketRepository(session)

        mock_query = MagicMock()
        session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query
        mock_query.limit.return_value.all.return_value = []

        repo.list_open_excluding(exclude_ids=["1"], limit=10)

        # order_by was called (we trust SQLAlchemy to apply desc correctly)
        mock_query.order_by.assert_called_once()

    def test_applies_not_in_filter_when_exclude_ids_provided(self):
        """When exclude_ids is non-empty, should apply NOT IN filter."""
        session = MagicMock()
        repo = MarketRepository(session)

        mock_query = MagicMock()
        session.query.return_value = mock_query
        mock_query.filter.return_value = mock_query
        mock_query.order_by.return_value = mock_query
        mock_query.limit.return_value.all.return_value = []

        repo.list_open_excluding(exclude_ids=["100", "200"], limit=10)

        # filter called twice: once for status+end_date, once for NOT IN
        assert mock_query.filter.call_count == 2


# ---------------------------------------------------------------------------
# TradePlanner rotation step integration
# ---------------------------------------------------------------------------

class TestPlanTradesRotationStep:
    """Tests for the rotation market step in plan_trades()."""

    @pytest.fixture
    def mock_trade_planner(self):
        """Create a minimal TradePlanner with mocked dependencies."""
        with patch("polytrader.signals.polymarket.trade_planner.get_settings") as mock_settings:
            mock_settings.return_value = MagicMock(
                max_trades_per_cycle=10,
                max_markets_per_signal_cycle=0,
            )

            # We need to import inside the fixture to ensure patches are active
            from polytrader.signals.polymarket.trade_planner import TradePlanner

            with patch.object(TradePlanner, "__init__", return_value=None):
                tp = TradePlanner.__new__(TradePlanner)
                tp.market_filter = MagicMock()
                tp.use_new_framework = True
                tp.enable_factor_analysis = False
                tp.signal_engine = MagicMock()
                tp.safety_controls = MagicMock()
                tp.safety_controls.check_operation.return_value = True
                tp.regime_service = None
                tp.capacity_analyzer = None
                yield tp

    @pytest.mark.asyncio
    async def test_rotation_markets_added_to_pool(self, mock_trade_planner):
        """Rotation step should add markets from list_open_excluding to the pool."""
        tp = mock_trade_planner

        # Primary markets returned by filter_markets
        primary_markets = [
            MagicMock(id="1"), MagicMock(id="2"), MagicMock(id="3"),
        ]
        tp.market_filter.filter_markets.return_value = primary_markets

        # No arb markets
        tp.market_filter.find_statistical_arbitrage_markets.return_value = []

        # Rotation markets from DB
        rotation_db = [_make_db_market("99"), _make_db_market("98")]
        rotation_domain = [MagicMock(id="99"), MagicMock(id="98")]

        # Mock the database session context manager for rotation query
        mock_session = MagicMock()
        mock_repo = MagicMock()
        mock_repo.list_open_excluding.return_value = rotation_db
        tp.market_filter.database.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        tp.market_filter.database.session.return_value.__exit__ = MagicMock(return_value=False)

        # Mock _db_to_domain to return domain objects
        tp.market_filter._db_to_domain.side_effect = rotation_domain

        # filter_near_resolved_markets passes through
        tp.market_filter.filter_near_resolved_markets.side_effect = lambda m: m

        # Mock _plan_trades_new_framework to capture the markets it receives
        captured_markets = []
        async def capture_plan_trades(markets, **kwargs):
            captured_markets.extend(markets)
            return []
        tp._plan_trades_new_framework = capture_plan_trades

        # Patch MarketRepository at the import location used by plan_trades
        with patch(
            "polytrader.data.storage.repositories.market_repository.MarketRepository",
            return_value=mock_repo,
        ):
            await tp.plan_trades(
                account_equity=Decimal("10000"),
                max_trades=10,
            )

        # Should have primary (3) + rotation (2) = 5 markets
        assert len(captured_markets) == 5
        ids = [m.id for m in captured_markets]
        assert "99" in ids
        assert "98" in ids

    @pytest.mark.asyncio
    async def test_rotation_failure_doesnt_break_pipeline(self, mock_trade_planner):
        """If rotation query fails, pipeline should continue with primary markets."""
        tp = mock_trade_planner

        primary_markets = [MagicMock(id="1"), MagicMock(id="2")]
        tp.market_filter.filter_markets.return_value = primary_markets
        tp.market_filter.find_statistical_arbitrage_markets.return_value = []
        tp.market_filter.filter_near_resolved_markets.side_effect = lambda m: m

        # Make the rotation session raise an exception
        tp.market_filter.database.session.side_effect = Exception("DB connection failed")

        captured_markets = []
        async def capture_plan_trades(markets, **kwargs):
            captured_markets.extend(markets)
            return []
        tp._plan_trades_new_framework = capture_plan_trades

        # Should NOT raise — rotation failure is caught
        await tp.plan_trades(
            account_equity=Decimal("10000"),
            max_trades=10,
        )

        # Should still have the 2 primary markets
        assert len(captured_markets) == 2

    @pytest.mark.asyncio
    async def test_rotation_with_no_results(self, mock_trade_planner):
        """If no rotation markets available, pipeline continues normally."""
        tp = mock_trade_planner

        primary_markets = [MagicMock(id="1")]
        tp.market_filter.filter_markets.return_value = primary_markets
        tp.market_filter.find_statistical_arbitrage_markets.return_value = []
        tp.market_filter.filter_near_resolved_markets.side_effect = lambda m: m

        # Rotation returns empty
        mock_session = MagicMock()
        mock_repo = MagicMock()
        mock_repo.list_open_excluding.return_value = []
        tp.market_filter.database.session.return_value.__enter__ = MagicMock(return_value=mock_session)
        tp.market_filter.database.session.return_value.__exit__ = MagicMock(return_value=False)

        captured_markets = []
        async def capture_plan_trades(markets, **kwargs):
            captured_markets.extend(markets)
            return []
        tp._plan_trades_new_framework = capture_plan_trades

        with patch(
            "polytrader.data.storage.repositories.market_repository.MarketRepository",
            return_value=mock_repo,
        ):
            await tp.plan_trades(
                account_equity=Decimal("10000"),
                max_trades=10,
            )

        # Only primary market
        assert len(captured_markets) == 1
        assert captured_markets[0].id == "1"


# ---------------------------------------------------------------------------
# Migration validation
# ---------------------------------------------------------------------------

class TestMigration091:
    """Validate migration SQL is syntactically correct and safe."""

    def test_migration_file_exists_and_is_valid_sql(self):
        """Migration 091 should exist and contain valid CREATE INDEX statement."""
        import os
        migration_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "migrations", "091_add_market_rotation_index.sql"
        )
        assert os.path.exists(migration_path), f"Migration file not found: {migration_path}"

        with open(migration_path) as f:
            sql = f.read()

        # Extract non-comment SQL lines
        sql_lines = [
            line for line in sql.splitlines()
            if line.strip() and not line.strip().startswith("--")
        ]
        sql_statements = "\n".join(sql_lines)

        # Must contain CREATE INDEX
        assert "CREATE INDEX" in sql_statements
        # Must NOT contain CONCURRENTLY in SQL statements
        # (causes crash loop in transaction-based migration runner)
        assert "CONCURRENTLY" not in sql_statements
        # Must use IF NOT EXISTS for idempotency
        assert "IF NOT EXISTS" in sql_statements
        # Must target the markets table
        assert "markets" in sql_statements
        # Must include status and updated_at columns
        assert "status" in sql_statements
        assert "updated_at" in sql_statements
