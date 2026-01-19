"""
Persistence for backtest results.

Export and import backtest results to/from various formats.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional

import pandas as pd

from polytrader.backtest.results import BacktestResult, TradeRecord
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class BacktestResultSerializer:
    """Serializes and deserializes backtest results."""

    @staticmethod
    def export_result(
        result: BacktestResult,
        filepath: str,
        format: str = "json",
    ) -> None:
        """Export backtest result to file.

        Args:
            result: BacktestResult to export.
            filepath: Output file path.
            format: Export format ('json', 'csv', 'parquet').
        """
        path = Path(filepath)

        if format == "json":
            BacktestResultSerializer._export_json(result, path)
        elif format == "csv":
            BacktestResultSerializer._export_csv(result, path)
        elif format == "parquet":
            BacktestResultSerializer._export_parquet(result, path)
        else:
            raise ValueError(f"Unknown export format: {format}")

        logger.info("backtest_result_exported", filepath=str(path), format=format)

    @staticmethod
    def to_dict(result: BacktestResult) -> dict:
        """Convert BacktestResult to dictionary.

        Args:
            result: BacktestResult to convert.

        Returns:
            Dictionary representation of result.
        """
        return {
            "initial_capital": str(result.initial_capital),
            "final_equity": str(result.final_equity),
            "total_return": str(result.total_return),
            "total_return_pct": result.total_return_pct,
            "total_trades": result.total_trades,
            "winning_trades": result.winning_trades,
            "losing_trades": result.losing_trades,
            "win_rate": result.win_rate,
            "total_pnl": str(result.total_pnl),
            "realized_pnl": str(result.realized_pnl),
            "unrealized_pnl": str(result.unrealized_pnl),
            "total_fees": str(result.total_fees),
            "sharpe_ratio": result.sharpe_ratio,
            "sortino_ratio": result.sortino_ratio,
            "max_drawdown": str(result.max_drawdown),
            "max_drawdown_pct": result.max_drawdown_pct,
            "profit_factor": result.profit_factor,
            "average_win": str(result.average_win),
            "average_loss": str(result.average_loss),
            "calmar_ratio": result.calmar_ratio,
            "beta": result.beta,
            "alpha": result.alpha,
            "information_ratio": result.information_ratio,
            "var_95": str(result.var_95),
            "var_99": str(result.var_99),
            "cvar_95": str(result.cvar_95),
            "cvar_99": str(result.cvar_99),
            "skewness": result.skewness,
            "kurtosis": result.kurtosis,
            "ulcer_index": result.ulcer_index,
            "recovery_factor": result.recovery_factor,
            "resolutions_processed": result.resolutions_processed,
            "resolution_pnl": str(result.resolution_pnl),
            "start_date": result.start_date.isoformat(),
            "end_date": result.end_date.isoformat(),
            "strategies_tested": result.strategies_tested,
            "equity_curve": [
                {"timestamp": ts.isoformat(), "equity": str(eq)}
                for ts, eq in result.equity_curve
            ],
            "trades": [
                {
                    "trade_id": t.trade_id,
                    "market_id": t.market_id,
                    "outcome_id": t.outcome_id,
                    "entry_time": t.entry_time.isoformat(),
                    "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                    "entry_price": str(t.entry_price),
                    "exit_price": str(t.exit_price) if t.exit_price else None,
                    "quantity": str(t.quantity),
                    "side": t.side,
                    "pnl": str(t.pnl),
                    "fee": str(t.fee),
                    "is_winning": t.is_winning,
                    "strategy_name": t.strategy_name,
                }
                for t in result.trades
            ],
        }

    @staticmethod
    def _export_json(result: BacktestResult, path: Path) -> None:
        """Export to JSON format.

        Args:
            result: BacktestResult to export.
            path: Output file path.
        """
        data = BacktestResultSerializer.to_dict(result)

        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    @staticmethod
    def _export_csv(result: BacktestResult, path: Path) -> None:
        """Export to CSV format.

        Args:
            result: BacktestResult to export.
            path: Output file path.
        """
        # Export summary metrics
        summary_data = {
            "metric": [
                "initial_capital",
                "final_equity",
                "total_return",
                "total_return_pct",
                "total_trades",
                "win_rate",
                "sharpe_ratio",
                "sortino_ratio",
                "max_drawdown",
                "profit_factor",
            ],
            "value": [
                str(result.initial_capital),
                str(result.final_equity),
                str(result.total_return),
                result.total_return_pct,
                result.total_trades,
                result.win_rate,
                result.sharpe_ratio,
                result.sortino_ratio,
                str(result.max_drawdown),
                result.profit_factor,
            ],
        }
        summary_df = pd.DataFrame(summary_data)
        summary_df.to_csv(path.with_suffix(".summary.csv"), index=False)

        # Export equity curve
        equity_data = {
            "timestamp": [ts for ts, _ in result.equity_curve],
            "equity": [float(eq) for _, eq in result.equity_curve],
        }
        equity_df = pd.DataFrame(equity_data)
        equity_df.to_csv(path.with_suffix(".equity.csv"), index=False)

        # Export trades
        if result.trades:
            trades_data = {
                "trade_id": [t.trade_id for t in result.trades],
                "market_id": [t.market_id for t in result.trades],
                "outcome_id": [t.outcome_id for t in result.trades],
                "entry_time": [t.entry_time for t in result.trades],
                "exit_time": [t.exit_time for t in result.trades],
                "entry_price": [float(t.entry_price) for t in result.trades],
                "exit_price": [float(t.exit_price) if t.exit_price else None for t in result.trades],
                "quantity": [float(t.quantity) for t in result.trades],
                "side": [t.side for t in result.trades],
                "pnl": [float(t.pnl) for t in result.trades],
                "fee": [float(t.fee) for t in result.trades],
                "is_winning": [t.is_winning for t in result.trades],
            }
            trades_df = pd.DataFrame(trades_data)
            trades_df.to_csv(path.with_suffix(".trades.csv"), index=False)

    @staticmethod
    def _export_parquet(result: BacktestResult, path: Path) -> None:
        """Export to Parquet format.

        Args:
            result: BacktestResult to export.
            path: Output file path.
        """
        # Export equity curve
        equity_data = {
            "timestamp": [ts for ts, _ in result.equity_curve],
            "equity": [float(eq) for _, eq in result.equity_curve],
        }
        equity_df = pd.DataFrame(equity_data)
        equity_df.to_parquet(path.with_suffix(".equity.parquet"), index=False)

        # Export trades
        if result.trades:
            trades_data = {
                "trade_id": [t.trade_id for t in result.trades],
                "market_id": [t.market_id for t in result.trades],
                "outcome_id": [t.outcome_id for t in result.trades],
                "entry_time": [t.entry_time for t in result.trades],
                "exit_time": [t.exit_time for t in result.trades],
                "entry_price": [float(t.entry_price) for t in result.trades],
                "exit_price": [float(t.exit_price) if t.exit_price else None for t in result.trades],
                "quantity": [float(t.quantity) for t in result.trades],
                "side": [t.side for t in result.trades],
                "pnl": [float(t.pnl) for t in result.trades],
                "fee": [float(t.fee) for t in result.trades],
                "is_winning": [t.is_winning for t in result.trades],
            }
            trades_df = pd.DataFrame(trades_data)
            trades_df.to_parquet(path.with_suffix(".trades.parquet"), index=False)

    @staticmethod
    def import_result(filepath: str) -> BacktestResult:
        """Import backtest result from file.

        Args:
            filepath: Input file path.

        Returns:
            BacktestResult object.
        """
        path = Path(filepath)

        if path.suffix == ".json":
            return BacktestResultSerializer._import_json(path)
        else:
            raise ValueError(f"Unsupported import format: {path.suffix}")

    @staticmethod
    def _import_json(path: Path) -> BacktestResult:
        """Import from JSON format.

        Args:
            path: Input file path.

        Returns:
            BacktestResult object.
        """
        with open(path, "r") as f:
            data = json.load(f)

        # Reconstruct equity curve
        equity_curve = [
            (datetime.fromisoformat(item["timestamp"]), Decimal(item["equity"]))
            for item in data["equity_curve"]
        ]

        # Reconstruct trades
        trades = []
        for t_data in data.get("trades", []):
            trade = TradeRecord(
                trade_id=t_data["trade_id"],
                market_id=t_data["market_id"],
                outcome_id=t_data["outcome_id"],
                entry_time=datetime.fromisoformat(t_data["entry_time"]),
                exit_time=datetime.fromisoformat(t_data["exit_time"])
                if t_data.get("exit_time")
                else None,
                entry_price=Decimal(t_data["entry_price"]),
                exit_price=Decimal(t_data["exit_price"]) if t_data.get("exit_price") else None,
                quantity=Decimal(t_data["quantity"]),
                side=t_data["side"],
                pnl=Decimal(t_data["pnl"]),
                fee=Decimal(t_data["fee"]),
                is_winning=t_data["is_winning"],
                strategy_name=t_data.get("strategy_name"),
            )
            trades.append(trade)

        return BacktestResult(
            initial_capital=Decimal(data["initial_capital"]),
            final_equity=Decimal(data["final_equity"]),
            total_return=Decimal(data["total_return"]),
            total_return_pct=data["total_return_pct"],
            total_trades=data["total_trades"],
            winning_trades=data["winning_trades"],
            losing_trades=data["losing_trades"],
            win_rate=data["win_rate"],
            total_pnl=Decimal(data["total_pnl"]),
            realized_pnl=Decimal(data["realized_pnl"]),
            unrealized_pnl=Decimal(data["unrealized_pnl"]),
            total_fees=Decimal(data["total_fees"]),
            sharpe_ratio=data["sharpe_ratio"],
            sortino_ratio=data["sortino_ratio"],
            max_drawdown=Decimal(data["max_drawdown"]),
            max_drawdown_pct=data["max_drawdown_pct"],
            profit_factor=data["profit_factor"],
            average_win=Decimal(data["average_win"]),
            average_loss=Decimal(data["average_loss"]),
            calmar_ratio=data.get("calmar_ratio", 0.0),
            beta=data.get("beta", 0.0),
            alpha=data.get("alpha", 0.0),
            information_ratio=data.get("information_ratio", 0.0),
            var_95=Decimal(data.get("var_95", "0")),
            var_99=Decimal(data.get("var_99", "0")),
            cvar_95=Decimal(data.get("cvar_95", "0")),
            cvar_99=Decimal(data.get("cvar_99", "0")),
            skewness=data.get("skewness", 0.0),
            kurtosis=data.get("kurtosis", 0.0),
            ulcer_index=data.get("ulcer_index", 0.0),
            recovery_factor=data.get("recovery_factor", 0.0),
            resolutions_processed=data.get("resolutions_processed", 0),
            resolution_pnl=Decimal(data.get("resolution_pnl", "0")),
            equity_curve=equity_curve,
            trades=trades,
            start_date=datetime.fromisoformat(data["start_date"]),
            end_date=datetime.fromisoformat(data["end_date"]),
            strategies_tested=data.get("strategies_tested", []),
        )
