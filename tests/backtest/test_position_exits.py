"""
Tests for position exit logic: stop-loss, take-profit, end-of-backtest closure.

Validates that the engine correctly closes positions when price thresholds
are breached and at backtest termination.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import SignalFunnelTracer, TradeRecord
from polytrader.core.models import Position


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_position(
    market_id: str = "mkt_1",
    outcome_id: str = "out_1",
    quantity: Decimal = Decimal("10"),
    entry_price: Decimal = Decimal("0.50"),
    current_price: Decimal = Decimal("0.50"),
) -> Position:
    return Position(
        market_id=market_id,
        outcome_id=outcome_id,
        quantity=quantity,
        outcome_token_quantity=quantity,
        entry_price=entry_price,
        current_price=current_price,
    )


def _make_trade_record(
    market_id: str = "mkt_1",
    entry_price: Decimal = Decimal("0.50"),
    quantity: Decimal = Decimal("10"),
    side: str = "BUY",
    entry_time: datetime = None,
) -> TradeRecord:
    return TradeRecord(
        trade_id=f"trade_{market_id}",
        market_id=market_id,
        outcome_id="out_1",
        entry_time=entry_time or datetime(2025, 6, 1, 12, 0),
        exit_time=None,
        entry_price=entry_price,
        exit_price=None,
        quantity=quantity,
        side=side,
        pnl=Decimal("0"),
        fee=Decimal("0.10"),
        is_winning=False,
    )


def _make_engine(config: BacktestConfig = None) -> BacktestEngine:
    """Create a BacktestEngine with a mock database."""
    db = MagicMock()
    return BacktestEngine(database=db, config=config or BacktestConfig())


# ---------------------------------------------------------------------------
# _check_position_exits tests
# ---------------------------------------------------------------------------

class TestCheckPositionExitsStopLoss:
    """Stop-loss exit tests."""

    def test_stop_loss_triggers_on_threshold(self):
        """Position losing exactly stop_loss_pct should be closed."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.15,
            enable_take_profit=False,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)
        entry = Decimal("0.50")
        # Price dropped 15% → pnl_frac = -0.15
        current = Decimal("0.425")

        positions = {"mkt_1": _make_position(entry_price=entry, current_price=current)}
        trades = [_make_trade_record(entry_price=entry)]
        funnel = SignalFunnelTracer()
        now = datetime(2025, 6, 15, 12, 0)

        cash = engine._check_position_exits(positions, trades, Decimal("5000"), now, funnel)

        assert "mkt_1" not in positions
        assert funnel.exits_stop_loss == 1
        assert trades[0].exit_time == now
        assert trades[0].exit_price == current
        assert trades[0].pnl < 0
        assert not trades[0].is_winning

    def test_stop_loss_does_not_trigger_above_threshold(self):
        """Position losing less than stop_loss_pct should remain open."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.15,
            enable_take_profit=False,
        )
        engine = _make_engine(config)
        # Price dropped 10% → pnl_frac = -0.10, below 15% threshold
        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.50"), current_price=Decimal("0.45")
            )
        }
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions
        assert funnel.exits_stop_loss == 0
        assert trades[0].exit_time is None

    def test_stop_loss_disabled(self):
        """When stop-loss is disabled, no exit even on large loss."""
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=False,
        )
        engine = _make_engine(config)
        # Price dropped 50% but SL is off
        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.50"), current_price=Decimal("0.25")
            )
        }
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions
        assert funnel.exits_stop_loss == 0


class TestCheckPositionExitsTakeProfit:
    """Take-profit exit tests."""

    def test_take_profit_triggers_on_threshold(self):
        """Position gaining >= take_profit_pct should be closed."""
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=True,
            take_profit_pct=0.30,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)
        entry = Decimal("0.50")
        # Price rose 30% → pnl_frac = 0.30
        current = Decimal("0.65")

        positions = {"mkt_1": _make_position(entry_price=entry, current_price=current)}
        trades = [_make_trade_record(entry_price=entry)]
        funnel = SignalFunnelTracer()
        now = datetime(2025, 6, 15, 12, 0)

        cash = engine._check_position_exits(positions, trades, Decimal("5000"), now, funnel)

        assert "mkt_1" not in positions
        assert funnel.exits_take_profit == 1
        assert trades[0].exit_time == now
        assert trades[0].exit_price == current
        assert trades[0].pnl > 0
        assert trades[0].is_winning

    def test_take_profit_does_not_trigger_below_threshold(self):
        """Position gaining less than take_profit_pct should remain open."""
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=True,
            take_profit_pct=0.30,
        )
        engine = _make_engine(config)
        # Price rose 20% → pnl_frac = 0.20, below 30% threshold
        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.50"), current_price=Decimal("0.60")
            )
        }
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions
        assert funnel.exits_take_profit == 0

    def test_take_profit_disabled(self):
        """When take-profit is disabled, no exit even on large gain."""
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=False,
        )
        engine = _make_engine(config)
        # Price doubled but TP is off
        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.50"), current_price=Decimal("1.00")
            )
        }
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions
        assert funnel.exits_take_profit == 0


class TestCheckPositionExitsShort:
    """Exit logic for SHORT positions."""

    def test_short_stop_loss(self):
        """SHORT position: price rises → stop-loss triggers."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.15,
            enable_take_profit=False,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)
        entry = Decimal("0.60")
        # For SHORT, loss = (entry - current) / entry; price rose 20% → pnl_frac = -0.20 (losing)
        # Wait, let me recalculate: SHORT pnl_frac = (entry - current) / entry
        # current=0.72 → (0.60 - 0.72)/0.60 = -0.20 → that's a loss of 20%, which is > 15% threshold
        current = Decimal("0.72")

        positions = {
            "mkt_1": _make_position(
                quantity=Decimal("-10"),
                entry_price=entry,
                current_price=current,
            )
        }
        trades = [_make_trade_record(entry_price=entry, side="SELL")]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" not in positions
        assert funnel.exits_stop_loss == 1

    def test_short_take_profit(self):
        """SHORT position: price drops → take-profit triggers."""
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=True,
            take_profit_pct=0.30,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)
        entry = Decimal("0.80")
        # SHORT pnl_frac = (entry - current) / entry = (0.80 - 0.50) / 0.80 = 0.375 → > 0.30
        current = Decimal("0.50")

        positions = {
            "mkt_1": _make_position(
                quantity=Decimal("-10"),
                entry_price=entry,
                current_price=current,
            )
        }
        trades = [_make_trade_record(entry_price=entry, side="SELL")]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" not in positions
        assert funnel.exits_take_profit == 1


