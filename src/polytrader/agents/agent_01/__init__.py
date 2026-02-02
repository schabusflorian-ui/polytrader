"""
Agent 01: Value Hunter - Backtesting and Learning Framework

This module provides comprehensive backtesting, optimization, and learning
capabilities for value-based trading strategies.
"""

from polytrader.agents.agent_01.baseline_assessment import run_baseline_assessment
from polytrader.agents.agent_01.category_analysis import run_category_analysis
from polytrader.agents.agent_01.database_recorder import DatabaseRecorder
from polytrader.agents.agent_01.execution_analysis import run_execution_analysis
from polytrader.agents.agent_01.learning_manager import LearningManager
from polytrader.agents.agent_01.parameter_optimization import (
    get_parameter_spaces,
    run_parameter_optimization,
)
from polytrader.agents.agent_01.regime_analysis import run_regime_analysis
from polytrader.agents.agent_01.report_generator import ReportGenerator
from polytrader.agents.agent_01.statistical_tools import (
    bootstrap_confidence_intervals,
    calculate_ic,
    calculate_overfitting_score,
    multiple_comparison_correction,
)
from polytrader.agents.agent_01.data_adapter import SparseDataAdapter
from polytrader.agents.agent_01.strategy_filters import (
    get_timedecay_ready_markets,
    get_clearwin_ready_markets,
    get_strategy_ready_markets,
    get_strategy_readiness_summary,
)

__all__ = [
    "LearningManager",
    "DatabaseRecorder",
    "ReportGenerator",
    "SparseDataAdapter",
    "run_baseline_assessment",
    "run_parameter_optimization",
    "run_category_analysis",
    "run_regime_analysis",
    "run_execution_analysis",
    "get_parameter_spaces",
    "bootstrap_confidence_intervals",
    "multiple_comparison_correction",
    "calculate_overfitting_score",
    "calculate_ic",
    "get_timedecay_ready_markets",
    "get_clearwin_ready_markets",
    "get_strategy_ready_markets",
    "get_strategy_readiness_summary",
]
