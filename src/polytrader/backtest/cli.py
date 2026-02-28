"""
CLI utilities for backtesting.

Provides command-line interface for running backtests, viewing results,
and managing backtest configurations.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

import yaml

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.persistence import BacktestResultSerializer
from polytrader.backtest.reporting import generate_html_report
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.auto_register import auto_register_strategies, get_default_registry

logger = get_logger(__name__)


class BacktestCLI:
    """CLI handler for backtest operations."""

    def __init__(self, database=None):
        """Initialize CLI handler.

        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        # Auto-register all strategies for CLI/batch execution
        self.registry = get_default_registry()
        self.serializer = BacktestResultSerializer()

    def run_backtest(
        self,
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        config_path: Optional[str] = None,
    ) -> str:
        """Run a backtest.

        Args:
            strategy_name: Name of strategy to test.
            start_date: Backtest start date.
            end_date: Backtest end date.
            initial_capital: Initial capital.
            config_path: Path to YAML/JSON config file (optional).

        Returns:
            Result ID (UUID string).

        Raises:
            ValueError: If strategy not found or config invalid.
        """
        # Load config if provided
        config = self._load_config(config_path) if config_path else BacktestConfig()

        # Get strategy from registry
        try:
            # Strategy config is separate from backtest config
            strategy_config = {}  # Can be extended to support strategy-specific config
            strategy = self.registry.create_instance(strategy_name, config=strategy_config)
        except Exception as e:
            raise ValueError(f"Strategy '{strategy_name}' not found or cannot be instantiated: {e}")

        # Run backtest
        logger.info(
            "cli_backtest_started",
            strategy=strategy_name,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        engine = BacktestEngine(database=self.database, config=config)
        result = engine.run_backtest(
            strategies=[strategy],
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
        )

        # Generate result ID
        result_id = str(uuid.uuid4())

        # Save result
        self._save_result(result_id, result, strategy_name, start_date, end_date)

        # Generate HTML report
        report_path = self._generate_report(result_id, result)
        logger.info(
            "cli_backtest_completed",
            result_id=result_id,
            report_path=str(report_path),
            total_return=float(result.total_return_pct),
        )

        print(f"\n✓ Backtest completed!")
        print(f"  Result ID: {result_id}")
        print(f"  Total Return: {result.total_return_pct:.2f}%")
        print(f"  Sharpe Ratio: {result.sharpe_ratio:.2f}")
        print(f"  Max Drawdown: {result.max_drawdown_pct:.2f}%")
        print(f"  Report: {report_path}")

        return result_id

    def list_strategies(self) -> list[str]:
        """List all available strategies.

        Returns:
            List of strategy names.
        """
        return self.registry.list_all()
    
    def get_strategy_info(self, strategy_name: str) -> dict | None:
        """Get strategy information including metadata, version, and parameters.

        Args:
            strategy_name: Strategy name.

        Returns:
            Dictionary with strategy info or None if not found.
        """
        return self.registry.get_strategy_info(strategy_name)
    
    def get_all_strategies(self) -> list[dict]:
        """Get all registered strategies with full metadata.

        Returns:
            List of strategy info dictionaries.
        """
        strategies = self.registry.get_all_strategies()
        return [
            {
                "name": s.name,
                "version": s.version,
                "description": s.description,
                "tags": s.tags,
                "parameters": s.get_parameters(),
            }
            for s in strategies
        ]

    def view_result(self, result_id: str) -> dict:
        """View a backtest result.

        Args:
            result_id: Result ID.

        Returns:
            Result data as dictionary.

        Raises:
            FileNotFoundError: If result not found.
        """
        result_path = self._get_result_path(result_id)
        if not result_path.exists():
            raise FileNotFoundError(f"Result '{result_id}' not found")

        with open(result_path) as f:
            return json.load(f)

    def export_result(
        self,
        result_id: str,
        output_path: str,
        format: str = "json",
    ) -> None:
        """Export a backtest result.

        Args:
            result_id: Result ID.
            output_path: Output file path.
            format: Export format ('json', 'csv', 'html').

        Raises:
            FileNotFoundError: If result not found.
            ValueError: If format is invalid.
        """
        result_data = self.view_result(result_id)
        result = self.serializer.import_result(self._get_result_path(result_id).as_posix())

        if format == "html":
            generate_html_report(result, output_path)
        else:
            self.serializer.export_result(result, output_path, format)

        logger.info("cli_result_exported", result_id=result_id, output_path=output_path, format=format)

    def compare_results(self, result_ids: list[str]) -> "StrategyComparison":
        """Compare multiple backtest results.

        Args:
            result_ids: List of result IDs to compare.

        Returns:
            StrategyComparison object.

        Raises:
            FileNotFoundError: If any result not found.
        """
        results = []
        for result_id in result_ids:
            result_path = self._get_result_path(result_id)
            if not result_path.exists():
                raise FileNotFoundError(f"Result '{result_id}' not found")
            result = self.serializer.import_result(result_path.as_posix())
            results.append(result)

        comparison = compare_strategies(results)
        return comparison

    def _load_config(self, config_path: str) -> BacktestConfig:
        """Load backtest configuration from file.

        Args:
            config_path: Path to config file.

        Returns:
            BacktestConfig object.

        Raises:
            ValueError: If config is invalid.
        """
        path = Path(config_path)
        if not path.exists():
            raise ValueError(f"Config file not found: {config_path}")

        with open(path) as f:
            if path.suffix in [".yaml", ".yml"]:
                data = yaml.safe_load(f)
            elif path.suffix == ".json":
                data = json.load(f)
            else:
                raise ValueError(f"Unsupported config format: {path.suffix}")

        # Build config
        config = BacktestConfig(
            slippage_bps=data.get("slippage_bps", 10),
            fee_rate=Decimal(str(data.get("fee_rate", 0.025))),
            gas_fee_per_trade=Decimal(str(data.get("gas_fee_per_trade", 0.05))),
            risk_free_rate=data.get("risk_free_rate", 0.02),
            timestep_minutes=data.get("timestep_minutes", 1),
            enable_slippage=data.get("enable_slippage", True),
            enable_fees=data.get("enable_fees", True),
            enable_gas_fees=data.get("enable_gas_fees", True),
            min_liquidity=Decimal(str(data.get("min_liquidity", 100))),
        )

        # Load Kelly config if present
        if "kelly_config" in data:
            kelly_data = data["kelly_config"]
            config.kelly_config = KellyConfig(
                fractional_kelly=Decimal(str(kelly_data.get("fractional_kelly", 0.25))),
                max_position_size=Decimal(str(kelly_data.get("max_position_size", 0.1))),
                min_position_size=Decimal(str(kelly_data.get("min_position_size", 0.01))),
            )

        return config

    def _save_result(
        self,
        result_id: str,
        result: "BacktestResult",
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
    ) -> None:
        """Save backtest result to file.

        Args:
            result_id: Unique result ID.
            result: BacktestResult object.
            strategy_name: Strategy name.
            start_date: Start date.
            end_date: End date.
        """
        results_dir = Path.home() / ".polytrader" / "backtest_results"
        results_dir.mkdir(parents=True, exist_ok=True)

        result_path = results_dir / f"{result_id}.json"

        # Serialize result
        result_data = self.serializer.to_dict(result)
        result_data["result_id"] = result_id
        result_data["strategy_name"] = strategy_name
        result_data["start_date"] = start_date.isoformat()
        result_data["end_date"] = end_date.isoformat()
        result_data["created_at"] = datetime.now(timezone.utc).isoformat()

        with open(result_path, "w") as f:
            json.dump(result_data, f, indent=2, default=str)

        logger.info("cli_result_saved", result_id=result_id, path=str(result_path))

    def _generate_report(self, result_id: str, result: "BacktestResult") -> Path:
        """Generate HTML report for result.

        Args:
            result_id: Result ID.
            result: BacktestResult object.

        Returns:
            Path to generated report.
        """
        reports_dir = Path.home() / ".polytrader" / "backtest_reports"
        reports_dir.mkdir(parents=True, exist_ok=True)

        report_path = reports_dir / f"{result_id}.html"
        generate_html_report(result, str(report_path))

        return report_path

    def _get_result_path(self, result_id: str) -> Path:
        """Get path to result file.

        Args:
            result_id: Result ID.

        Returns:
            Path to result file.
        """
        results_dir = Path.home() / ".polytrader" / "backtest_results"
        return results_dir / f"{result_id}.json"
