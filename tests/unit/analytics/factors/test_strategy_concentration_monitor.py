"""
Unit tests for StrategyConcentrationMonitor.

Tests HHI calculation, crowding detection, and alert generation.
"""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from polytrader.analytics.factors.strategy_fingerprinter import (
    StrategyArchetype,
)
from polytrader.analytics.factors.strategy_concentration_monitor import (
    CrowdingAlert,
    StrategyConcentration,
    StrategyConcentrationMonitor,
)


@pytest.fixture
def mock_session():
    """Create mock database session."""
    return AsyncMock()


@pytest.fixture
def mock_fingerprinter():
    """Create mock StrategyFingerprinter."""
    return AsyncMock()


@pytest.fixture
def monitor(mock_session, mock_fingerprinter):
    """Create monitor with mock fingerprinter."""
    return StrategyConcentrationMonitor(
        session=mock_session,
        fingerprinter=mock_fingerprinter,
    )


# ────────────────────────────────────────────────────────────────
# HHI calculation tests
# ────────────────────────────────────────────────────────────────


class TestHHI:
    """Test Herfindahl-Hirschman Index calculation."""

    @pytest.mark.asyncio
    async def test_hhi_monopoly(self, monitor, mock_fingerprinter):
        """Single archetype = HHI of 1.0 (maximum concentration)."""
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 1.0,
        }

        concentration = await monitor.calculate_concentration("mkt1")

        assert concentration.hhi == 1.0
        assert concentration.is_crowded is True
        assert concentration.dominant_archetype == StrategyArchetype.MOMENTUM
        assert concentration.dominant_share == 1.0

    @pytest.mark.asyncio
    async def test_hhi_perfectly_distributed(
        self, monitor, mock_fingerprinter
    ):
        """Equal distribution across 4 archetypes = HHI of 0.25."""
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.25,
            StrategyArchetype.MEAN_REVERSION: 0.25,
            StrategyArchetype.SPREAD_CAPTURE: 0.25,
            StrategyArchetype.UNKNOWN: 0.25,
        }

        concentration = await monitor.calculate_concentration("mkt2")

        assert concentration.hhi == 0.25
        assert concentration.is_crowded is False
        assert concentration.dominant_share == 0.25

    @pytest.mark.asyncio
    async def test_hhi_moderate_concentration(
        self, monitor, mock_fingerprinter
    ):
        """One dominant archetype at 50% among 4."""
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.50,
            StrategyArchetype.MEAN_REVERSION: 0.20,
            StrategyArchetype.SPREAD_CAPTURE: 0.15,
            StrategyArchetype.UNKNOWN: 0.15,
        }

        concentration = await monitor.calculate_concentration("mkt3")

        # HHI = 0.50^2 + 0.20^2 + 0.15^2 + 0.15^2 = 0.25 + 0.04 + 0.0225 + 0.0225 = 0.335
        assert 0.33 <= concentration.hhi <= 0.34
        assert concentration.is_crowded is False
        assert concentration.dominant_archetype == StrategyArchetype.MOMENTUM


# ────────────────────────────────────────────────────────────────
# Alert generation tests
# ────────────────────────────────────────────────────────────────