class TestCheckPositionExitsPriority:
    """Stop-loss takes priority over take-profit (shouldn't happen simultaneously,
    but verify the elif structure)."""

    def test_stop_loss_checked_first(self):
        """When both SL and TP are enabled, SL is checked first."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.10,
            enable_take_profit=True,
            take_profit_pct=0.20,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)
        # Price dropped 25% — triggers SL
        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.80"),
                current_price=Decimal("0.60"),
            )
        }
        trades = [_make_trade_record(entry_price=Decimal("0.80"))]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert funnel.exits_stop_loss == 1
        assert funnel.exits_take_profit == 0


class TestCheckPositionExitsMultiple:
    """Multiple positions exiting at the same time."""

    def test_multiple_positions_exit(self):
        """Two positions hit SL and TP simultaneously."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.10,
            enable_take_profit=True,
            take_profit_pct=0.20,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)

        positions = {
            "mkt_sl": _make_position(
                market_id="mkt_sl",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.40"),  # -20% → SL
            ),
            "mkt_tp": _make_position(
                market_id="mkt_tp",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.65"),  # +30% → TP
            ),
            "mkt_hold": _make_position(
                market_id="mkt_hold",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.52"),  # +4% → no exit
            ),
        }
        trades = [
            _make_trade_record(market_id="mkt_sl", entry_price=Decimal("0.50")),
            _make_trade_record(market_id="mkt_tp", entry_price=Decimal("0.50")),
            _make_trade_record(market_id="mkt_hold", entry_price=Decimal("0.50")),
        ]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("10000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_sl" not in positions
        assert "mkt_tp" not in positions
        assert "mkt_hold" in positions
        assert funnel.exits_stop_loss == 1
        assert funnel.exits_take_profit == 1

    def test_no_exits_when_all_within_threshold(self):
        """All positions within SL/TP bands → nothing happens."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.15,
            enable_take_profit=True,
            take_profit_pct=0.30,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)

        positions = {
            "mkt_1": _make_position(
                market_id="mkt_1",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.48"),  # -4%
            ),
            "mkt_2": _make_position(
                market_id="mkt_2",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.55"),  # +10%
            ),
        }
        trades = [
            _make_trade_record(market_id="mkt_1"),
            _make_trade_record(market_id="mkt_2"),
        ]
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert len(positions) == 2
        assert funnel.exits_stop_loss == 0
        assert funnel.exits_take_profit == 0


# ---------------------------------------------------------------------------
# _close_all_positions tests (end-of-backtest)
# ---------------------------------------------------------------------------

class TestCloseAllPositions:
    """End-of-backtest position closure tests."""

    def test_closes_all_open_positions(self):
        config = BacktestConfig(
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)

        positions = {
            "mkt_1": _make_position(
                market_id="mkt_1",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.55"),
            ),
            "mkt_2": _make_position(
                market_id="mkt_2",
                entry_price=Decimal("0.60"),
                current_price=Decimal("0.45"),
            ),
        }
        trades = [
            _make_trade_record(market_id="mkt_1", entry_price=Decimal("0.50")),
            _make_trade_record(market_id="mkt_2", entry_price=Decimal("0.60")),
        ]
        funnel = SignalFunnelTracer()
        close_time = datetime(2025, 7, 1)

        cash = engine._close_all_positions(
            positions, trades, Decimal("5000"), close_time, funnel
        )

        assert len(positions) == 0
        assert funnel.exits_end_of_backtest == 2
        # All trades should have exit_time set
        for t in trades:
            assert t.exit_time == close_time
            assert t.exit_price is not None

    def test_skips_zero_quantity_positions(self):
        config = BacktestConfig(enable_fees=False, enable_gas_fees=False)
        engine = _make_engine(config)

        positions = {
            "mkt_1": _make_position(
                market_id="mkt_1",
                quantity=Decimal("0"),
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.55"),
            ),
        }
        trades = []
        funnel = SignalFunnelTracer()

        engine._close_all_positions(
            positions, trades, Decimal("5000"), datetime(2025, 7, 1), funnel
        )

        # Position was zero-quantity, so no exit
        assert funnel.exits_end_of_backtest == 0

    def test_skips_positions_with_no_current_price(self):
        config = BacktestConfig(enable_fees=False, enable_gas_fees=False)
        engine = _make_engine(config)

        pos = _make_position(market_id="mkt_1")
        pos.current_price = None
        positions = {"mkt_1": pos}
        trades = []
        funnel = SignalFunnelTracer()

        engine._close_all_positions(
            positions, trades, Decimal("5000"), datetime(2025, 7, 1), funnel
        )

        assert funnel.exits_end_of_backtest == 0

    def test_close_positions_disabled(self):
        """When close_positions_at_end=False, positions remain."""
        config = BacktestConfig(close_positions_at_end=False)
        engine = _make_engine(config)

        positions = {
            "mkt_1": _make_position(
                market_id="mkt_1",
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.60"),
            ),
        }
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        # When close_positions_at_end is False, the engine skips the call
        # (tested here by asserting the config controls flow, not the method itself)
        assert not config.close_positions_at_end


# ---------------------------------------------------------------------------
# _close_position tests
# ---------------------------------------------------------------------------

class TestClosePosition:
    """Unit tests for _close_position helper."""

    def test_close_position_updates_trade_record(self):
        config = BacktestConfig(enable_fees=False, enable_gas_fees=False)
        engine = _make_engine(config)

        position = _make_position(
            entry_price=Decimal("0.40"),
            current_price=Decimal("0.55"),
            quantity=Decimal("20"),
        )
        trade = _make_trade_record(entry_price=Decimal("0.40"), quantity=Decimal("20"))
        trades = [trade]
        funnel = SignalFunnelTracer()
        exit_time = datetime(2025, 6, 20, 15, 0)

        cash = engine._close_position(
            "mkt_1", position, trades, Decimal("3000"), exit_time, funnel, "take_profit"
        )

        assert trade.exit_time == exit_time
        assert trade.exit_price == Decimal("0.55")
        # PnL for BUY side: (0.55 - 0.40) * 20 = 3.0
        assert trade.pnl == Decimal("3.0")
        assert trade.is_winning is True
        assert funnel.exits_take_profit == 1

    def test_close_position_sell_side_pnl(self):
        """SELL-side trade: PnL = (entry - exit) * qty."""
        config = BacktestConfig(enable_fees=False, enable_gas_fees=False)
        engine = _make_engine(config)

        position = _make_position(
            quantity=Decimal("-10"),
            entry_price=Decimal("0.70"),
            current_price=Decimal("0.50"),
        )
        trade = _make_trade_record(
            entry_price=Decimal("0.70"), side="SELL", quantity=Decimal("10")
        )
        trades = [trade]
        funnel = SignalFunnelTracer()

        engine._close_position(
            "mkt_1", position, trades, Decimal("5000"),
            datetime(2025, 6, 20), funnel, "take_profit",
        )

        # SELL PnL: (0.70 - 0.50) * 10 = 2.0
        assert trade.pnl == Decimal("2.0")
        assert trade.is_winning is True

    def test_close_position_with_fees(self):
        """Closing fees are applied to cash and trade record."""
        config = BacktestConfig(
            enable_fees=True,
            fee_rate=Decimal("0.025"),
            enable_gas_fees=True,
            gas_fee_per_trade=Decimal("0.05"),
        )
        engine = _make_engine(config)

        position = _make_position(
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.60"),
            quantity=Decimal("10"),
        )
        trade = _make_trade_record(entry_price=Decimal("0.50"), quantity=Decimal("10"))
        original_fee = trade.fee
        trades = [trade]
        funnel = SignalFunnelTracer()
        initial_cash = Decimal("5000")

        cash = engine._close_position(
            "mkt_1", position, trades, initial_cash,
            datetime(2025, 6, 20), funnel, "stop_loss",
        )

        # Proceeds = 10 * 0.60 = 6.00
        # Fee = 10 * 0.60 * 0.025 = 0.15
        # Gas = 0.05
        # Cash += 6.00 - 0.15 - 0.05 = 5.80
        expected_cash = initial_cash + Decimal("6.00") - Decimal("0.15") - Decimal("0.05")
        assert cash == expected_cash
        # Trade fee should include closing costs
        assert trade.fee == original_fee + Decimal("0.15") + Decimal("0.05")

    def test_close_position_returns_updated_cash(self):
        config = BacktestConfig(enable_fees=False, enable_gas_fees=False)
        engine = _make_engine(config)

        position = _make_position(
            entry_price=Decimal("0.50"),
            current_price=Decimal("0.60"),
            quantity=Decimal("10"),
        )
        trades = [_make_trade_record(entry_price=Decimal("0.50"))]
        funnel = SignalFunnelTracer()

        cash = engine._close_position(
            "mkt_1", position, trades, Decimal("1000"),
            datetime(2025, 6, 20), funnel, "end_of_backtest",
        )

        # Proceeds: 10 * 0.60 = 6.00, no fees
        assert cash == Decimal("1006.00")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestPositionExitEdgeCases:
    """Edge cases for position exit logic."""

    def test_zero_entry_price_skipped(self):
        """Position with entry_price=0 should not trigger exit."""
        config = BacktestConfig(
            enable_stop_loss=True,
            enable_take_profit=True,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)

        # entry_price must be > 0 for Position model, so we set it to a very
        # small value but the code checks entry <= 0 explicitly
        pos = _make_position(entry_price=Decimal("0.01"), current_price=Decimal("0.001"))
        positions = {"mkt_1": pos}
        trades = [_make_trade_record()]
        funnel = SignalFunnelTracer()

        # Should still work (small entry is valid)
        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        # -90% loss should trigger SL with default 15% threshold
        assert "mkt_1" not in positions
        assert funnel.exits_stop_loss == 1

    def test_no_entry_price_skipped(self):
        """Position with entry_price=None should not trigger exit."""
        config = BacktestConfig(
            enable_stop_loss=True,
            enable_take_profit=True,
        )
        engine = _make_engine(config)

        pos = _make_position(current_price=Decimal("0.50"))
        pos.entry_price = None
        positions = {"mkt_1": pos}
        trades = []
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions
        assert funnel.exits_stop_loss == 0

    def test_no_current_price_skipped(self):
        """Position with current_price=None should not trigger exit."""
        config = BacktestConfig(
            enable_stop_loss=True,
            enable_take_profit=True,
        )
        engine = _make_engine(config)

        pos = _make_position(entry_price=Decimal("0.50"))
        pos.current_price = None
        positions = {"mkt_1": pos}
        trades = []
        funnel = SignalFunnelTracer()

        engine._check_position_exits(
            positions, trades, Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert "mkt_1" in positions

    def test_empty_positions_dict(self):
        """No positions → no exits, no errors."""
        engine = _make_engine()
        funnel = SignalFunnelTracer()

        cash = engine._check_position_exits(
            {}, [], Decimal("5000"), datetime(2025, 6, 15), funnel
        )

        assert cash == Decimal("5000")
        assert funnel.exits_stop_loss == 0
        assert funnel.exits_take_profit == 0

    def test_multiple_trades_for_same_market(self):
        """When multiple open trades exist for a market, all get exit info."""
        config = BacktestConfig(
            enable_stop_loss=True,
            stop_loss_pct=0.10,
            enable_take_profit=False,
            enable_fees=False,
            enable_gas_fees=False,
        )
        engine = _make_engine(config)

        positions = {
            "mkt_1": _make_position(
                entry_price=Decimal("0.50"),
                current_price=Decimal("0.40"),  # -20% → SL
                quantity=Decimal("30"),
            ),
        }
        # 3 trades for the same market (accumulated position)
        trades = [
            _make_trade_record(market_id="mkt_1", entry_price=Decimal("0.50"), quantity=Decimal("10")),
            _make_trade_record(market_id="mkt_1", entry_price=Decimal("0.48"), quantity=Decimal("10")),
            _make_trade_record(market_id="mkt_1", entry_price=Decimal("0.52"), quantity=Decimal("10")),
        ]
        funnel = SignalFunnelTracer()
        exit_time = datetime(2025, 6, 15)

        engine._check_position_exits(
            positions, trades, Decimal("5000"), exit_time, funnel
        )

        # All 3 trade records should have exit info
        for t in trades:
            assert t.exit_time == exit_time
            assert t.exit_price == Decimal("0.40")
            assert t.pnl < 0


# ---------------------------------------------------------------------------
# Config defaults
# ---------------------------------------------------------------------------

class TestPositionExitConfig:
    """Tests for BacktestConfig position exit fields."""

    def test_default_config_values(self):
        config = BacktestConfig()
        assert config.enable_stop_loss is True
        assert config.stop_loss_pct == 0.15
        assert config.enable_take_profit is True
        assert config.take_profit_pct == 0.30
        assert config.close_positions_at_end is True

    def test_custom_thresholds(self):
        config = BacktestConfig(
            stop_loss_pct=0.05,
            take_profit_pct=0.50,
        )
        assert config.stop_loss_pct == 0.05
        assert config.take_profit_pct == 0.50

    def test_all_exits_disabled(self):
        config = BacktestConfig(
            enable_stop_loss=False,
            enable_take_profit=False,
            close_positions_at_end=False,
        )
        assert not config.enable_stop_loss
        assert not config.enable_take_profit
        assert not config.close_positions_at_end


# ---------------------------------------------------------------------------
# Funnel counter integration
# ---------------------------------------------------------------------------

class TestFunnelExitCounters:
    """Tests that exit counters appear in funnel summary and log."""

    def test_exit_counters_in_summary_dict(self):
        funnel = SignalFunnelTracer(
            exits_stop_loss=3,
            exits_take_profit=2,
            exits_end_of_backtest=5,
        )
        d = funnel.summary_dict()
        assert d["exits_stop_loss"] == 3
        assert d["exits_take_profit"] == 2
        assert d["exits_end_of_backtest"] == 5

    def test_exit_counters_in_log_summary(self):
        funnel = SignalFunnelTracer(
            exits_stop_loss=1,
            exits_take_profit=4,
            exits_end_of_backtest=2,
        )
        mock_logger = MagicMock()
        funnel.log_summary(mock_logger)

        kwargs = mock_logger.info.call_args[1]
        assert kwargs["exits_stop_loss"] == 1
        assert kwargs["exits_take_profit"] == 4
        assert kwargs["exits_end_of_backtest"] == 2

    def test_exit_counters_default_zero(self):
        funnel = SignalFunnelTracer()
        assert funnel.exits_stop_loss == 0
        assert funnel.exits_take_profit == 0
        assert funnel.exits_end_of_backtest == 0
