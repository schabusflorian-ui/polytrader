"""
Kill switch restart simulation tests.

Verify that kill switch state persists across service restarts on Railway.
Each test creates fresh KillSwitch instances (simulating new Python processes)
and verifies state is preserved in PostgreSQL.
"""

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text

from tests.integration.conftest import requires_postgres_compatible_db
from polytrader.orchestration.kill_switch import (
    KillSwitch,
    KillSwitchTrigger,
    _stop_signal_generation,
)


@pytest.fixture
def kill_switch():
    """Get a fresh KillSwitch instance and reset state before/after test."""
    ks = KillSwitch()

    # Reset to clean state
    with ks.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = FALSE,
                    signal_generation_stopped = FALSE,
                    pending_orders_cancelled = FALSE,
                    positions_closed = FALSE,
                    activated_at = NULL,
                    activated_by = NULL,
                    activation_reason = NULL,
                    deactivated_at = NULL,
                    deactivated_by = NULL,
                    updated_at = NOW()
                WHERE id = 1
            """)
        )
        conn.commit()

    yield ks

    # Cleanup after test
    with ks.engine.connect() as conn:
        conn.execute(
            text("""
                UPDATE kill_switch_state
                SET is_active = FALSE,
                    signal_generation_stopped = FALSE,
                    pending_orders_cancelled = FALSE,
                    positions_closed = FALSE,
                    updated_at = NOW()
                WHERE id = 1
            """)
        )
        conn.commit()


@requires_postgres_compatible_db
class TestKillSwitchRestart:
    """Tests verifying kill switch state persists across service restarts."""

    def test_kill_switch_survives_restart(self, kill_switch):
        """Activate kill switch, create new instance (restart), verify still active."""
        # Activate via the first instance
        result = kill_switch.activate(
            reason="Testing restart persistence",
            triggered_by=KillSwitchTrigger.MANUAL,
        )
        assert result is True
        assert kill_switch.is_active()

        # Simulate restart: create a completely new KillSwitch instance
        restarted_ks = KillSwitch()

        # New instance should see the active state from the database
        assert restarted_ks.is_active()

        # Deactivate via new instance
        restarted_ks.deactivate(deactivated_by="restart_test")
        assert not restarted_ks.is_active()

        # Original instance should also see deactivation
        assert not kill_switch.is_active()

    def test_kill_switch_state_details_survive_restart(self, kill_switch):
        """Verify all state fields (reason, trigger, action flags) persist across restart."""
        # Activate with specific details
        kill_switch.activate(
            reason="Reconciliation mismatch: 3 positions differ",
            triggered_by=KillSwitchTrigger.RECONCILIATION,
        )

        # Record actions
        _stop_signal_generation(kill_switch)
        kill_switch.record_action("pending_orders_cancelled")

        # Simulate restart
        restarted_ks = KillSwitch()
        state = restarted_ks.get_state()

        # All fields should be preserved
        assert state.is_active is True
        assert state.activated_by == "reconciliation"
        assert state.activation_reason == "Reconciliation mismatch: 3 positions differ"
        assert state.activated_at is not None
        assert state.signal_generation_stopped is True
        assert state.pending_orders_cancelled is True

    def test_kill_switch_deactivate_persists_across_restart(self, kill_switch):
        """Activate → restart → deactivate → restart again → verify still deactivated."""
        # Activate
        kill_switch.activate(
            reason="Multi-restart test",
            triggered_by=KillSwitchTrigger.MANUAL,
        )

        # Restart 1: verify active
        ks2 = KillSwitch()
        assert ks2.is_active()

        # Deactivate via second instance
        ks2.deactivate(deactivated_by="operator_after_investigation")

        # Restart 2: verify still deactivated
        ks3 = KillSwitch()
        assert not ks3.is_active()

        state = ks3.get_state()
        assert state.is_active is False

    def test_kill_switch_history_survives_restart(self, kill_switch):
        """Verify activation history is queryable after restart."""
        # Activate
        kill_switch.activate(
            reason="History persistence test",
            triggered_by=KillSwitchTrigger.STALENESS,
        )

        # Simulate restart
        restarted_ks = KillSwitch()

        # Query history from new instance
        with restarted_ks.engine.connect() as conn:
            result = conn.execute(
                text("""
                    SELECT event_type, triggered_by, reason
                    FROM kill_switch_history
                    WHERE reason = 'History persistence test'
                    ORDER BY event_time DESC
                    LIMIT 1
                """)
            )
            row = result.fetchone()

        assert row is not None
        assert row[0] == "activated"
        assert row[1] == "staleness"
        assert row[2] == "History persistence test"


@requires_postgres_compatible_db
class TestKillSwitchFailSafe:
    """Tests verifying fail-safe behavior when DB is unavailable."""

    def test_is_active_returns_true_on_db_failure(self):
        """Kill switch returns True (halt trading) when DB is unreachable."""
        ks = KillSwitch()

        # Replace engine with one that points to a non-existent database
        ks.engine = create_engine(
            "postgresql://invalid:invalid@localhost:1/nonexistent",
            pool_pre_ping=False,
            pool_size=1,
            connect_args={"connect_timeout": 1},
        )

        # Should return True (fail-safe: halt trading)
        assert ks.is_active() is True

    def test_get_state_returns_active_on_db_failure(self):
        """get_state returns is_active=True when DB is unreachable."""
        ks = KillSwitch()

        # Replace engine with broken one
        ks.engine = create_engine(
            "postgresql://invalid:invalid@localhost:1/nonexistent",
            pool_pre_ping=False,
            pool_size=1,
            connect_args={"connect_timeout": 1},
        )

        state = ks.get_state()
        assert state.is_active is True