class TestAlerts:
    """Test crowding alert generation."""

    @pytest.mark.asyncio
    async def test_crowding_high_alert(self, monitor, mock_fingerprinter):
        """Dominant archetype > 60% triggers CROWDING_HIGH alert."""
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.70,
            StrategyArchetype.UNKNOWN: 0.30,
        }

        alerts = await monitor.check_for_alerts("mkt_crowded")

        assert len(alerts) >= 1
        crowding_alerts = [
            a for a in alerts if a.alert_type == "crowding_high"
        ]
        assert len(crowding_alerts) == 1
        assert (
            crowding_alerts[0].dominant_archetype == StrategyArchetype.MOMENTUM
        )
        assert crowding_alerts[0].recommendation == "avoid"
        assert crowding_alerts[0].confidence > 0.0

    @pytest.mark.asyncio
    async def test_no_alert_below_threshold(
        self, monitor, mock_fingerprinter
    ):
        """No alerts when concentration is below thresholds."""
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.40,
            StrategyArchetype.MEAN_REVERSION: 0.30,
            StrategyArchetype.UNKNOWN: 0.30,
        }

        alerts = await monitor.check_for_alerts("mkt_ok")

        assert len(alerts) == 0

    @pytest.mark.asyncio
    async def test_new_strategy_entering_alert(
        self, monitor, mock_fingerprinter
    ):
        """New archetype appearing > 10% triggers alert."""
        # Store a previous snapshot with no WHALE_COPY
        old_dist = {
            StrategyArchetype.MOMENTUM: 0.50,
            StrategyArchetype.UNKNOWN: 0.50,
        }
        monitor._store_snapshot("mkt_new_entry", old_dist)

        # Backdate the snapshot to 25 hours ago
        ts, dist = monitor._history["mkt_new_entry"][-1]
        monitor._history["mkt_new_entry"][-1] = (
            datetime.now(timezone.utc) - timedelta(hours=25),
            dist,
        )

        # Now WHALE_COPY appears at 15%
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.45,
            StrategyArchetype.WHALE_COPY: 0.15,
            StrategyArchetype.UNKNOWN: 0.40,
        }

        alerts = await monitor.check_for_alerts("mkt_new_entry")

        new_entry_alerts = [
            a for a in alerts if a.alert_type == "new_strategy_entering"
        ]
        assert len(new_entry_alerts) == 1
        assert (
            new_entry_alerts[0].dominant_archetype
            == StrategyArchetype.WHALE_COPY
        )
        assert new_entry_alerts[0].recommendation == "monitor"

    @pytest.mark.asyncio
    async def test_strategy_exodus_alert(
        self, monitor, mock_fingerprinter
    ):
        """Archetype dropping from > 20% to < 5% triggers exodus alert."""
        # Store a previous snapshot with SPREAD_CAPTURE at 25%
        old_dist = {
            StrategyArchetype.MOMENTUM: 0.40,
            StrategyArchetype.SPREAD_CAPTURE: 0.25,
            StrategyArchetype.UNKNOWN: 0.35,
        }
        monitor._store_snapshot("mkt_exodus", old_dist)

        # Backdate
        ts, dist = monitor._history["mkt_exodus"][-1]
        monitor._history["mkt_exodus"][-1] = (
            datetime.now(timezone.utc) - timedelta(hours=25),
            dist,
        )

        # Now SPREAD_CAPTURE is at 3%
        mock_fingerprinter.get_market_strategy_distribution.return_value = {
            StrategyArchetype.MOMENTUM: 0.55,
            StrategyArchetype.SPREAD_CAPTURE: 0.03,
            StrategyArchetype.UNKNOWN: 0.42,
        }

        alerts = await monitor.check_for_alerts("mkt_exodus")

        exodus_alerts = [
            a for a in alerts if a.alert_type == "strategy_exodus"
        ]
        assert len(exodus_alerts) == 1
        assert (
            exodus_alerts[0].dominant_archetype
            == StrategyArchetype.SPREAD_CAPTURE
        )
        assert exodus_alerts[0].recommendation == "investigate"


# ────────────────────────────────────────────────────────────────
# Change detection tests
# ────────────────────────────────────────────────────────────────


class TestChangeDetection:
    """Test _detect_changes() for new/exiting archetypes."""

    def test_no_previous_data(self, monitor):
        """No previous data → no changes detected."""
        current = {StrategyArchetype.MOMENTUM: 0.5, StrategyArchetype.UNKNOWN: 0.5}
        new, exiting, hhi_change = monitor._detect_changes(current, None)

        assert new == []
        assert exiting == []
        assert hhi_change == 0.0

    def test_detect_new_archetype(self, monitor):
        """Archetype going from 0% to > 10% → new."""
        previous = {StrategyArchetype.MOMENTUM: 1.0}
        current = {
            StrategyArchetype.MOMENTUM: 0.80,
            StrategyArchetype.WHALE_COPY: 0.20,
        }

        new, exiting, _ = monitor._detect_changes(current, previous)

        assert StrategyArchetype.WHALE_COPY in new
        assert exiting == []

    def test_detect_exiting_archetype(self, monitor):
        """Archetype dropping from > 20% to < 5% → exiting."""
        previous = {
            StrategyArchetype.MOMENTUM: 0.50,
            StrategyArchetype.SPREAD_CAPTURE: 0.30,
            StrategyArchetype.UNKNOWN: 0.20,
        }
        current = {
            StrategyArchetype.MOMENTUM: 0.60,
            StrategyArchetype.SPREAD_CAPTURE: 0.02,
            StrategyArchetype.UNKNOWN: 0.38,
        }

        new, exiting, _ = monitor._detect_changes(current, previous)

        assert StrategyArchetype.SPREAD_CAPTURE in exiting
        assert new == []

    def test_hhi_change_positive(self, monitor):
        """Increasing concentration → positive HHI change."""
        previous = {
            StrategyArchetype.MOMENTUM: 0.50,
            StrategyArchetype.UNKNOWN: 0.50,
        }
        current = {
            StrategyArchetype.MOMENTUM: 0.80,
            StrategyArchetype.UNKNOWN: 0.20,
        }

        _, _, hhi_change = monitor._detect_changes(current, previous)

        # previous HHI = 0.25 + 0.25 = 0.50
        # current HHI = 0.64 + 0.04 = 0.68
        assert hhi_change > 0


