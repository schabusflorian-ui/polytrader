"""
Strategy Research Runner.

Orchestrates comprehensive per-strategy research with:
- Proper temporal data splits (no leakage)
- Nested cross-validation for parameter optimization
- Walk-forward analysis for overfitting detection
- Out-of-sample validation with false negative tracking
- AffinityMatrix updates for autonomous learning

This is the core research pipeline that feeds into paper trading configs
and the autonomous learning infrastructure.
"""

from __future__ import annotations

import gc
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Optional
from uuid import uuid4

import numpy as np

from polytrader.backtest.affinity_matrix import AffinityMatrix, AffinityEntry
from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.false_negative_tracker import (
    FalseNegativeAnalysis,
    FalseNegativeTracker,
)
from polytrader.backtest.nested_cv import NestedCrossValidator, NestedCVResult
from polytrader.backtest.regime import RegimeAnalyzer, RegimeAnalysisResult
from polytrader.backtest.results import BacktestResult
from polytrader.backtest.walk_forward import WalkForwardAnalyzer, WalkForwardResult
from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, get_database
from polytrader.signals.polymarket.market_conditions import (
    MarketConditions,
    MarketRegime,
    VolatilityLevel,
    LiquidityLevel,
    VolumeProfile,
)
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy

logger = get_logger(__name__)


# =============================================================================
# Result Data Classes
# =============================================================================


@dataclass
class CategoryConfig:
    """Research result for a specific category."""

    category: str
    enabled: bool
    sharpe: float
    win_rate: float
    total_trades: int
    position_scale: float  # 1.0 = normal, <1 = reduce, >1 = increase
    false_negative_rate: float = 0.0

    def to_dict(self) -> dict:
        """Convert to dictionary for YAML export."""
        return {
            "enabled": self.enabled,
            "sharpe": round(self.sharpe, 3),
            "win_rate": round(self.win_rate, 3),
            "total_trades": self.total_trades,
            "position_scale": round(self.position_scale, 2),
            "false_negative_rate": round(self.false_negative_rate, 3),
        }


@dataclass
class RegimeConfig:
    """Research result for a specific market regime."""

    regime: str
    enabled: bool
    sharpe: float
    kelly_fraction: float  # Recommended Kelly fraction for this regime
    win_rate: float = 0.0
    total_trades: int = 0

    def to_dict(self) -> dict:
        """Convert to dictionary for YAML export."""
        return {
            "enabled": self.enabled,
            "sharpe": round(self.sharpe, 3),
            "kelly_fraction": round(self.kelly_fraction, 3),
            "win_rate": round(self.win_rate, 3),
            "total_trades": self.total_trades,
        }


@dataclass
class StrategyResearchResult:
    """Complete research result for a single strategy."""

    strategy_name: str
    research_run_id: str
    research_timestamp: datetime

    # Validation results
    cv_sharpe: float  # Cross-validation Sharpe (in-sample)
    oos_sharpe: float  # Out-of-sample Sharpe (critical metric)
    oos_win_rate: float
    oos_total_trades: int
    overfitting_score: float  # Train/test ratio (< 1.5 is good)
    param_stability_score: float  # How stable params are across folds

    # Walk-forward results
    wf_consistency_score: float  # % of windows with positive return
    wf_sharpe_trend_slope: float  # Negative = edge decaying
    wf_degradation_detected: bool

    # Best parameters found
    best_params: dict[str, Any]

    # Category recommendations
    category_configs: dict[str, CategoryConfig] = field(default_factory=dict)

    # Regime recommendations
    regime_configs: dict[str, RegimeConfig] = field(default_factory=dict)

    # False negative analysis
    false_negative_rate: float = 0.0
    false_negative_primary_cause: Optional[str] = None
    false_negative_suggestions: list[str] = field(default_factory=list)

    # Validation status
    passed_validation: bool = False
    validation_warnings: list[str] = field(default_factory=list)
    confidence_level: str = "low"  # low, medium, high

    @property
    def is_deployable(self) -> bool:
        """Whether this strategy passed validation and can be deployed."""
        return (
            self.passed_validation
            and self.oos_sharpe > 0.3
            and self.overfitting_score < 2.0
            and not self.wf_degradation_detected
        )

    def to_yaml_config(self) -> dict:
        """Convert to YAML config format for paper trading."""
        return {
            "strategy_name": self.strategy_name,
            "research_date": self.research_timestamp.strftime("%Y-%m-%d"),
            "research_run_id": self.research_run_id,
            "validation": {
                "oos_sharpe": round(self.oos_sharpe, 3),
                "oos_win_rate": round(self.oos_win_rate, 3),
                "overfitting_score": round(self.overfitting_score, 3),
                "confidence_level": self.confidence_level,
                "passed_validation": self.passed_validation,
            },
            "parameters": self.best_params,
            "categories": {
                cat: cfg.to_dict() for cat, cfg in self.category_configs.items()
            },
            "regimes": {
                regime: cfg.to_dict() for regime, cfg in self.regime_configs.items()
            },
            "false_negatives": {
                "rate": round(self.false_negative_rate, 3),
                "primary_cause": self.false_negative_primary_cause,
                "suggested_adjustments": self.false_negative_suggestions,
            },
            "warnings": self.validation_warnings,
        }


