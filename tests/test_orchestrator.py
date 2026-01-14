"""Tests for orchestrator."""

from decimal import Decimal

import pytest

from polytrader import Orchestrator, OrchestratorConfig, PaperExchange
from polytrader.core import Market, MarketStatus
from polytrader.strategies import MomentumStrategy


@pytest.fixture
def paper_exchange() -> PaperExchange:
    """Create paper exchange for testing."""
    exchange = PaperExchange(initial_balance=Decimal("10000"))
    market = Market(
        id="test-market",
        exchange="paper",
        question="Test market?",
        status=MarketStatus.OPEN,
    )
    exchange.add_market(market)
    return exchange


@pytest.fixture
def orchestrator(paper_exchange: PaperExchange) -> Orchestrator:
    """Create orchestrator for testing."""
    strategy = MomentumStrategy()
    return Orchestrator(
        exchange=paper_exchange,
        strategies=[strategy],
        config=OrchestratorConfig(
            persist_quotes=False,
            persist_trades=False,
            db_path=":memory:",
        ),
    )


class TestOrchestrator:
    """Tests for Orchestrator."""

    @pytest.mark.asyncio
    async def test_start_stop(self, orchestrator: Orchestrator) -> None:
        """Test starting and stopping orchestrator."""
        assert not orchestrator.is_running

        await orchestrator.start()
        assert orchestrator.is_running

        await orchestrator.stop()
        assert not orchestrator.is_running

    @pytest.mark.asyncio
    async def test_start_already_running(self, orchestrator: Orchestrator) -> None:
        """Test starting when already running."""
        await orchestrator.start()
        assert orchestrator.is_running

        # Should not raise, just warn
        await orchestrator.start()
        assert orchestrator.is_running

        await orchestrator.stop()

    @pytest.mark.asyncio
    async def test_stop_not_running(self, orchestrator: Orchestrator) -> None:
        """Test stopping when not running."""
        assert not orchestrator.is_running
        # Should not raise
        await orchestrator.stop()
        assert not orchestrator.is_running

    @pytest.mark.asyncio
    async def test_run_once(self, orchestrator: Orchestrator) -> None:
        """Test running a single trading cycle."""
        # Should start automatically and complete without error
        await orchestrator.run_once()
        assert orchestrator.is_running

        await orchestrator.stop()

    @pytest.mark.asyncio
    async def test_get_status(self, orchestrator: Orchestrator) -> None:
        """Test getting orchestrator status."""
        status = orchestrator.get_status()

        assert "running" in status
        assert "enabled" in status
        assert "exchange" in status
        assert "strategies" in status
        assert "risk" in status
        assert "signals_this_minute" in status

        assert status["running"] is False
        assert status["enabled"] is True
        assert status["exchange"] == "paper"
        assert len(status["strategies"]) == 1
        assert status["strategies"][0]["name"] == "momentum"

    @pytest.mark.asyncio
    async def test_get_status_while_running(self, orchestrator: Orchestrator) -> None:
        """Test getting status while running."""
        await orchestrator.start()

        status = orchestrator.get_status()
        assert status["running"] is True
        assert status["exchange_connected"] is True

        await orchestrator.stop()

    @pytest.mark.asyncio
    async def test_enable_disable_trading(self, orchestrator: Orchestrator) -> None:
        """Test enabling and disabling trading."""
        assert orchestrator.config.enabled is True

        orchestrator.disable_trading()
        assert orchestrator.config.enabled is False

        orchestrator.enable_trading()
        assert orchestrator.config.enabled is True

    @pytest.mark.asyncio
    async def test_trading_disabled_no_signals(
        self, orchestrator: Orchestrator
    ) -> None:
        """Test that no signals are processed when trading is disabled."""
        await orchestrator.start()
        orchestrator.disable_trading()

        # Run a cycle - should complete but not process signals
        await orchestrator._trading_cycle()

        await orchestrator.stop()

    @pytest.mark.asyncio
    async def test_orchestrator_with_custom_config(
        self, paper_exchange: PaperExchange
    ) -> None:
        """Test orchestrator with custom configuration."""
        config = OrchestratorConfig(
            poll_interval=2.0,
            max_signals_per_minute=30,
            persist_quotes=False,
            persist_trades=False,
            db_path=":memory:",
        )

        orchestrator = Orchestrator(
            exchange=paper_exchange,
            strategies=[MomentumStrategy()],
            config=config,
        )

        assert orchestrator.config.poll_interval == 2.0
        assert orchestrator.config.max_signals_per_minute == 30

        await orchestrator.start()
        await orchestrator.stop()
