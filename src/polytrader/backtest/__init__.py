"""
Historical simulation and backtesting engine.

Provides comprehensive backtesting capabilities for Polymarket trading strategies.
"""

from polytrader.backtest.engine import BacktestEngine, BacktestConfig
from polytrader.backtest.data_provider import DataProvider
from polytrader.backtest.simulator import Simulator, FillResult, SlippageModel
from polytrader.backtest.results import (
    BacktestResult,
    ResultsCalculator,
    TradeRecord,
    PositionSnapshot,
)
from polytrader.backtest.reporting import (
    generate_report,
    generate_html_report,
    plot_equity_curve,
    plot_drawdown,
    plot_trade_distribution,
    # plot_rolling_metrics,  # Not yet implemented
    # plot_monte_carlo_fan,  # Not yet implemented
    # plot_parameter_sensitivity,  # Not yet implemented
    # plot_benchmark_comparison,  # Not yet implemented
)
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.backtest.monte_carlo import MonteCarloSimulator, MonteCarloResult
from polytrader.backtest.optimization import ParameterOptimizer, OptimizationResult
from polytrader.backtest.benchmark import BenchmarkComparator, BenchmarkResult, ComparisonResult
from polytrader.backtest.regime import RegimeAnalyzer, RegimeAnalysisResult
from polytrader.backtest.persistence import BacktestResultSerializer
from polytrader.backtest.parallel import (
    ParallelBacktestExecutor,
    ParallelWalkForward,
    ParallelMonteCarlo,
)
from polytrader.backtest.tail_risk import TailRiskAnalyzer, TailRiskMetrics
from polytrader.backtest.black_swan import (
    BlackSwanSimulator,
    BlackSwanTestResult,
    BlackSwanEvent,
    BlackSwanEventType,
)
from polytrader.backtest.clv_tracker import CLVTracker, CLVMetrics
from polytrader.backtest.cli import BacktestCLI
from polytrader.backtest.comparison import StrategyComparison, compare_strategies
from polytrader.backtest.batch import BatchBacktestRunner, BatchBacktestConfig, BatchBacktestResult
from polytrader.backtest.bias_detection import BiasDetector, BiasDetectionResult
from polytrader.backtest.filter_tracking import MarketFilterTracker, FilterStats
from polytrader.backtest.agent_performance_tracker import (
    AgentPerformanceTracker,
    AgentPerformanceMetrics,
    AgentComparison,
)
from polytrader.backtest.agent_risk_assessor import AgentRiskAssessor, AgentRiskProfile

__all__ = [
    "BacktestEngine",
    "BacktestConfig",
    "DataProvider",
    "Simulator",
    "FillResult",
    "SlippageModel",
    "BacktestResult",
    "ResultsCalculator",
    "TradeRecord",
    "PositionSnapshot",
    "generate_report",
    "generate_html_report",
    "plot_equity_curve",
    "plot_drawdown",
    "plot_trade_distribution",
    # "plot_rolling_metrics",  # Not yet implemented
    # "plot_monte_carlo_fan",  # Not yet implemented
    # "plot_parameter_sensitivity",  # Not yet implemented
    # "plot_benchmark_comparison",  # Not yet implemented
    "WalkForwardAnalyzer",
    "WalkForwardResult",
    "MonteCarloSimulator",
    "MonteCarloResult",
    "ParameterOptimizer",
    "OptimizationResult",
    "BenchmarkComparator",
    "BenchmarkResult",
    "ComparisonResult",
    "RegimeAnalyzer",
    "RegimeAnalysisResult",
    "BacktestResultSerializer",
    "ParallelBacktestExecutor",
    "ParallelWalkForward",
    "ParallelMonteCarlo",
    "TailRiskAnalyzer",
    "TailRiskMetrics",
    "BlackSwanSimulator",
    "BlackSwanTestResult",
    "BlackSwanEvent",
    "BlackSwanEventType",
    "CLVTracker",
    "CLVMetrics",
    "BacktestCLI",
    "StrategyComparison",
    "compare_strategies",
    "BatchBacktestRunner",
    "BatchBacktestConfig",
    "BatchBacktestResult",
    "BiasDetector",
    "BiasDetectionResult",
    "MarketFilterTracker",
    "FilterStats",
    "AgentPerformanceTracker",
    "AgentPerformanceMetrics",
    "AgentComparison",
    "AgentRiskAssessor",
    "AgentRiskProfile",
]