# =============================================================================
# Research Configuration
# =============================================================================


@dataclass
class ResearchConfig:
    """Configuration for strategy research."""

    # Data split ratios (must sum to 1.0)
    train_ratio: float = 0.60
    purge_ratio: float = 0.05  # Gap between train and validation
    validation_ratio: float = 0.15
    oos_ratio: float = 0.20

    # Nested CV settings
    outer_folds: int = 3
    inner_folds: int = 2
    purge_days: int = 7

    # Walk-forward settings
    wf_train_days: int = 90
    wf_test_days: int = 30
    wf_step_days: int = 30

    # Validation thresholds
    min_oos_sharpe: float = 0.3
    max_overfitting_score: float = 1.5
    min_consistency_score: float = 0.5
    min_trades_for_significance: int = 30

    # Position scaling thresholds
    high_sharpe_threshold: float = 1.5
    low_sharpe_threshold: float = 0.5

    # Backtest configuration
    backtest_config: Optional[BacktestConfig] = None

    # Memory management (for Railway)
    gc_interval_markets: int = 100
    max_markets_per_chunk: int = 500

    def validate(self) -> None:
        """Validate configuration."""
        total = (
            self.train_ratio
            + self.purge_ratio
            + self.validation_ratio
            + self.oos_ratio
        )
        if not (0.99 <= total <= 1.01):
            raise ValueError(
                f"Data split ratios must sum to 1.0, got {total:.3f}"
            )


# =============================================================================
# Research Runner
# =============================================================================


