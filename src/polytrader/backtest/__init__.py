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
from polytrader.backtest.universe_screener import (
    UniverseScreener,
    UniverseScreeningReport,
    MarketScreeningResult,
    ScreeningConfig,
    ScreeningTier,
)
from polytrader.backtest.affinity_matrix import (
    AffinityMatrix,
    AffinityEntry,
    AffinityQuery,
)
from polytrader.backtest.campaign_runner import (
    CampaignRunner,
    CampaignConfig,
    CampaignReport,
    StageResult,
)
from polytrader.backtest.bias_detection import BiasDetector, BiasDetectionResult
from polytrader.backtest.filter_tracking import MarketFilterTracker, FilterStats
from polytrader.backtest.agent_performance_tracker import (
    AgentPerformanceTracker,
    AgentPerformanceMetrics,
    AgentComparison,
)
from polytrader.backtest.agent_risk_assessor import AgentRiskAssessor, AgentRiskProfile

# Factor analysis components
from polytrader.backtest.factor_ic_analyzer import (
    FactorICAnalyzer,
    FactorICReport,
    FactorICResult,
    FactorDecayReport,
    FactorDecayResult,
    DecayFitDiagnostics,
    CategoryICReport,
    CategoryICResult,
    RegimeICReport,
    RegimeICResult,
    FactorTurnoverReport,
    FactorTurnoverResult,
)
from polytrader.backtest.factor_interaction_analyzer import (
    FactorInteractionAnalyzer,
    FactorInteractionReport,
    FactorInteraction,
    CompositeICResult,
)
from polytrader.backtest.alpha_decomposition import (
    AlphaDecomposer,
    AlphaDecomposition,
    AlphaDecompositionReport,
    FactorBeta,
)
from polytrader.backtest.factor_discovery import (
    FactorDiscovery,
    FactorDiscoveryReport,
    FactorDiscoveryResult,
)

# Data quality validation
from polytrader.backtest.data_validator import (
    DataValidator,
    DataQualityReport,
    MarketDataQuality,
)
from polytrader.backtest.ohlcv_preprocessor import (
    fill_ohlcv_gaps,
    should_fill_gaps,
)

# New HF-grade infrastructure components
from polytrader.backtest.stratified_sampler import (
    StratifiedSampler,
    StratificationReport,
    TemporalReport,
    calculate_minimum_sample_size,
)
from polytrader.backtest.bootstrap_analyzer import (
    BootstrapAnalyzer,
    BootstrapResult,
    BootstrapComparison,
)
from polytrader.backtest.multiple_comparison import (
    MultipleComparisonCorrector,
    CorrectionResult,
    PermutationTestResult,
    RealityCheckResult,
)
from polytrader.backtest.nested_cv import (
    NestedCrossValidator,
    NestedCVResult,
    PurgedKFoldCV,
    PurgedKFoldResult,
    CVFold,
    WalkForwardFold,
)
from polytrader.backtest.signal_decay_tracker import (
    SignalDecayTracker,
    DecayMetrics,
    ICTimeSeries,
    SignalHealthReport,
)
from polytrader.backtest.tca import (
    TransactionCostAnalyzer,
    TCAReport,
    TradeExecutionCost,
    ShortfallDecomposition,
)
from polytrader.backtest.capacity_analyzer import (
    CapacityAnalyzer,
    CapacityMetrics,
    CapacityReport,
    MarketImpactCurve,
)
from polytrader.backtest.antifragility import (
    AntifragilityTester,
    AntifragilityMetrics,
    PayoffAsymmetry,
    StressTestResult,
)
from polytrader.backtest.alpha_decomposition import (
    AlphaDecomposer,
    AlphaDecomposition,
    AlphaDecompositionReport,
    FactorBeta,
)

# False negative tracking for strategy research
from polytrader.backtest.false_negative_tracker import (
    FalseNegativeTracker,
    FalseNegativeAnalysis,
    RejectionRecord,
)

# Strategy research pipeline
from polytrader.backtest.research_runner import (
    StrategyResearchRunner,
    StrategyResearchResult,
    ResearchConfig,
    CategoryConfig,
    RegimeConfig,
    export_research_config,
    export_research_summary,
)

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
    # Data quality validation
    "DataValidator",
    "DataQualityReport",
    "MarketDataQuality",
    "fill_ohlcv_gaps",
    "should_fill_gaps",
    # New HF-grade infrastructure
    "StratifiedSampler",
    "StratificationReport",
    "TemporalReport",
    "calculate_minimum_sample_size",
    "BootstrapAnalyzer",
    "BootstrapResult",
    "BootstrapComparison",
    "MultipleComparisonCorrector",
    "CorrectionResult",
    "PermutationTestResult",
    "RealityCheckResult",
    "NestedCrossValidator",
    "NestedCVResult",
    "PurgedKFoldCV",
    "PurgedKFoldResult",
    "CVFold",
    "WalkForwardFold",
    "SignalDecayTracker",
    "DecayMetrics",
    "ICTimeSeries",
    "SignalHealthReport",
    "TransactionCostAnalyzer",
    "TCAReport",
    "TradeExecutionCost",
    "ShortfallDecomposition",
    "CapacityAnalyzer",
    "CapacityMetrics",
    "CapacityReport",
    "MarketImpactCurve",
    "AntifragilityTester",
    "AntifragilityMetrics",
    "PayoffAsymmetry",
    "StressTestResult",
    "AlphaDecomposer",
    "AlphaDecomposition",
    "AlphaDecompositionReport",
    "FactorBeta",
    # Kelly optimization
    "KellyBacktestOptimizer",
    "BaseFractionOptimizationResult",
    "CalibrationAlphaOptimizationResult",
    "RegimeKellyOptimizationResult",
    "CorrelationAnalysisResult",
    "ProbabilityCalibrationValidator",
    "CalibrationReport",
    "BinCalibrationResult",
    "EdgeEstimationAccuracyTracker",
    "EdgeAccuracyReport",
    "BiasAnalysis",
    "HistoricalBetLoader",
    "HistoricalBet",
    "KellyReportGenerator",
    # Factor analysis
    "FactorICAnalyzer",
    "FactorICReport",
    "FactorICResult",
    "FactorDecayReport",
    "FactorDecayResult",
    "DecayFitDiagnostics",
    "CategoryICReport",
    "CategoryICResult",
    "RegimeICReport",
    "RegimeICResult",
    "FactorTurnoverReport",
    "FactorTurnoverResult",
    "FactorInteractionAnalyzer",
    "FactorInteractionReport",
    "FactorInteraction",
    "CompositeICResult",
    "AlphaDecomposer",
    "AlphaDecomposition",
    "AlphaDecompositionReport",
    "FactorBeta",
    "FactorDiscovery",
    "FactorDiscoveryReport",
    "FactorDiscoveryResult",
    # Universe screening & campaign
    "UniverseScreener",
    "UniverseScreeningReport",
    "MarketScreeningResult",
    "ScreeningConfig",
    "ScreeningTier",
    "AffinityMatrix",
    "AffinityEntry",
    "AffinityQuery",
    "CampaignRunner",
    "CampaignConfig",
    "CampaignReport",
    "StageResult",
    # False negative tracking
    "FalseNegativeTracker",
    "FalseNegativeAnalysis",
    "RejectionRecord",
    # Strategy research pipeline
    "StrategyResearchRunner",
    "StrategyResearchResult",
    "ResearchConfig",
    "CategoryConfig",
    "RegimeConfig",
    "export_research_config",
    "export_research_summary",
]
