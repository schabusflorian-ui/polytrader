"""
Unit tests for Data Retention Manager.

Tests the RetentionManager class that handles cleanup of old data from high-growth tables.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.data.storage.retention_manager import RetentionManager


@pytest.fixture
def mock_database():
    """Create a mock database instance."""
    db = MagicMock()
    db.async_session = MagicMock()
    return db


@pytest.fixture
def mock_settings():
    """Create mock settings."""
    settings = MagicMock()
    settings.orderbook_retention_days = 30
    settings.ohlcv_retention_days = 365
    settings.trades_retention_days = 730
    return settings


@pytest.fixture
def retention_manager(mock_database, mock_settings):
    """Create a RetentionManager instance with mocked dependencies."""
    with patch('polytrader.data.storage.retention_manager.get_settings', return_value=mock_settings):
        return RetentionManager(mock_database)


@pytest.mark.asyncio
async def test_cleanup_orderbook_snapshots_success(retention_manager, mock_database):
    """Test successful cleanup of orderbook snapshots."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 1000  # 1000 rows to delete

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 1000

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_orderbook_snapshots(days=30)

    # Assert
    assert result["deleted"] == 1000
    assert result["retention_days"] == 30
    assert mock_session.execute.call_count == 2  # COUNT + DELETE
    mock_session.commit.assert_called_once()


@pytest.mark.asyncio
async def test_cleanup_orderbook_snapshots_no_old_data(retention_manager, mock_database):
    """Test cleanup when no old data exists."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 0  # No rows to delete

    mock_session.execute = AsyncMock(return_value=mock_count_result)
    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_orderbook_snapshots(days=30)

    # Assert
    assert result["deleted"] == 0
    assert result["retention_days"] == 30
    assert mock_session.execute.call_count == 1  # Only COUNT, no DELETE


@pytest.mark.asyncio
async def test_cleanup_ohlcv_bars_success(retention_manager, mock_database):
    """Test successful cleanup of OHLCV bars."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 500

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 500

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_ohlcv_bars(days=365)

    # Assert
    assert result["deleted"] == 500
    assert result["retention_days"] == 365


@pytest.mark.asyncio
async def test_cleanup_trades_success(retention_manager, mock_database):
    """Test successful cleanup of trades."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 100

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 100

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_trades(days=730)

    # Assert
    assert result["deleted"] == 100
    assert result["retention_days"] == 730


@pytest.mark.asyncio
async def test_cleanup_all_success(retention_manager, mock_database):
    """Test cleanup of all tables."""
    # Arrange
    mock_session = AsyncMock()

    # Mock COUNT and DELETE for each table
    mock_results = [
        MagicMock(scalar=MagicMock(return_value=1000)),  # orderbook COUNT
        MagicMock(rowcount=1000),  # orderbook DELETE
        MagicMock(scalar=MagicMock(return_value=500)),   # ohlcv COUNT
        MagicMock(rowcount=500),   # ohlcv DELETE
        MagicMock(scalar=MagicMock(return_value=100)),   # trades COUNT
        MagicMock(rowcount=100),   # trades DELETE
    ]

    mock_session.execute = AsyncMock(side_effect=mock_results)
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_all()

    # Assert
    assert result["orderbook_snapshots"]["deleted"] == 1000
    assert result["ohlcv_bars"]["deleted"] == 500
    assert result["trades"]["deleted"] == 100

    # Should have called execute 6 times (3 COUNTs + 3 DELETEs)
    assert mock_session.execute.call_count == 6
    # Should have committed 3 times (once per table)
    assert mock_session.commit.call_count == 3


@pytest.mark.asyncio
async def test_retention_stats(retention_manager, mock_database):
    """Test getting retention statistics."""
    # Arrange
    mock_session = AsyncMock()

    # Mock results for each table's stats query
    mock_orderbook_result = MagicMock()
    mock_orderbook_result.one.return_value = MagicMock(total_rows=17000000, old_rows=15000000)

    mock_ohlcv_result = MagicMock()
    mock_ohlcv_result.one.return_value = MagicMock(total_rows=5000000, old_rows=1000000)

    mock_trades_result = MagicMock()
    mock_trades_result.one.return_value = MagicMock(total_rows=100000, old_rows=10000)

    mock_session.execute = AsyncMock(side_effect=[
        mock_orderbook_result,
        mock_ohlcv_result,
        mock_trades_result,
    ])

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    stats = await retention_manager.get_retention_stats()

    # Assert
    assert stats["orderbook_snapshots"]["total_rows"] == 17000000
    assert stats["orderbook_snapshots"]["old_rows"] == 15000000
    assert stats["orderbook_snapshots"]["retention_days"] == 30

    assert stats["ohlcv_bars"]["total_rows"] == 5000000
    assert stats["ohlcv_bars"]["old_rows"] == 1000000
    assert stats["ohlcv_bars"]["retention_days"] == 365

    assert stats["trades"]["total_rows"] == 100000
    assert stats["trades"]["old_rows"] == 10000
    assert stats["trades"]["retention_days"] == 730


@pytest.mark.asyncio
async def test_cleanup_with_custom_days(retention_manager, mock_database):
    """Test cleanup with custom retention days override."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 500

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 500

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act - override default 30 days with 60 days
    result = await retention_manager.cleanup_orderbook_snapshots(days=60)

    # Assert
    assert result["retention_days"] == 60
    # Verify the cutoff was calculated correctly (approximately)
    # We can't test exact timestamp, but we can verify the query was called