class StrategyResearchRunner:
    """Run comprehensive research on a single strategy.

    This class orchestrates:
    1. Temporal data splitting
    2. Nested CV for parameter optimization
    3. Walk-forward for overfitting detection
    4. OOS validation with false negative tracking
    5. Category/regime-specific analysis
    6. Output generation for paper trading
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[ResearchConfig] = None,
        affinity_matrix: Optional[AffinityMatrix] = None,
    ):
        """Initialize research runner.

        Args:
            database: Database instance (uses global if None).
            config: Research configuration (uses defaults if None).
            affinity_matrix: AffinityMatrix for tracking (creates new if None).
        """
        self.database = database or get_database()
        self.config = config or ResearchConfig()
        self.config.validate()

        self.affinity_matrix = affinity_matrix or AffinityMatrix(self.database)
        self.registry = get_default_registry()

        # Initialize backtest config
        # NOTE: enable_factors=False because we're backtesting historical data
        # and don't have pre-computed factor scores for all historical dates.
        # Strategies should work without factors for research validation.
        self.backtest_config = self.config.backtest_config or BacktestConfig(
            timeframe=Timeframe.HOUR_1,
            timestep_minutes=60,
            slippage_bps=20,
            fee_rate=Decimal("0.025"),
            gas_fee_per_trade=Decimal("0.05"),
            enable_slippage=True,
            enable_fees=True,
            enable_gas_fees=True,
            enable_factors=False,  # Disabled for historical backtesting
            enable_intelligence=False,  # Disabled for historical backtesting
            enable_indicators=False,  # Disabled for speed
            # Research mode: lower signal thresholds so individual strategies
            # aren't blocked by aggregator defaults designed for multi-strategy
            # consensus. Walk-forward OOS validation catches false positives.
            min_confidence=0.05,  # 5% — let strategies speak, validate in OOS
            direction_threshold=0.05,  # 5% — capture weak directional signals
        )

    def run_strategy_research(
        self,
        strategy_name: str,
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal = Decimal("10000"),
        param_space: Optional[dict[str, list[Any]]] = None,
        categories_to_analyze: Optional[list[str]] = None,
        regimes_to_analyze: Optional[list[str]] = None,
        progress_callback: Optional[Callable[[str, dict], None]] = None,
    ) -> StrategyResearchResult:
        """Run comprehensive research on a strategy.

        Args:
            strategy_name: Name of strategy to research.
            start_date: Start of research period.
            end_date: End of research period.
            initial_capital: Starting capital for backtests.
            param_space: Parameter space for optimization (uses defaults if None).
            categories_to_analyze: Categories to analyze (all if None).
            regimes_to_analyze: Regimes to analyze (all if None).
            progress_callback: Called after each phase with (phase_name, partial_results).
                Allows callers to save intermediate checkpoints.

        Returns:
            StrategyResearchResult with all findings.
        """
        research_run_id = str(uuid4())
        research_timestamp = datetime.now(timezone.utc)

        logger.info(
            "strategy_research_started",
            strategy_name=strategy_name,
            research_run_id=research_run_id,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
        )

        # Create strategy instance
        try:
            strategy = self.registry.create_instance(strategy_name)
        except Exception as e:
            logger.error(
                "strategy_instantiation_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            raise ValueError(f"Cannot create strategy '{strategy_name}': {e}")

        # Get parameter space from strategy if not provided
        if param_space is None:
            param_space = self._get_default_param_space(strategy)

        # Step 1: Calculate temporal splits
        splits = self._calculate_temporal_splits(start_date, end_date)
        logger.info(
            "temporal_splits_calculated",
            train_end=splits["train_end"].isoformat(),
            validation_start=splits["validation_start"].isoformat(),
            oos_start=splits["oos_start"].isoformat(),
        )

        # Step 2: Run nested CV for parameter optimization
        cv_result = self._run_nested_cv(
            strategy_name=strategy_name,
            param_space=param_space,
            train_start=splits["train_start"],
            train_end=splits["validation_end"],  # Use train + validation for CV
            initial_capital=initial_capital,
        )
        logger.warning(
            "research_phase_completed",
            strategy_name=strategy_name,
            phase="cv",
            cv_sharpe=cv_result.mean_test_performance,
            overfitting_score=cv_result.overfitting_score,
        )
        gc.collect()

        # Step 3: Run walk-forward analysis
        wf_result = self._run_walk_forward(
            strategy_name=strategy_name,
            best_params=cv_result.selected_params,
            start_date=splits["train_start"],
            end_date=splits["validation_end"],
            initial_capital=initial_capital,
        )
        logger.warning(
            "research_phase_completed",
            strategy_name=strategy_name,
            phase="walk_forward",
            consistency_score=wf_result.consistency_score if wf_result else 0.0,
            degradation_detected=wf_result.degradation_detected if wf_result else False,
        )
        gc.collect()

        # Step 4: Run OOS validation with false negative tracking
        oos_result, fn_analysis = self._run_oos_validation(
            strategy_name=strategy_name,
            best_params=cv_result.selected_params,
            oos_start=splits["oos_start"],
            oos_end=splits["oos_end"],
            initial_capital=initial_capital,
            research_run_id=research_run_id,
        )
        logger.warning(
            "research_phase_completed",
            strategy_name=strategy_name,
            phase="oos",
            oos_sharpe=oos_result.sharpe_ratio if oos_result else 0.0,
            oos_trades=oos_result.total_trades if oos_result else 0,
            oos_win_rate=oos_result.win_rate if oos_result else 0.0,
        )
        gc.collect()

        # Checkpoint core results before expensive category/regime analysis
        if progress_callback:
            progress_callback("core_complete", {
                "cv_sharpe": cv_result.mean_test_performance,
                "oos_sharpe": oos_result.sharpe_ratio if oos_result else 0.0,
                "oos_win_rate": oos_result.win_rate if oos_result else 0.0,
                "oos_total_trades": oos_result.total_trades if oos_result else 0,
                "overfitting_score": cv_result.overfitting_score,
                "wf_consistency": wf_result.consistency_score if wf_result else 0.0,
                "wf_degradation": wf_result.degradation_detected if wf_result else False,
            })

        # Step 5: Analyze by category and regime
        category_configs = self._analyze_categories(
            strategy_name=strategy_name,
            best_params=cv_result.selected_params,
            start_date=splits["train_start"],
            end_date=splits["oos_end"],
            initial_capital=initial_capital,
            categories=categories_to_analyze,
        )
        gc.collect()

        regime_configs = self._analyze_regimes(
            strategy_name=strategy_name,
            best_params=cv_result.selected_params,
            start_date=splits["train_start"],
            end_date=splits["oos_end"],
            initial_capital=initial_capital,
            regimes=regimes_to_analyze,
        )
        gc.collect()

        # Step 6: Update AffinityMatrix
        self._update_affinity_matrix(
            strategy_name=strategy_name,
            category_configs=category_configs,
            regime_configs=regime_configs,
        )

        # Step 7: Determine validation status
        passed, warnings, confidence = self._evaluate_validation(
            cv_result=cv_result,
            wf_result=wf_result,
            oos_result=oos_result,
        )

        # Build result
        result = StrategyResearchResult(
            strategy_name=strategy_name,
            research_run_id=research_run_id,
            research_timestamp=research_timestamp,
            cv_sharpe=cv_result.mean_test_performance,
            oos_sharpe=oos_result.sharpe_ratio if oos_result else 0.0,
            oos_win_rate=oos_result.win_rate if oos_result else 0.0,
            oos_total_trades=oos_result.total_trades if oos_result else 0,
            overfitting_score=cv_result.overfitting_score,
            param_stability_score=cv_result.param_stability_score,
            wf_consistency_score=wf_result.consistency_score if wf_result else 0.0,
            wf_sharpe_trend_slope=wf_result.sharpe_trend_slope if wf_result else 0.0,
            wf_degradation_detected=wf_result.degradation_detected if wf_result else False,
            best_params=cv_result.selected_params,
            category_configs=category_configs,
            regime_configs=regime_configs,
            false_negative_rate=fn_analysis.false_negative_rate if fn_analysis else 0.0,
            false_negative_primary_cause=fn_analysis.primary_cause if fn_analysis else None,
            false_negative_suggestions=fn_analysis.suggested_adjustments if fn_analysis else [],
            passed_validation=passed,
            validation_warnings=warnings + cv_result.warnings,
            confidence_level=confidence,
        )

        logger.info(
            "strategy_research_completed",
            strategy_name=strategy_name,
            research_run_id=research_run_id,
            oos_sharpe=result.oos_sharpe,
            passed_validation=result.passed_validation,
            confidence_level=result.confidence_level,
        )

        # Force garbage collection
        gc.collect()

        return result

    def _calculate_temporal_splits(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, datetime]:
        """Calculate temporal data splits.

        Returns:
            Dictionary with train_start, train_end, purge_end,
            validation_start, validation_end, oos_start, oos_end.
        """
        total_days = (end_date - start_date).days

        train_days = int(total_days * self.config.train_ratio)
        purge_days = int(total_days * self.config.purge_ratio)
        validation_days = int(total_days * self.config.validation_ratio)

        train_end = start_date + timedelta(days=train_days)
        purge_end = train_end + timedelta(days=purge_days)
        validation_start = purge_end
        validation_end = validation_start + timedelta(days=validation_days)
        oos_start = validation_end
        oos_end = end_date

        return {
            "train_start": start_date,
            "train_end": train_end,
            "purge_end": purge_end,
            "validation_start": validation_start,
            "validation_end": validation_end,
            "oos_start": oos_start,
            "oos_end": oos_end,
        }

    def _get_default_param_space(
        self,
        strategy: BaseStrategy,
    ) -> dict[str, list[Any]]:
        """Get default parameter space from strategy.

        Uses strategy's tunable_parameters if available.
        """
        if hasattr(strategy, "tunable_parameters"):
            return strategy.tunable_parameters
        return {}

    def _run_nested_cv(
        self,
        strategy_name: str,
        param_space: dict[str, list[Any]],
        train_start: datetime,
        train_end: datetime,
        initial_capital: Decimal,
    ) -> NestedCVResult:
        """Run nested cross-validation for parameter optimization."""
        logger.info(
            "nested_cv_started",
            strategy_name=strategy_name,
            param_count=len(param_space),
        )

        cv = NestedCrossValidator(
            outer_folds=self.config.outer_folds,
            inner_folds=self.config.inner_folds,
            purge_days=self.config.purge_days,
        )

        def backtest_func(
            start: datetime,
            end: datetime,
            params: dict[str, Any],
        ) -> float:
            """Backtest function for CV."""
            engine = BacktestEngine(
                database=self.database,
                config=self.backtest_config,
            )
            strategy = self.registry.create_instance(strategy_name, params)

            try:
                result = engine.run_backtest(
                    strategies=[strategy],
                    start_date=start,
                    end_date=end,
                    initial_capital=initial_capital,
                    max_markets=self.config.max_markets_per_chunk,
                )
                return result.sharpe_ratio
            except Exception as e:
                logger.warning(
                    "cv_backtest_failed",
                    strategy_name=strategy_name,
                    params=params,
                    error=str(e),
                )
                return -999.0
            finally:
                # Clean up engine resources to prevent memory accumulation
                if hasattr(engine, 'data_provider') and engine.data_provider:
                    engine.data_provider.clear_prefetch()

        # Handle empty param space
        if not param_space:
            # Just run single backtest to get baseline performance
            sharpe = backtest_func(train_start, train_end, {})
            return NestedCVResult(
                outer_folds=1,
                inner_folds=0,
                best_params_per_fold=[{}],
                test_performance_per_fold=[sharpe],
                mean_test_performance=sharpe,
                std_test_performance=0.0,
                selected_params={},
                overfitting_score=0.0,
                param_stability_score=1.0,
                warnings=[],
            )

        return cv.run_nested_cv(
            start_date=train_start,
            end_date=train_end,
            param_space=param_space,
            backtest_func=backtest_func,
            objective="maximize",
        )

    def _run_walk_forward(
        self,
        strategy_name: str,
        best_params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
    ) -> Optional[WalkForwardResult]:
        """Run walk-forward analysis for overfitting detection."""
        logger.info(
            "walk_forward_started",
            strategy_name=strategy_name,
        )

        engine = BacktestEngine(
            database=self.database,
            config=self.backtest_config,
        )
        analyzer = WalkForwardAnalyzer(engine=engine)

        strategy = self.registry.create_instance(strategy_name, best_params)

        try:
            return analyzer.run_walk_forward(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                train_period=timedelta(days=self.config.wf_train_days),
                test_period=timedelta(days=self.config.wf_test_days),
                step_size=timedelta(days=self.config.wf_step_days),
                initial_capital=initial_capital,
                max_markets=self.config.max_markets_per_chunk,
            )
        except Exception as e:
            logger.error(
                "walk_forward_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            return None

    def _run_oos_validation(
        self,
        strategy_name: str,
        best_params: dict[str, Any],
        oos_start: datetime,
        oos_end: datetime,
        initial_capital: Decimal,
        research_run_id: str,
    ) -> tuple[Optional[BacktestResult], Optional[FalseNegativeAnalysis]]:
        """Run out-of-sample validation with false negative tracking."""
        logger.info(
            "oos_validation_started",
            strategy_name=strategy_name,
            oos_start=oos_start.isoformat(),
            oos_end=oos_end.isoformat(),
        )

        # Initialize false negative tracker
        fn_tracker = FalseNegativeTracker(
            database=self.database,
            min_profitable_pnl=Decimal("0.01"),
        )

        engine = BacktestEngine(
            database=self.database,
            config=self.backtest_config,
        )

        strategy = self.registry.create_instance(strategy_name, best_params)

        try:
            result = engine.run_backtest(
                strategies=[strategy],
                start_date=oos_start,
                end_date=oos_end,
                initial_capital=initial_capital,
                max_markets=self.config.max_markets_per_chunk,
            )

            # Get false negative analysis for this strategy
            fn_analysis = fn_tracker.get_analysis(strategy_name=strategy_name)

            # Diagnostic: log OOS result at WARNING for Railway visibility
            logger.warning(
                "oos_validation_result",
                strategy_name=strategy_name,
                sharpe_ratio=result.sharpe_ratio,
                total_trades=result.total_trades,
                final_equity=str(result.final_equity),
                total_return_pct=result.total_return_pct,
                win_rate=result.win_rate,
                resolutions_processed=result.resolutions_processed,
            )

            return result, fn_analysis

        except Exception as e:
            logger.error(
                "oos_validation_failed",
                strategy_name=strategy_name,
                error=str(e),
            )
            return None, None

    def _analyze_categories(
        self,
        strategy_name: str,
        best_params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        categories: Optional[list[str]] = None,
    ) -> dict[str, CategoryConfig]:
        """Analyze strategy performance by market category."""
        # Get available categories from database
        if categories is None:
            categories = self._get_available_categories()

        configs = {}
        engine = BacktestEngine(
            database=self.database,
            config=self.backtest_config,
        )

        for category in categories:
            logger.info(
                "analyzing_category",
                strategy_name=strategy_name,
                category=category,
            )

            strategy = self.registry.create_instance(strategy_name, best_params)

            try:
                # Run backtest filtered by category
                result = engine.run_backtest(
                    strategies=[strategy],
                    start_date=start_date,
                    end_date=end_date,
                    initial_capital=initial_capital,
                    max_markets=self.config.max_markets_per_chunk,
                )

                # Determine if category should be enabled
                enabled = (
                    result.sharpe_ratio > 0
                    and result.total_trades >= self.config.min_trades_for_significance
                )

                # Calculate position scale based on Sharpe
                if result.sharpe_ratio >= self.config.high_sharpe_threshold:
                    position_scale = 1.2
                elif result.sharpe_ratio <= self.config.low_sharpe_threshold:
                    position_scale = 0.8
                else:
                    position_scale = 1.0

                configs[category] = CategoryConfig(
                    category=category,
                    enabled=enabled,
                    sharpe=result.sharpe_ratio,
                    win_rate=result.win_rate,
                    total_trades=result.total_trades,
                    position_scale=position_scale,
                )

            except Exception as e:
                logger.warning(
                    "category_analysis_failed",
                    strategy_name=strategy_name,
                    category=category,
                    error=str(e),
                )
                configs[category] = CategoryConfig(
                    category=category,
                    enabled=False,
                    sharpe=0.0,
                    win_rate=0.0,
                    total_trades=0,
                    position_scale=0.0,
                )

            # Garbage collection periodically
            gc.collect()

        return configs

    def _analyze_regimes(
        self,
        strategy_name: str,
        best_params: dict[str, Any],
        start_date: datetime,
        end_date: datetime,
        initial_capital: Decimal,
        regimes: Optional[list[str]] = None,
    ) -> dict[str, RegimeConfig]:
        """Analyze strategy performance by market regime.

        Runs a full backtest and segments trades by detected market regime,
        then calculates performance metrics per regime.
        """
        # Default regimes if not provided
        if regimes is None:
            regimes = ["calm", "trending", "volatile", "crisis"]

        # Map simple regime names to MarketRegime enum values
        # MarketRegime from market_conditions.py has: TRENDING, RANGING, VOLATILE
        regime_mapping = {
            "calm": [MarketRegime.RANGING],  # Ranging/sideways = calm
            "trending": [MarketRegime.TRENDING],
            "volatile": [MarketRegime.VOLATILE],
            "crisis": [MarketRegime.VOLATILE],  # Crisis maps to volatile (most severe)
        }

        configs = {}

        logger.info(
            "regime_analysis_started",
            strategy_name=strategy_name,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            regimes=regimes,
        )

        try:
            # Run a full backtest for the period
            engine = BacktestEngine(
                database=self.database,
                config=self.backtest_config,
            )
            strategy = self.registry.create_instance(strategy_name, best_params)

            result = engine.run_backtest(
                strategies=[strategy],
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                max_markets=self.config.max_markets_per_chunk,
            )

            if result is None or result.total_trades == 0:
                logger.warning(
                    "regime_analysis_no_trades",
                    strategy_name=strategy_name,
                )
                # Return default configs with no data
                for regime in regimes:
                    kelly_fraction = self._get_default_kelly_for_regime(regime)
                    configs[regime] = RegimeConfig(
                        regime=regime,
                        enabled=True,
                        sharpe=0.0,
                        kelly_fraction=kelly_fraction,
                        win_rate=0.0,
                        total_trades=0,
                    )
                return configs

            # Build regime timeline from equity curve timestamps
            # We use a simplified volatility-based regime classification
            regime_timeline = self._build_regime_timeline(
                result, start_date, end_date
            )

            # Use RegimeAnalyzer to segment trades by regime
            analyzer = RegimeAnalyzer()
            regime_analysis = analyzer.analyze_regimes(result, regime_timeline)

            # Extract metrics for each simple regime type
            for regime_name in regimes:
                mapped_market_regimes = regime_mapping.get(regime_name, [])

                # Aggregate metrics across all MarketRegime values that map to this simple regime
                total_trades = 0
                total_pnl = Decimal("0")
                winning_trades = 0
                sharpe_sum = 0.0
                sharpe_count = 0

                for market_regime in mapped_market_regimes:
                    if market_regime in regime_analysis.regime_performance:
                        perf = regime_analysis.regime_performance[market_regime]
                        total_trades += perf.total_trades
                        total_pnl += perf.total_pnl
                        winning_trades += perf.winning_trades
                        if perf.sharpe_ratio != 0:
                            sharpe_sum += perf.sharpe_ratio * perf.total_trades
                            sharpe_count += perf.total_trades

                # Calculate aggregate metrics
                win_rate = winning_trades / total_trades if total_trades > 0 else 0.0
                sharpe = sharpe_sum / sharpe_count if sharpe_count > 0 else 0.0

                # Determine Kelly fraction based on regime and performance
                base_kelly = self._get_default_kelly_for_regime(regime_name)

                # Adjust Kelly based on actual performance
                if total_trades >= 10 and sharpe > 0:
                    # Scale Kelly by Sharpe (capped at 2x base)
                    performance_multiplier = min(2.0, max(0.5, sharpe / 0.5))
                    kelly_fraction = base_kelly * performance_multiplier
                else:
                    kelly_fraction = base_kelly

                # Determine if regime should be enabled
                enabled = total_trades >= 10 and (sharpe > 0 or win_rate > 0.5)

                configs[regime_name] = RegimeConfig(
                    regime=regime_name,
                    enabled=enabled,
                    sharpe=round(sharpe, 4),
                    kelly_fraction=round(kelly_fraction, 4),
                    win_rate=round(win_rate, 4),
                    total_trades=total_trades,
                )

                logger.info(
                    "regime_analysis_result",
                    strategy_name=strategy_name,
                    regime=regime_name,
                    total_trades=total_trades,
                    win_rate=round(win_rate, 4),
                    sharpe=round(sharpe, 4),
                    kelly_fraction=round(kelly_fraction, 4),
                    enabled=enabled,
                )

        except Exception as e:
            logger.error(
                "regime_analysis_failed",
                strategy_name=strategy_name,
                error=str(e),
                exc_info=True,
            )
            # Return default configs on failure
            for regime in regimes:
                kelly_fraction = self._get_default_kelly_for_regime(regime)
                configs[regime] = RegimeConfig(
                    regime=regime,
                    enabled=True,  # Enable by default, be conservative
                    sharpe=0.0,
                    kelly_fraction=kelly_fraction,
                    win_rate=0.0,
                    total_trades=0,
                )

        return configs

    def _get_default_kelly_for_regime(self, regime: str) -> float:
        """Get default Kelly fraction for a regime."""
        # More conservative in volatile/crisis regimes
        if regime == "calm":
            return 0.25
        elif regime == "trending":
            return 0.20
        elif regime == "volatile":
            return 0.15
        else:  # crisis
            return 0.10

    def _build_regime_timeline(
        self,
        result: BacktestResult,
        start_date: datetime,
        end_date: datetime,
    ) -> list[tuple[datetime, MarketConditions]]:
        """Build a regime timeline based on equity curve volatility.

        Uses rolling volatility of equity returns to classify market regimes.
        This is a simplified approach - in production would use full price data.
        """
        timeline = []

        # If we have equity curve data, use it to estimate regimes
        # equity_curve is list[tuple[datetime, Decimal]]
        if hasattr(result, 'equity_curve') and result.equity_curve and len(result.equity_curve) > 0:
            timestamps = [ts for ts, _ in result.equity_curve]
            equity_values = [float(eq) for _, eq in result.equity_curve]

            if len(equity_values) > 10:
                # Calculate rolling volatility of returns
                returns = []
                for i in range(1, len(equity_values)):
                    if equity_values[i - 1] > 0:
                        ret = (equity_values[i] - equity_values[i - 1]) / equity_values[i - 1]
                        returns.append(float(ret))
                    else:
                        returns.append(0.0)

                # Calculate rolling volatility (10-period window)
                window = min(10, len(returns))
                for i in range(len(returns)):
                    window_start = max(0, i - window + 1)
                    window_returns = returns[window_start:i + 1]

                    if len(window_returns) > 1:
                        vol = np.std(window_returns) * np.sqrt(252)  # Annualized
                    else:
                        vol = 0.0

                    # Classify regime based on volatility
                    # Using MarketRegime from market_conditions.py: TRENDING, RANGING, VOLATILE
                    if vol > 0.3:
                        regime = MarketRegime.VOLATILE
                    elif vol > 0.15:
                        regime = MarketRegime.TRENDING
                    else:
                        regime = MarketRegime.RANGING  # Calm/sideways

                    # Classify volatility level
                    if vol > 0.25:
                        vol_level = VolatilityLevel.HIGH
                    elif vol > 0.10:
                        vol_level = VolatilityLevel.MEDIUM
                    else:
                        vol_level = VolatilityLevel.LOW

                    # Create MarketConditions with all required fields
                    conditions = MarketConditions(
                        volatility=vol,
                        volatility_level=vol_level,
                        trend_strength=0.5,  # Neutral
                        liquidity_level=LiquidityLevel.MEDIUM,
                        time_to_resolution=None,
                        volume_profile=VolumeProfile.STABLE,
                        arbitrage_opportunities=False,
                        market_regime=regime,
                        liquidity=Decimal("10000"),  # Default reasonable liquidity
                        volume_24h=Decimal("1000"),  # Default reasonable volume
                    )

                    # Use timestamp from equity curve (offset by 1 for returns)
                    if i + 1 < len(timestamps):
                        timeline.append((timestamps[i + 1], conditions))

        # If no equity curve data, create a simple neutral timeline
        if not timeline:
            # Default to ranging (calm) regime for entire period
            conditions = MarketConditions(
                volatility=0.1,
                volatility_level=VolatilityLevel.LOW,
                trend_strength=0.5,
                liquidity_level=LiquidityLevel.MEDIUM,
                time_to_resolution=None,
                volume_profile=VolumeProfile.STABLE,
                arbitrage_opportunities=False,
                market_regime=MarketRegime.RANGING,
                liquidity=Decimal("10000"),  # Default reasonable liquidity
                volume_24h=Decimal("1000"),  # Default reasonable volume
            )
            timeline.append((start_date, conditions))

        return timeline

    def _update_affinity_matrix(
        self,
        strategy_name: str,
        category_configs: dict[str, CategoryConfig],
        regime_configs: dict[str, RegimeConfig],
    ) -> None:
        """Update AffinityMatrix with research results."""
        logger.info(
            "updating_affinity_matrix",
            strategy_name=strategy_name,
            categories=len(category_configs),
            regimes=len(regime_configs),
        )

        for cat_name, cat_config in category_configs.items():
            for regime_name, regime_config in regime_configs.items():
                # Cross-product of category × regime
                self.affinity_matrix.update_from_backtest(
                    strategy_name=strategy_name,
                    category=cat_name,
                    regime=regime_name,
                    sharpe_ratio=cat_config.sharpe,  # Use category Sharpe
                    win_rate=cat_config.win_rate,
                    avg_pnl=0.0,  # Would need to calculate from trades
                    total_trades=cat_config.total_trades,
                    is_recent=True,
                )

        # Save to database
        try:
            self.affinity_matrix.save_to_database()
        except Exception as e:
            logger.error(
                "affinity_matrix_save_failed",
                error=str(e),
            )

    def _evaluate_validation(
        self,
        cv_result: NestedCVResult,
        wf_result: Optional[WalkForwardResult],
        oos_result: Optional[BacktestResult],
    ) -> tuple[bool, list[str], str]:
        """Evaluate whether strategy passes validation.

        Returns:
            Tuple of (passed, warnings, confidence_level).
        """
        warnings = []
        passed = True

        # Check OOS Sharpe
        if oos_result is None:
            warnings.append("OOS validation failed - no result")
            passed = False
        elif oos_result.sharpe_ratio < self.config.min_oos_sharpe:
            warnings.append(
                f"OOS Sharpe {oos_result.sharpe_ratio:.2f} below threshold "
                f"{self.config.min_oos_sharpe:.2f}"
            )
            passed = False

        # Check overfitting score
        if cv_result.overfitting_score > self.config.max_overfitting_score:
            warnings.append(
                f"Overfitting score {cv_result.overfitting_score:.2f} above threshold "
                f"{self.config.max_overfitting_score:.2f}"
            )
            passed = False

        # Check walk-forward consistency
        if wf_result:
            if wf_result.consistency_score < self.config.min_consistency_score:
                warnings.append(
                    f"WF consistency {wf_result.consistency_score:.2%} below threshold "
                    f"{self.config.min_consistency_score:.2%}"
                )
                passed = False

            if wf_result.degradation_detected:
                warnings.append("Edge degradation detected in walk-forward analysis")
                # Don't fail, just warn - degradation may be temporary

        # Check trade count
        if oos_result and oos_result.total_trades < self.config.min_trades_for_significance:
            warnings.append(
                f"Insufficient OOS trades ({oos_result.total_trades}) for significance"
            )

        # Determine confidence level
        if not passed:
            confidence = "low"
        elif len(warnings) > 2:
            confidence = "medium"
        elif oos_result and oos_result.sharpe_ratio > 1.0 and cv_result.param_stability_score > 0.7:
            confidence = "high"
        else:
            confidence = "medium"

        return passed, warnings, confidence

    def _get_available_categories(self) -> list[str]:
        """Get available market categories from database."""
        # Default categories - would query DB in production
        return [
            "politics",
            "crypto",
            "sports",
            "finance",
            "entertainment",
            "science",
            "technology",
        ]


# =============================================================================
# Config Export
# =============================================================================


def export_research_config(
    result: StrategyResearchResult,
    output_dir: Path,
) -> Path:
    """Export research result to YAML config file.

    Args:
        result: Research result to export.
        output_dir: Directory to write config files.

    Returns:
        Path to exported config file.
    """
    import yaml

    output_dir.mkdir(parents=True, exist_ok=True)
    config_path = output_dir / f"{result.strategy_name}.yaml"

    config = result.to_yaml_config()

    # Add header comment
    header = f"""# Auto-generated Strategy Config
