"""Tests for CLI commands."""

import pytest
from click.testing import CliRunner

from polytrader.cli import main


@pytest.fixture
def runner() -> CliRunner:
    """Create CLI runner."""
    return CliRunner()


class TestCLI:
    """Tests for CLI commands."""

    def test_version(self, runner: CliRunner) -> None:
        """Test version option."""
        result = runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert "0.1.0" in result.output

    def test_help(self, runner: CliRunner) -> None:
        """Test help option."""
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "PolyTrader" in result.output
        assert "paper" in result.output
        assert "backtest" in result.output
        assert "status" in result.output

    def test_status(self, runner: CliRunner) -> None:
        """Test status command."""
        result = runner.invoke(main, ["status"])
        assert result.exit_code == 0
        assert "PolyTrader Status" in result.output
        assert "Version:" in result.output
        assert "0.1.0" in result.output

    def test_status_json(self, runner: CliRunner) -> None:
        """Test status command with JSON output."""
        result = runner.invoke(main, ["status", "--json"])
        assert result.exit_code == 0
        assert '"version": "0.1.0"' in result.output
        assert '"exchanges"' in result.output

    def test_paper_help(self, runner: CliRunner) -> None:
        """Test paper command help."""
        result = runner.invoke(main, ["paper", "--help"])
        assert result.exit_code == 0
        assert "--config" in result.output
        assert "--balance" in result.output
        assert "--strategy" in result.output

    def test_backtest_help(self, runner: CliRunner) -> None:
        """Test backtest command help."""
        result = runner.invoke(main, ["backtest", "--help"])
        assert result.exit_code == 0
        assert "--strategy" in result.output
        assert "--balance" in result.output
        assert "--data" in result.output
        assert "--db" in result.output
        assert "--market-id" in result.output

    def test_data_help(self, runner: CliRunner) -> None:
        """Test data command help."""
        result = runner.invoke(main, ["data", "--help"])
        assert result.exit_code == 0
        assert "--generate" in result.output
        assert "--input" in result.output
        assert "--market-id" in result.output
        assert "--output" in result.output

    def test_live_help(self, runner: CliRunner) -> None:
        """Test live command help."""
        result = runner.invoke(main, ["live", "--help"])
        assert result.exit_code == 0
        assert "--api-key" in result.output
        assert "--api-secret" in result.output
        assert "--passphrase" in result.output

    def test_live_requires_credentials(self, runner: CliRunner) -> None:
        """Test that live command requires credentials."""
        result = runner.invoke(main, ["live"])
        assert result.exit_code == 1
        assert "API credentials required" in result.output

    def test_data_requires_generate_or_input(self, runner: CliRunner) -> None:
        """Test that data command requires --generate or --input."""
        result = runner.invoke(main, ["data", "--market-id", "test"])
        assert result.exit_code == 1
        assert "Either --generate or --input is required" in result.output

    def test_data_generate(self, runner: CliRunner) -> None:
        """Test data generation."""
        with runner.isolated_filesystem():
            result = runner.invoke(
                main,
                ["data", "--generate", "--market-id", "test-market", "--days", "5", "--output", "test.db"],
            )
            assert result.exit_code == 0
            assert "Generating" in result.output
            assert "Saved" in result.output

    def test_backtest_with_generated_data(self, runner: CliRunner) -> None:
        """Test backtest with generated sample data."""
        result = runner.invoke(
            main,
            ["backtest", "--strategy", "momentum", "--balance", "1000", "--days", "7"],
        )
        assert result.exit_code == 0
        assert "BACKTEST RESULTS" in result.output
        assert "Initial:" in result.output
        assert "Final:" in result.output

    def test_backtest_invalid_strategy(self, runner: CliRunner) -> None:
        """Test backtest with invalid strategy."""
        result = runner.invoke(
            main,
            ["backtest", "--strategy", "invalid_strategy"],
        )
        assert result.exit_code == 1
        assert "Unknown strategy" in result.output

    def test_backtest_mean_reversion(self, runner: CliRunner) -> None:
        """Test backtest with mean reversion strategy."""
        result = runner.invoke(
            main,
            ["backtest", "--strategy", "mean_reversion", "--days", "7"],
        )
        assert result.exit_code == 0
        assert "BACKTEST RESULTS" in result.output