# ────────────────────────────────────────────────────────────────
# History / caching tests
# ────────────────────────────────────────────────────────────────


class TestHistory:
    """Test snapshot history management."""

    def test_store_and_retrieve_snapshot(self, monitor):
        """Store a snapshot and retrieve via _get_previous_distribution."""
        dist = {StrategyArchetype.MOMENTUM: 0.6, StrategyArchetype.UNKNOWN: 0.4}
        monitor._store_snapshot("mkt1", dist)

        # Should not find anything for 24h ago (just stored now)
        prev = monitor._get_previous_distribution("mkt1", hours=24)
        assert prev is None

    def test_history_pruning(self, monitor):
        """Old snapshots beyond SNAPSHOT_HISTORY_HOURS are pruned."""
        dist = {StrategyArchetype.MOMENTUM: 1.0}
        monitor._store_snapshot("mkt_prune", dist)

        # Backdate beyond history window
        old_ts = datetime.now(timezone.utc) - timedelta(hours=100)
        monitor._history["mkt_prune"][-1] = (old_ts, dist)

        # Store a new snapshot — should prune the old one
        monitor._store_snapshot("mkt_prune", dist)
        assert len(monitor._history["mkt_prune"]) == 1  # Old one pruned

    def test_get_hhi_no_data(self, monitor):
        """get_hhi returns None when no data."""
        assert monitor.get_hhi("nonexistent") is None

    def test_get_hhi_from_cache(self, monitor):
        """get_hhi returns calculated value from history."""
        dist = {StrategyArchetype.MOMENTUM: 0.5, StrategyArchetype.UNKNOWN: 0.5}
        monitor._store_snapshot("mkt_hhi", dist)

        hhi = monitor.get_hhi("mkt_hhi")
        assert hhi is not None
        assert hhi == pytest.approx(0.5, abs=0.01)

    def test_clear_history(self, monitor):
        """clear_history removes all snapshots."""
        monitor._store_snapshot("mkt1", {StrategyArchetype.UNKNOWN: 1.0})
        monitor._store_snapshot("mkt2", {StrategyArchetype.MOMENTUM: 1.0})
        assert len(monitor._history) == 2

        monitor.clear_history()
        assert len(monitor._history) == 0


# ────────────────────────────────────────────────────────────────
# Scan all markets tests
# ────────────────────────────────────────────────────────────────


class TestScanAllMarkets:
    """Test scan_all_active_markets()."""

    @pytest.mark.asyncio
    async def test_scan_no_active_markets(
        self, monitor, mock_session, mock_fingerprinter
    ):
        """No markets with sufficient trades → empty alerts."""
        mock_result = MagicMock()
        mock_result.fetchall.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)

        alerts = await monitor.scan_all_active_markets()
        assert alerts == []

    @pytest.mark.asyncio
    async def test_scan_handles_errors_gracefully(
        self, monitor, mock_session, mock_fingerprinter
    ):
        """DB error during scan → empty results, no crash."""
        mock_session.execute = AsyncMock(
            side_effect=Exception("DB connection failed")
        )

        alerts = await monitor.scan_all_active_markets()
        assert alerts == []


# ────────────────────────────────────────────────────────────────
# Dataclass tests
# ────────────────────────────────────────────────────────────────


def test_strategy_concentration_fields():
    """Verify StrategyConcentration dataclass."""
    conc = StrategyConcentration(
        market_id="mkt1",
        timestamp=datetime.now(timezone.utc),
        distribution={StrategyArchetype.MOMENTUM: 0.7, StrategyArchetype.UNKNOWN: 0.3},
        dominant_archetype=StrategyArchetype.MOMENTUM,
        dominant_share=0.7,
        hhi=0.58,
        is_crowded=True,
    )
    assert conc.market_id == "mkt1"
    assert conc.is_crowded is True
    assert conc.new_archetypes == []
    assert conc.exiting_archetypes == []


def test_crowding_alert_fields():
    """Verify CrowdingAlert dataclass."""
    alert = CrowdingAlert(
        market_id="mkt1",
        alert_type="crowding_high",
        dominant_archetype=StrategyArchetype.MOMENTUM,
        dominant_share=0.75,
        recommendation="avoid",
        confidence=0.9,
    )
    assert alert.market_id == "mkt1"
    assert alert.alert_type == "crowding_high"
    assert isinstance(alert.timestamp, datetime)