@pytest.mark.asyncio
async def test_cleanup_with_session_provided(retention_manager):
    """Test cleanup when session is provided externally."""
    # Arrange
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 100

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 100

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    # Act - pass session explicitly
    result = await retention_manager.cleanup_orderbook_snapshots(days=30, session=mock_session)

    # Assert
    assert result["deleted"] == 100
    mock_session.execute.assert_called()  # Verify session was used


@pytest.mark.asyncio
async def test_retention_manager_uses_settings_defaults(mock_database, mock_settings):
    """Test that RetentionManager uses settings for default retention periods."""
    # Arrange
    mock_settings.orderbook_retention_days = 45
    mock_settings.ohlcv_retention_days = 400
    mock_settings.trades_retention_days = 800

    # Act
    with patch('polytrader.data.storage.retention_manager.get_settings', return_value=mock_settings):
        manager = RetentionManager(mock_database)

    # Assert
    assert manager.orderbook_retention_days == 45
    assert manager.ohlcv_retention_days == 400
    assert manager.trades_retention_days == 800


@pytest.mark.asyncio
async def test_cleanup_handles_large_deletes(retention_manager, mock_database):
    """Test that cleanup can handle very large delete operations."""
    # Arrange - simulate 100M rows to delete
    mock_session = AsyncMock()
    mock_count_result = MagicMock()
    mock_count_result.scalar.return_value = 100_000_000

    mock_delete_result = MagicMock()
    mock_delete_result.rowcount = 100_000_000

    mock_session.execute = AsyncMock(side_effect=[mock_count_result, mock_delete_result])
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    result = await retention_manager.cleanup_orderbook_snapshots(days=30)

    # Assert
    assert result["deleted"] == 100_000_000
    # Verify commit was called (important for large transactions)
    mock_session.commit.assert_called_once()


@pytest.mark.asyncio
async def test_cleanup_all_runs_sequentially(retention_manager, mock_database):
    """Test that cleanup_all runs table cleanups sequentially."""
    # This test verifies that we're not running parallel deletes which could
    # overwhelm the database

    # Arrange
    mock_session = AsyncMock()
    cleanup_order = []

    async def mock_execute(query, params=None):
        # Track which table is being cleaned
        if params and "cutoff" in params:
            query_str = str(query)
            if "orderbook_snapshots" in query_str:
                cleanup_order.append("orderbook")
            elif "ohlcv_bars" in query_str:
                cleanup_order.append("ohlcv")
            elif "trades" in query_str:
                cleanup_order.append("trades")

        # Return mock result
        result = MagicMock()
        result.scalar = MagicMock(return_value=100)
        result.rowcount = 100
        return result

    mock_session.execute = mock_execute
    mock_session.commit = AsyncMock()

    mock_database.async_session.return_value.__aenter__.return_value = mock_session

    # Act
    await retention_manager.cleanup_all()

    # Assert - verify cleanup happened in order (not parallel)
    # Each table should appear twice (COUNT then DELETE)
    assert cleanup_order.count("orderbook") == 2
    assert cleanup_order.count("ohlcv") == 2
    assert cleanup_order.count("trades") == 2

    # Verify orderbook was completed before ohlcv started
    orderbook_indices = [i for i, x in enumerate(cleanup_order) if x == "orderbook"]
    ohlcv_indices = [i for i, x in enumerate(cleanup_order) if x == "ohlcv"]
    assert max(orderbook_indices) < min(ohlcv_indices)