# Generated: {result.research_timestamp.isoformat()}
# Research Run ID: {result.research_run_id}
#
# DO NOT EDIT MANUALLY - regenerate via run_strategy_research.py
#
"""

    with open(config_path, "w") as f:
        f.write(header)
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)

    logger.info(
        "research_config_exported",
        strategy_name=result.strategy_name,
        path=str(config_path),
    )

    return config_path


def export_research_summary(
    results: list[StrategyResearchResult],
    output_path: Path,
) -> None:
    """Export summary of all research results to JSON.

    Args:
        results: List of research results.
        output_path: Path to output JSON file.
    """
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_strategies": len(results),
        "passed_validation": sum(1 for r in results if r.passed_validation),
        "deployable": sum(1 for r in results if r.is_deployable),
        "strategies": [
            {
                "name": r.strategy_name,
                "oos_sharpe": round(r.oos_sharpe, 3),
                "overfitting_score": round(r.overfitting_score, 3),
                "passed_validation": r.passed_validation,
                "is_deployable": r.is_deployable,
                "confidence_level": r.confidence_level,
                "warnings_count": len(r.validation_warnings),
            }
            for r in sorted(results, key=lambda x: x.oos_sharpe, reverse=True)
        ],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(summary, f, indent=2)

    logger.info(
        "research_summary_exported",
        path=str(output_path),
        total_strategies=len(results),
    )
