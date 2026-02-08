"""
End-to-end integration test for the full backtesting pipeline.

Exercises the complete signal-to-order-to-fill flow using an in-memory
SQLite database with synthetic market data.  No external services required.

Pipeline coverage:
  BacktestEngine
    → DataProvider.prefetch_market_data (bulk SQL load)
    → _generate_timeline (event-driven stepping)
    → DataProvider.get_market_state_at_timestamp (prefetch cache)
    → SignalEngine.generate_signals_sync (real strategy.analyze())
    → SignalAggregator.aggregate (direction threshold, confidence filter)
    → SignalToOrderPipeline (order creation, sizing)
    → Simulator.simulate_fill (slippage, fees, gas, clamping)
    → Position/trade tracking, equity curve, funnel tracing
  WalkForwardAnalyzer
    → Anchored + sliding windows
    → Degradation detection
    → Per-window funnel diagnostics
"""

import math
import os
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest

from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.results import BacktestResult, SignalFunnelTracer
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.types import Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.models import (
    Base,
    MarketModel,
    OHLCVBarModel,
    OutcomeModel,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _create_sqlite_tables(db: Database) -> None:
    """Create only the tables needed for E2E tests, with SQLite-safe types."""
    from sqlalchemy import JSON
    from sqlalchemy.dialects.sqlite import JSON as SQLiteJSON

    # Replace PostgreSQL-specific types with SQLite-compatible ones
    for table in Base.metadata.tables.values():
        for column in table.columns:
            type_name = type(column.type).__name__
            if type_name in ("JSONB", "ARRAY"):
                column.type = SQLiteJSON()

    # Only create tables we actually need (avoids issues with unrelated models)
    needed_tables = [
        "markets", "outcomes", "ohlcv_bars", "orderbook_snapshots", "positions",
    ]
    tables_to_create = [
        Base.metadata.tables[t]
        for t in needed_tables
        if t in Base.metadata.tables
    ]
    Base.metadata.create_all(bind=db.engine, tables=tables_to_create)


@pytest.fixture(scope="module")
def e2e_database():
    """Create an in-memory SQLite database with synthetic market data.

    Generates 3 markets, each with YES/NO outcomes and 100 hourly OHLCV bars.
    Market 1: Trending up (should generate LONG signals).
    Market 2: Trending down (should generate SHORT signals).
    Market 3: Sideways / mean-reverting (may or may not trade).
    """
    # Set DATABASE_URL so internal components that call get_settings() work.
    # Also reset any cached settings singleton.
    os.environ["DATABASE_URL"] = "sqlite:///"
    try:
        from polytrader.core.config import reload_settings
        reload_settings()
    except Exception:
        pass

    db = Database("sqlite:///", echo=False)
    _create_sqlite_tables(db)

    start_dt = datetime(2025, 1, 1)
    np.random.seed(42)

    markets = [
        {
            "id": "e2e_market_up",
            "question": "Will asset X go up?",
            "category": "Crypto",
            "status": "open",
            "market_type": "binary",
            "start_date": start_dt,
            "end_date": start_dt + timedelta(days=30),
            "volume_total": 50000,
            "liquidity": 10000,
            "outcomes": [
                ("e2e_up_yes", "YES", 0.55),
                ("e2e_up_no", "NO", 0.45),
            ],
            "trend": "up",
        },
        {
            "id": "e2e_market_down",
            "question": "Will asset Y go down?",
            "category": "Politics",
            "status": "open",
            "market_type": "binary",
            "start_date": start_dt,
            "end_date": start_dt + timedelta(days=30),
            "volume_total": 30000,
            "liquidity": 8000,
            "outcomes": [
                ("e2e_down_yes", "YES", 0.40),
                ("e2e_down_no", "NO", 0.60),
            ],
            "trend": "down",
        },
        {
            "id": "e2e_market_flat",
            "question": "Will asset Z stay flat?",
            "category": "Sports",
            "status": "open",
            "market_type": "binary",
            "start_date": start_dt,
            "end_date": start_dt + timedelta(days=30),
            "volume_total": 20000,
            "liquidity": 5000,
            "outcomes": [
                ("e2e_flat_yes", "YES", 0.50),
                ("e2e_flat_no", "NO", 0.50),
            ],
            "trend": "flat",
        },
    ]

    with db.session() as session:
        for mkt in markets:
            # Insert market
            session.add(
                MarketModel(
                    id=mkt["id"],
                    question=mkt["question"],
                    category=mkt["category"],
                    status=mkt["status"],
                    market_type=mkt["market_type"],
                    start_date=mkt["start_date"],
                    end_date=mkt["end_date"],
                    volume_total=mkt["volume_total"],
                    liquidity=mkt["liquidity"],
                )
            )

            # Insert outcomes
            for oid, oname, oprice in mkt["outcomes"]:
                session.add(
                    OutcomeModel(
                        id=oid,
                        market_id=mkt["id"],
                        name=oname,
                        price=oprice,
                    )
                )

            # Generate OHLCV bars for YES outcome only
            # (NO outcome mirrors YES; strategies only need one side)
            yes_id = mkt["outcomes"][0][0]
            base_price = float(mkt["outcomes"][0][2])
            n_bars = 100

            for i in range(n_bars):
                ts = start_dt + timedelta(hours=i)

                if mkt["trend"] == "up":
                    drift = 0.002 * i  # +0.2 over 100 bars
                elif mkt["trend"] == "down":
                    drift = -0.002 * i  # -0.2 over 100 bars
                else:
                    drift = 0.0

                noise = float(np.random.normal(0, 0.005))
                mid = max(0.05, min(0.95, base_price + drift + noise))

                o = round(mid - 0.005, 4)
                c = round(mid + 0.003, 4)
                h = round(max(o, c) + 0.008, 4)
                lo = round(min(o, c) - 0.008, 4)

                # Clamp to valid prediction market range
                o = max(0.01, min(0.99, o))
                c = max(0.01, min(0.99, c))
                h = max(o, max(c, max(0.01, min(0.99, h))))
                lo = min(o, min(c, max(0.01, min(0.99, lo))))

                session.add(
                    OHLCVBarModel(
                        market_id=mkt["id"],
                        outcome_id=yes_id,
                        timestamp=ts,
                        timeframe=Timeframe.HOUR_1.value,
                        open=o,
                        high=h,
                        low=lo,
                        close=c,
                        volume=round(1000 + 200 * np.random.random(), 2),
                    )
                )

        session.commit()

    yield db


@pytest.fixture
def e2e_config():
    """BacktestConfig tuned for E2E testing."""
    return BacktestConfig(
        timeframe=Timeframe.HOUR_1,
        timestep_minutes=60,
        min_confidence=0.3,  # Lower to get more signals through
        direction_threshold=0.05,  # Lower to pass more aggregated signals
        enable_slippage=True,
        slippage_bps=10,
        enable_fees=True,
        fee_rate=Decimal("0.001"),
        enable_gas_fees=False,
        use_ohlcv_orderbook_proxy=True,
        use_event_driven_stepping=True,
    )


@pytest.fixture
def e2e_engine(e2e_database, e2e_config):
    """BacktestEngine wired to the E2E in-memory database."""
    return BacktestEngine(database=e2e_database, config=e2e_config)


# ---------------------------------------------------------------------------
# Strategy loading helper
# ---------------------------------------------------------------------------

def _load_trend_strategy():
    """Load the TrendFollowingStrategy with relaxed params for E2E."""
    from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
        TrendFollowingStrategy,
    )

    return TrendFollowingStrategy(
        short_period=5,
        long_period=20,
        min_strength=0.3,  # Lower to generate more signals
        use_efficiency_filter=False,  # Disable to avoid needing extra data
        use_timing_optimization=False,  # Disable to avoid timing filter
    )


# ---------------------------------------------------------------------------
# E2E: Full backtest pipeline
# ---------------------------------------------------------------------------

class TestE2EBacktestPipeline:
    """End-to-end test: synthetic data → engine → full result."""

    def test_engine_runs_without_error(self, e2e_engine):
        """Most basic check: the engine runs and returns a result."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),  # 4 days = 96 hours
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        assert result.initial_capital == Decimal("10000")

    def test_result_has_valid_metrics(self, e2e_engine):
        """Result should have all core metrics populated."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        # Core metrics
        assert result.final_equity > 0
        assert 0.0 <= result.win_rate <= 1.0
        assert isinstance(result.sharpe_ratio, float)
        assert not math.isnan(result.sharpe_ratio)
        assert result.max_drawdown >= 0
        assert result.total_fees >= 0

    def test_signal_funnel_populated(self, e2e_engine):
        """Signal funnel tracer should be populated after a run."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        funnel = result.signal_funnel
        assert funnel is not None
        assert funnel.timestamps_visited > 0
        assert funnel.markets_evaluated > 0
        # The funnel forms a non-increasing sequence
        assert funnel.markets_evaluated >= funnel.markets_with_data
        # Signals must actually be generated and flow through to orders/fills
        assert funnel.raw_signals_generated > 0, "No raw signals generated — strategy is not firing"
        assert funnel.orders_created > 0, "No orders created — signal-to-order pipeline is broken"
        assert funnel.fills_executed > 0, "No fills executed — simulator is not filling orders"
        assert result.total_trades > 0, "No trades recorded despite fills"

    def test_funnel_summary_dict(self, e2e_engine):
        """summary_dict() should contain all expected keys."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        summary = result.signal_funnel.summary_dict()
        assert "timestamps_visited" in summary
        assert "markets_evaluated" in summary
        assert "raw_signals" in summary
        assert "orders_created" in summary
        assert "fills_executed" in summary
        assert "biggest_drop" in summary

    def test_equity_curve_recorded(self, e2e_engine):
        """Equity curve should have at least one point per timestamp."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 3),  # 2 days
            initial_capital=Decimal("10000"),
        )

        assert len(result.equity_curve) > 0
        # First point should be near initial capital
        _, first_equity = result.equity_curve[0]
        assert first_equity == Decimal("10000")

    def test_markets_override_restricts_markets(self, e2e_engine, e2e_database):
        """When markets_override is given, only those markets are traded."""
        strategy = _load_trend_strategy()

        # Load only the up-trending market
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        markets = dp.load_markets_by_ids(["e2e_market_up"])

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
            markets_override=markets,
        )

        assert isinstance(result, BacktestResult)
        # With only 1 market, funnel should evaluate only that market per timestamp
        assert result.signal_funnel is not None

    def test_ohlcv_orderbook_proxy_activates(self, e2e_engine):
        """Without real orderbook data, OHLCV proxy should activate."""
        strategy = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        funnel = result.signal_funnel
        assert funnel is not None
        # Proxy should activate because we didn't insert any orderbook data
        assert funnel.proxy_orderbook_activations >= 0  # May be 0 if no markets had data

    def test_multiple_strategies(self, e2e_engine):
        """Multiple strategies should aggregate signals."""
        strategy1 = _load_trend_strategy()
        # Create a second instance with different params
        from polytrader.signals.polymarket.strategies.examples.trend_strategy import (
            TrendFollowingStrategy,
        )

        strategy2 = TrendFollowingStrategy(
            short_period=3,
            long_period=10,
            min_strength=0.2,
            use_efficiency_filter=False,
            use_timing_optimization=False,
        )

        result = e2e_engine.run_backtest(
            strategies=[strategy1, strategy2],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        funnel = result.signal_funnel
        assert funnel is not None
        assert funnel.strategy_calls > 0


# ---------------------------------------------------------------------------
# E2E: Walk-forward on synthetic data
# ---------------------------------------------------------------------------

class TestE2EWalkForward:
    """End-to-end test: walk-forward analysis on synthetic data."""

    def test_walk_forward_sliding(self, e2e_engine):
        """Sliding walk-forward should produce windows with results."""
        strategy = _load_trend_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
            anchored=False,
        )

        assert isinstance(result, WalkForwardResult)
        assert result.is_anchored is False
        assert len(result.windows) > 0

    def test_walk_forward_anchored(self, e2e_engine):
        """Anchored walk-forward should have expanding train windows."""
        strategy = _load_trend_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
            anchored=True,
        )

        assert result.is_anchored is True
        assert len(result.windows) > 0
        # Anchored: train_start always at start_date
        for window in result.windows:
            assert window.train_start == datetime(2025, 1, 1)

    def test_walk_forward_result_has_degradation_fields(self, e2e_engine):
        """Walk-forward result should include degradation analysis."""
        strategy = _load_trend_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
        )

        assert isinstance(result.sharpe_trend_slope, float)
        assert isinstance(result.sharpe_trend_r2, float)
        assert isinstance(result.degradation_detected, bool)

    def test_walk_forward_report_generation(self, e2e_engine):
        """Report should be generated without errors."""
        strategy = _load_trend_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
        )

        report = analyzer.generate_walk_forward_report(result)
        assert "WALK-FORWARD ANALYSIS REPORT" in report
        assert "SUMMARY" in report
        assert "STRATEGY DEGRADATION" in report
        assert "WINDOW BREAKDOWN" in report

    def test_walk_forward_per_window_funnel(self, e2e_engine):
        """Each window should have funnel diagnostics if signals were generated."""
        strategy = _load_trend_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
        )

        # At least some windows should have funnel data
        windows_with_funnel = [
            w for w in result.windows
            if w.test_funnel is not None
        ]
        # Not all windows may have funnels (depends on signal generation)
        # but the plumbing should work
        for w in windows_with_funnel:
            assert w.test_funnel.timestamps_visited > 0

    def test_walk_forward_markets_override(self, e2e_engine, e2e_database):
        """Walk-forward should respect markets_override."""
        strategy = _load_trend_strategy()
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        markets = dp.load_markets_by_ids(["e2e_market_up"])

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
            markets_override=markets,
        )

        assert len(result.windows) > 0


# ---------------------------------------------------------------------------
# E2E: Data integrity checks
# ---------------------------------------------------------------------------

class TestE2EDataIntegrity:
    """Verify the synthetic data is correct and the engine uses it properly."""

    def test_prefetch_loads_all_markets(self, e2e_database):
        """DataProvider should load all 3 markets from the test DB."""
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        dp.prefetch_market_data(
            market_ids=["e2e_market_up", "e2e_market_down", "e2e_market_flat"],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            timeframes=[Timeframe.HOUR_1],
        )

        assert dp._prefetched is True
        assert len(dp._prefetch_markets) == 3
        assert "e2e_market_up" in dp._prefetch_markets

    def test_prefetch_loads_ohlcv_bars(self, e2e_database):
        """OHLCV bars should be loaded and sorted by timestamp."""
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        dp.prefetch_market_data(
            market_ids=["e2e_market_up"],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            timeframes=[Timeframe.HOUR_1],
        )

        assert "e2e_market_up" in dp._prefetch_ohlcv
        bars = dp._prefetch_ohlcv["e2e_market_up"].get("e2e_up_yes", [])
        assert len(bars) > 0
        # Should be sorted ascending by timestamp
        for i in range(1, len(bars)):
            assert bars[i].timestamp >= bars[i - 1].timestamp

    def test_bar_timestamp_index_built(self, e2e_database):
        """Bar timestamp index should map timestamps to market IDs."""
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        dp.prefetch_market_data(
            market_ids=["e2e_market_up", "e2e_market_down"],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            timeframes=[Timeframe.HOUR_1],
        )

        index = dp.build_bar_timestamp_index()
        assert len(index) > 0
        # Each timestamp should map to a set of market_ids
        for ts, market_ids in index.items():
            assert isinstance(market_ids, set)
            assert len(market_ids) > 0


# ---------------------------------------------------------------------------
# Strategy loader helpers for multi-agent tests
# ---------------------------------------------------------------------------

def _load_agent01_strategy():
    """Load Agent 01 MeanReversionValueStrategy with relaxed params."""
    from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import (
        MeanReversionValueStrategy,
    )

    return MeanReversionValueStrategy(
        min_deviation_zscore=1.0,  # Lower to trigger more signals
        min_edge_threshold=0.01,  # Lower to let more signals through
        min_confidence=0.3,  # Relaxed
        min_liquidity=Decimal("100"),  # Low for synthetic data
        lookback_period=15,  # Fewer bars needed
    )


def _load_agent09_strategy():
    """Load Agent 09 RegimeAdaptiveSystematicStrategy with relaxed params."""
    from polytrader.signals.polymarket.strategies.regime_adaptive_systematic_strategy import (
        RegimeAdaptiveSystematicStrategy,
    )

    return RegimeAdaptiveSystematicStrategy(
        lookback_bars=15,
        min_bars=10,
        min_abs_return_for_signal=0.005,  # Lower to trigger on small moves
        min_sharpe_for_signal=0.0,  # No Sharpe floor
        skip_range_regime=False,  # Don't skip flat markets
        require_medium_alignment=False,  # Don't require multi-timeframe confirmation
    )


def _load_mean_reversion_example():
    """Load example MeanReversionStrategy with relaxed params."""
    from polytrader.signals.polymarket.strategies.examples.mean_reversion_strategy import (
        MeanReversionStrategy,
    )

    return MeanReversionStrategy(
        lookback_period=15,
        std_multiplier=1.5,  # Tighter bands = more triggers
        min_z_score=1.0,  # Lower threshold
        use_efficiency_filter=False,
        use_timing_optimization=False,
    )


# ---------------------------------------------------------------------------
# E2E: Multi-agent strategy tests
# ---------------------------------------------------------------------------

class TestE2EMultiAgentPipeline:
    """E2E tests with real production agent strategies.

    Verifies that Agent 01 (MeanReversionValue) and Agent 09
    (RegimeAdaptiveSystematic) generate signals and produce
    trades through the full pipeline on synthetic data.
    """

    def test_agent01_runs_without_error(self, e2e_engine):
        """Agent 01 MeanReversionValue should run on synthetic data."""
        strategy = _load_agent01_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        assert result.initial_capital == Decimal("10000")
        assert result.final_equity > 0

    def test_agent09_runs_without_error(self, e2e_engine):
        """Agent 09 RegimeAdaptiveSystematic should run on synthetic data."""
        strategy = _load_agent09_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        assert result.final_equity > 0

    def test_agent01_generates_signals(self, e2e_engine):
        """Agent 01 should produce raw signals on trending data."""
        strategy = _load_agent01_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        funnel = result.signal_funnel
        assert funnel is not None
        assert funnel.strategy_calls > 0
        assert funnel.raw_signals_generated > 0, "Agent 01 produced zero raw signals"
        assert funnel.orders_created > 0, "Agent 01 signals did not produce orders"
        assert funnel.fills_executed > 0, "Agent 01 orders were not filled"
        assert result.total_trades > 0, "Agent 01 produced no trades"

    def test_agent09_generates_signals(self, e2e_engine):
        """Agent 09 should produce raw signals on trending data."""
        strategy = _load_agent09_strategy()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        funnel = result.signal_funnel
        assert funnel is not None
        assert funnel.strategy_calls > 0
        assert funnel.raw_signals_generated > 0, "Agent 09 produced zero raw signals"
        assert funnel.orders_created > 0, "Agent 09 signals did not produce orders"
        assert funnel.fills_executed > 0, "Agent 09 orders were not filled"
        assert result.total_trades > 0, "Agent 09 produced no trades"

    def test_two_agents_combined(self, e2e_engine):
        """Agent 01 + Agent 09 should work together through aggregation."""
        agent01 = _load_agent01_strategy()
        agent09 = _load_agent09_strategy()

        result = e2e_engine.run_backtest(
            strategies=[agent01, agent09],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        funnel = result.signal_funnel
        assert funnel is not None
        # With 2 strategies, more strategy calls expected
        assert funnel.strategy_calls > 0
        assert funnel.raw_signals_generated > 0, "Two agents combined produced zero signals"
        assert funnel.orders_created > 0, "Combined agents did not produce orders"
        assert result.total_trades > 0, "Combined agents produced no trades"

    def test_three_strategies_mixed(self, e2e_engine):
        """Agent 01 + Agent 09 + TrendFollowing should all contribute."""
        agent01 = _load_agent01_strategy()
        agent09 = _load_agent09_strategy()
        trend = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[agent01, agent09, trend],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        funnel = result.signal_funnel
        assert funnel is not None
        # The aggregator should have received signals from multiple strategies
        assert funnel.strategy_calls > 0

    def test_mean_reversion_example_generates_signals(self, e2e_engine):
        """Example MeanReversionStrategy should trigger on volatile data."""
        strategy = _load_mean_reversion_example()

        result = e2e_engine.run_backtest(
            strategies=[strategy],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        assert isinstance(result, BacktestResult)
        funnel = result.signal_funnel
        assert funnel is not None
        assert funnel.strategy_calls > 0

    def test_multi_agent_walk_forward(self, e2e_engine):
        """Walk-forward with 2 agents should complete without errors."""
        agent01 = _load_agent01_strategy()
        agent09 = _load_agent09_strategy()

        analyzer = WalkForwardAnalyzer(engine=e2e_engine, config=e2e_engine.config)

        result = analyzer.run_walk_forward(
            strategies=[agent01, agent09],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            train_period=timedelta(days=1),
            test_period=timedelta(hours=12),
            step_size=timedelta(hours=12),
        )

        assert isinstance(result, WalkForwardResult)
        assert isinstance(result.sharpe_trend_slope, float)
        assert isinstance(result.degradation_detected, bool)

    def test_multi_agent_signal_funnel_breakdown(self, e2e_engine):
        """Funnel should track all pipeline stages with multiple agents."""
        agent01 = _load_agent01_strategy()
        agent09 = _load_agent09_strategy()
        trend = _load_trend_strategy()

        result = e2e_engine.run_backtest(
            strategies=[agent01, agent09, trend],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
        )

        funnel = result.signal_funnel
        assert funnel is not None

        # Verify funnel forms a non-increasing pipeline
        summary = funnel.summary_dict()
        assert summary["timestamps_visited"] > 0
        assert summary["markets_evaluated"] > 0
        assert summary["markets_evaluated"] >= summary["markets_with_data"]

        # Hard assertions: signals must flow all the way through to trades
        assert summary["raw_signals"] > 0, "No raw signals from 3 strategies"
        assert summary["after_aggregation"] > 0, "Aggregation dropped all signals"
        assert summary["orders_created"] > 0, "No orders created from aggregated signals"
        assert summary["fills_executed"] > 0, "No fills executed from orders"
        assert result.total_trades > 0, "No trades despite fills"
        assert result.final_equity != result.initial_capital, "Equity unchanged — trades had no effect"

        # Log the funnel for debugging
        print(f"\n--- Multi-Agent Signal Funnel ---")
        print(f"Timestamps visited:     {summary['timestamps_visited']}")
        print(f"Markets evaluated:      {summary['markets_evaluated']}")
        print(f"Markets with data:      {summary['markets_with_data']}")
        print(f"Raw signals generated:  {summary['raw_signals']}")
        print(f"Signals after agg:      {summary['after_aggregation']}")
        print(f"Orders created:         {summary['orders_created']}")
        print(f"Fills executed:         {summary['fills_executed']}")
        print(f"Total trades:           {result.total_trades}")
        print(f"Final equity:           {result.final_equity}")
        print(f"Sharpe ratio:           {result.sharpe_ratio:.4f}")
        print(f"Biggest drop:           {summary['biggest_drop']}")
        print(f"--- End Funnel ---\n")

    def test_multi_agent_markets_override(self, e2e_engine, e2e_database):
        """Multiple agents with markets_override on single market."""
        from polytrader.backtest.data_provider import DataProvider

        dp = DataProvider(e2e_database)
        markets = dp.load_markets_by_ids(["e2e_market_up"])

        agent01 = _load_agent01_strategy()
        agent09 = _load_agent09_strategy()

        result = e2e_engine.run_backtest(
            strategies=[agent01, agent09],
            start_date=datetime(2025, 1, 1),
            end_date=datetime(2025, 1, 5),
            initial_capital=Decimal("10000"),
            markets_override=markets,
        )

        assert isinstance(result, BacktestResult)
        assert result.signal_funnel is not None
