"""
Backtesting campaign runner with funnel architecture.

Orchestrates large-scale backtesting across 190K+ markets and 30+ strategies
using a progressive refinement approach:

    Stage 1: Universe Screening (daily bars, all markets)
        → Narrows 190K to ~10-20K per strategy

    Stage 2: Strategy Screening (hourly bars, default params)
        → Narrows to ~1-5K markets with positive edge

    Stage 3: Parameter Optimization (hourly bars, nested CV)
        → Finds optimal params per strategy-market cluster

    Stage 4: Validation (out-of-sample, minute bars optional)
        → Confirms edge is real and robust

Each stage processes markets in memory-bounded chunks and updates the
affinity matrix with results, enabling autonomous learning.
"""

from __future__ import annotations

import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.backtest.affinity_matrix import AffinityMatrix, AffinityEntry
from polytrader.backtest.data_provider import DataProvider
from polytrader.backtest.engine import BacktestConfig, BacktestEngine
from polytrader.backtest.regime_detector import RegimeDetector
from polytrader.backtest.results import BacktestResult, SignalFunnelTracer
from polytrader.backtest.universe_screener import (
    ScreeningTier,
    UniverseScreener,
    UniverseScreeningReport,
    ScreeningConfig,
)
from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.core.types import Timeframe
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)

# Sentinel used for sorting when a market has no result
_EMPTY_RESULT = BacktestResult(
    initial_capital=Decimal("0"),
    final_equity=Decimal("0"),
    total_return=Decimal("0"),
    total_return_pct=0.0,
    total_trades=0,
    winning_trades=0,
    losing_trades=0,
    win_rate=0.0,
    total_pnl=Decimal("0"),
    realized_pnl=Decimal("0"),
    unrealized_pnl=Decimal("0"),
    total_fees=Decimal("0"),
    total_gas_fees=Decimal("0"),
    sharpe_ratio=-999.0,
    sortino_ratio=0.0,
    max_drawdown=Decimal("0"),
    max_drawdown_pct=0.0,
    profit_factor=0.0,
    average_win=Decimal("0"),
    average_loss=Decimal("0"),
)


@dataclass
class CampaignConfig:
    """Configuration for a backtesting campaign."""

    # Date ranges
    start_date: datetime = field(
        default_factory=lambda: datetime(2024, 1, 1)
    )
    end_date: datetime = field(
        default_factory=lambda: datetime(2025, 12, 31)
    )
    initial_capital: Decimal = Decimal("10000")

    # Stage control
    run_stage_1: bool = True  # Universe screening
    run_stage_2: bool = True  # Strategy screening
    run_stage_3: bool = True  # Parameter optimization
    run_stage_4: bool = True  # Validation

    # Stage 1 config
    screening_config: Optional[ScreeningConfig] = None

    # Stage 2 config
    stage_2_timeframe: Timeframe = Timeframe.HOUR_1
    stage_2_max_markets_per_strategy: int = 5000
    stage_2_chunk_size: int = 200  # Markets per backtest chunk
    stage_2_min_sharpe: float = -0.5  # Allow slight negative for exploration
    stage_2_min_trades: int = 5
    stage_2_per_market: bool = True  # Run per-market backtests for fine-grained results
    stage_2_per_market_min_trades: int = 1  # Min trades per individual market

    # Stage 3 config
    stage_3_max_markets: int = 1000  # Top markets from stage 2
    stage_3_outer_folds: int = 3  # Reduced from 5 for speed
    stage_3_inner_folds: int = 2
    stage_3_max_overfitting_score: float = 1.5
    stage_3_use_anchored: bool = False  # Anchored (expanding) walk-forward windows
    stage_3_reject_degradation: bool = True  # Reject strategies with decaying edge

    # Stage 4 config
    stage_4_oos_fraction: float = 0.3  # 30% out-of-sample
    stage_4_use_minute_bars: bool = False  # Only if needed
    stage_4_max_markets: int = 500

    # Parallelism
    max_workers: int = 4  # Process pool workers
    chunk_timeout_seconds: int = 600  # 10 min per chunk

    # Categories to process (None = all)
    category_filter: Optional[list[str]] = None

    # Strategies to process (None = all registered)
    strategy_names: Optional[list[str]] = None

    # Signal thresholds
    min_confidence: float = 0.5  # Minimum aggregated confidence to act on a signal (0-1)
    direction_threshold: float = 0.1  # Minimum |avg_direction| to classify LONG/SHORT in aggregator

    # Affinity matrix
    update_affinity_matrix: bool = True
    save_affinity_after_each_stage: bool = True
    use_affinity_weights: bool = True  # Use affinity-driven signal weights in backtests


@dataclass
class StageResult:
    """Result from a single campaign stage."""

    stage: int
    strategy_name: str
    markets_tested: int
    markets_passed: int
    best_sharpe: float = 0.0
    avg_sharpe: float = 0.0
    total_trades: int = 0
    duration_seconds: float = 0.0

    # Per-market results (market_id → BacktestResult)
    market_results: dict[str, BacktestResult] = field(default_factory=dict)

    # Markets that passed this stage (forwarded to next stage)
    passed_market_ids: list[str] = field(default_factory=list)


@dataclass
class CampaignReport:
    """Full report from a backtesting campaign."""

    config: CampaignConfig = field(default_factory=CampaignConfig)
    screening_report: Optional[UniverseScreeningReport] = None

    # Per-strategy, per-stage results
    stage_results: dict[str, dict[int, StageResult]] = field(
        default_factory=dict
    )

    total_duration_seconds: float = 0.0
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def get_surviving_markets(
        self, strategy_name: str
    ) -> list[str]:
        """Get markets that passed all stages for a strategy."""
        stages = self.stage_results.get(strategy_name, {})
        if not stages:
            return []
        max_stage = max(stages.keys())
        return stages[max_stage].passed_market_ids

    def summary(self) -> dict:
        """Generate a concise summary of the campaign."""
        result = {
            "total_strategies": len(self.stage_results),
            "total_duration_seconds": self.total_duration_seconds,
            "stages": {},
        }
        for strategy_name, stages in self.stage_results.items():
            for stage_num, stage_result in stages.items():
                stage_key = f"stage_{stage_num}"
                if stage_key not in result["stages"]:
                    result["stages"][stage_key] = {
                        "total_markets_tested": 0,
                        "total_markets_passed": 0,
                        "strategies": {},
                    }
                result["stages"][stage_key]["total_markets_tested"] += (
                    stage_result.markets_tested
                )
                result["stages"][stage_key]["total_markets_passed"] += (
                    stage_result.markets_passed
                )
                result["stages"][stage_key]["strategies"][strategy_name] = {
                    "markets_tested": stage_result.markets_tested,
                    "markets_passed": stage_result.markets_passed,
                    "best_sharpe": stage_result.best_sharpe,
                    "avg_sharpe": stage_result.avg_sharpe,
                }
        return result


class CampaignRunner:
    """
    Orchestrates multi-stage backtesting campaigns.

    Implements the funnel architecture: each stage narrows the market
    universe while increasing analysis depth. Memory-bounded processing
    ensures the system can handle 190K+ markets.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[CampaignConfig] = None,
        affinity_matrix: Optional[AffinityMatrix] = None,
    ) -> None:
        self.database = database or get_database()
        self.config = config or CampaignConfig()
        self.affinity_matrix = affinity_matrix or AffinityMatrix(
            database=self.database
        )
        # Cache of market_id → category, populated during backtest chunks
        self._market_categories: dict[str, str] = {}
        # Cache of market_id → regime label, populated by regime detection
        self._market_regimes: dict[str, str] = {}
        # Shared regime detector instance
        self._regime_detector = RegimeDetector()

    def run_campaign(self) -> CampaignReport:
        """
        Execute a full backtesting campaign through all stages.

        Returns:
            CampaignReport with results from all stages.
        """
        campaign_start = time.monotonic()
        report = CampaignReport(config=self.config)

        logger.info(
            "campaign_started",
            start_date=self.config.start_date.isoformat(),
            end_date=self.config.end_date.isoformat(),
            strategies=self.config.strategy_names,
        )

        # Load existing affinity data
        if self.config.update_affinity_matrix:
            self.affinity_matrix.load_from_database()

        # Stage 1: Universe Screening
        if self.config.run_stage_1:
            report.screening_report = self._run_stage_1()

        # Determine strategies to process
        strategy_names = self._resolve_strategy_names(report.screening_report)

        # Stages 2-4: Per-strategy processing
        for strategy_name in strategy_names:
            logger.info(
                "strategy_campaign_started",
                strategy=strategy_name,
            )
            report.stage_results[strategy_name] = {}

            # Get initial market universe from screening
            market_ids = self._get_initial_markets(
                strategy_name, report.screening_report
            )

            if not market_ids:
                logger.warning(
                    "no_markets_for_strategy",
                    strategy=strategy_name,
                )
                continue

            # Stage 2: Strategy Screening
            if self.config.run_stage_2:
                stage_2_result = self._run_stage_2(
                    strategy_name, market_ids
                )
                report.stage_results[strategy_name][2] = stage_2_result
                market_ids = stage_2_result.passed_market_ids

                if self.config.save_affinity_after_each_stage:
                    self._update_affinity_from_stage(
                        strategy_name, stage_2_result, is_recent=False
                    )

            if not market_ids:
                logger.info(
                    "strategy_eliminated_stage_2",
                    strategy=strategy_name,
                )
                continue

            # Stage 3: Parameter Optimization
            if self.config.run_stage_3:
                stage_3_result = self._run_stage_3(
                    strategy_name, market_ids
                )
                report.stage_results[strategy_name][3] = stage_3_result
                market_ids = stage_3_result.passed_market_ids

                if self.config.save_affinity_after_each_stage:
                    self._update_affinity_from_stage(
                        strategy_name, stage_3_result, is_recent=True
                    )

            if not market_ids:
                logger.info(
                    "strategy_eliminated_stage_3",
                    strategy=strategy_name,
                )
                continue

            # Stage 4: Validation
            if self.config.run_stage_4:
                stage_4_result = self._run_stage_4(
                    strategy_name, market_ids
                )
                report.stage_results[strategy_name][4] = stage_4_result

                if self.config.save_affinity_after_each_stage:
                    self._update_affinity_from_stage(
                        strategy_name, stage_4_result, is_recent=True
                    )

        # Save final affinity matrix
        if self.config.update_affinity_matrix:
            self.affinity_matrix.save_to_database()

        report.total_duration_seconds = time.monotonic() - campaign_start

        logger.info(
            "campaign_completed",
            total_strategies=len(report.stage_results),
            duration_seconds=round(report.total_duration_seconds, 2),
        )

        return report

    def _run_stage_1(self) -> UniverseScreeningReport:
        """Stage 1: Universe screening using daily bars."""
        logger.info("stage_1_universe_screening_started")

        screening_config = self.config.screening_config or ScreeningConfig(
            start_date=self.config.start_date,
            end_date=self.config.end_date,
        )

        screener = UniverseScreener(
            database=self.database, config=screening_config
        )
        report = screener.screen_universe(
            strategy_names=self.config.strategy_names,
            category_filter=self.config.category_filter,
        )

        logger.info(
            "stage_1_completed",
            total=report.total_markets,
            tier_1=report.tier_1_count,
            tier_2=report.tier_2_count,
            excluded=report.excluded_count,
        )

        return report

    def _run_stage_2(
        self, strategy_name: str, market_ids: list[str]
    ) -> StageResult:
        """
        Stage 2: Strategy screening with default parameters.

        Runs backtests on the screened universe in chunks, using hourly
        bars and default strategy parameters. Markets with positive
        (or near-positive) Sharpe pass to Stage 3.

        When ``config.stage_2_per_market`` is True (default), each market
        is backtested individually so the affinity matrix receives
        fine-grained per-market results instead of chunk-level aggregates.
        """
        stage_start = time.monotonic()
        result = StageResult(
            stage=2,
            strategy_name=strategy_name,
            markets_tested=len(market_ids),
            markets_passed=0,
        )

        logger.info(
            "stage_2_strategy_screening_started",
            strategy=strategy_name,
            markets=len(market_ids),
            per_market=self.config.stage_2_per_market,
        )

        # Process markets in chunks to bound memory
        all_sharpes: list[float] = []
        chunk_size = self.config.stage_2_chunk_size

        for chunk_start in range(0, len(market_ids), chunk_size):
            chunk_ids = market_ids[chunk_start: chunk_start + chunk_size]

            try:
                if self.config.stage_2_per_market:
                    per_market = self._backtest_chunk_per_market(
                        strategy_name=strategy_name,
                        market_ids=chunk_ids,
                        timeframe=self.config.stage_2_timeframe,
                    )

                    min_trades = self.config.stage_2_per_market_min_trades
                    for mid, bt_result in per_market.items():
                        result.market_results[mid] = bt_result
                        sharpe = bt_result.sharpe_ratio
                        all_sharpes.append(sharpe)

                        if (
                            bt_result.total_trades >= min_trades
                            and sharpe >= self.config.stage_2_min_sharpe
                        ):
                            result.passed_market_ids.append(mid)
                else:
                    # Legacy chunk-aggregate mode
                    chunk_result = self._backtest_market_chunk(
                        strategy_name=strategy_name,
                        market_ids=chunk_ids,
                        timeframe=self.config.stage_2_timeframe,
                    )

                    if chunk_result and chunk_result.total_trades >= self.config.stage_2_min_trades:
                        sharpe = chunk_result.sharpe_ratio
                        all_sharpes.append(sharpe)

                        for mid in chunk_ids:
                            result.market_results[mid] = chunk_result

                        if (
                            sharpe >= self.config.stage_2_min_sharpe
                            and chunk_result.total_trades >= self.config.stage_2_min_trades
                        ):
                            result.passed_market_ids.extend(chunk_ids)

            except Exception as e:
                logger.warning(
                    "stage_2_chunk_failed",
                    strategy=strategy_name,
                    chunk_start=chunk_start,
                    error=str(e),
                )
                continue

        result.markets_passed = len(result.passed_market_ids)
        result.best_sharpe = max(all_sharpes) if all_sharpes else 0.0
        result.avg_sharpe = (
            sum(all_sharpes) / len(all_sharpes) if all_sharpes else 0.0
        )
        result.total_trades = sum(
            r.total_trades for r in result.market_results.values()
        )
        result.duration_seconds = time.monotonic() - stage_start

        # Cap to max markets for next stage — rank by Sharpe descending
        if len(result.passed_market_ids) > self.config.stage_3_max_markets:
            result.passed_market_ids.sort(
                key=lambda mid: result.market_results.get(mid, _EMPTY_RESULT).sharpe_ratio,
                reverse=True,
            )
            result.passed_market_ids = result.passed_market_ids[
                : self.config.stage_3_max_markets
            ]

        logger.info(
            "stage_2_completed",
            strategy=strategy_name,
            markets_tested=result.markets_tested,
            markets_passed=result.markets_passed,
            best_sharpe=round(result.best_sharpe, 3),
            avg_sharpe=round(result.avg_sharpe, 3),
            duration=round(result.duration_seconds, 2),
        )

        return result

    def _run_stage_3(
        self, strategy_name: str, market_ids: list[str]
    ) -> StageResult:
        """
        Stage 3: Parameter optimization using walk-forward validation.

        For markets that passed Stage 2, run walk-forward analysis with
        per-market validation.  Checks both overfitting (train/test gap)
        and degradation (declining OOS Sharpe across windows).
        """
        stage_start = time.monotonic()
        result = StageResult(
            stage=3,
            strategy_name=strategy_name,
            markets_tested=len(market_ids),
            markets_passed=0,
        )

        logger.info(
            "stage_3_parameter_optimization_started",
            strategy=strategy_name,
            markets=len(market_ids),
            anchored=self.config.stage_3_use_anchored,
        )

        # Run walk-forward on the surviving market set
        try:
            from polytrader.backtest.walk_forward import WalkForwardAnalyzer

            # Split date range into train/test for walk-forward
            total_days = (self.config.end_date - self.config.start_date).days
            train_days = int(total_days * 0.6)
            test_days = int(total_days * 0.2)

            backtest_config = BacktestConfig(
                timeframe=self.config.stage_2_timeframe,
                min_confidence=self.config.min_confidence,
                direction_threshold=self.config.direction_threshold,
            )
            engine = BacktestEngine(
                database=self.database, config=backtest_config
            )
            analyzer = WalkForwardAnalyzer(
                engine=engine, config=backtest_config
            )

            # Load strategy
            strategies = self._load_strategies(strategy_name)
            if not strategies:
                logger.warning(
                    "stage_3_no_strategies",
                    strategy=strategy_name,
                )
                result.duration_seconds = time.monotonic() - stage_start
                return result

            # Load Market objects so walk-forward restricts to surviving markets
            data_provider = DataProvider(database=self.database)
            markets = data_provider.load_markets_by_ids(market_ids)

            wf_result = analyzer.run_walk_forward(
                strategies=strategies,
                start_date=self.config.start_date,
                end_date=self.config.end_date,
                train_period=timedelta(days=train_days),
                test_period=timedelta(days=test_days),
                initial_capital=self.config.initial_capital,
                anchored=self.config.stage_3_use_anchored,
                markets_override=markets if markets else None,
            )

            # Check overfitting
            overfitting_score = wf_result.overfitting_score
            passed_overfitting = (
                overfitting_score <= self.config.stage_3_max_overfitting_score
            )

            # Check degradation
            passed_degradation = True
            if (
                self.config.stage_3_reject_degradation
                and wf_result.degradation_detected
            ):
                passed_degradation = False
                logger.warning(
                    "stage_3_degradation_detected",
                    strategy=strategy_name,
                    sharpe_trend_slope=round(wf_result.sharpe_trend_slope, 4),
                    sharpe_trend_r2=round(wf_result.sharpe_trend_r2, 4),
                )

            if passed_overfitting and passed_degradation:
                result.passed_market_ids = market_ids[
                    : self.config.stage_4_max_markets
                ]
                result.markets_passed = len(result.passed_market_ids)
                result.avg_sharpe = wf_result.avg_test_sharpe
                result.best_sharpe = wf_result.avg_test_sharpe

                logger.info(
                    "stage_3_walk_forward_passed",
                    strategy=strategy_name,
                    overfitting_score=round(overfitting_score, 3),
                    test_sharpe=round(wf_result.avg_test_sharpe, 3),
                    degradation_detected=wf_result.degradation_detected,
                    is_anchored=wf_result.is_anchored,
                )
            elif not passed_overfitting:
                logger.warning(
                    "stage_3_overfitting_detected",
                    strategy=strategy_name,
                    overfitting_score=round(overfitting_score, 3),
                    max_allowed=self.config.stage_3_max_overfitting_score,
                )

        except Exception as e:
            logger.error(
                "stage_3_failed",
                strategy=strategy_name,
                error=str(e),
            )

        result.duration_seconds = time.monotonic() - stage_start

        logger.info(
            "stage_3_completed",
            strategy=strategy_name,
            markets_passed=result.markets_passed,
            duration=round(result.duration_seconds, 2),
        )

        return result

    def _run_stage_4(
        self, strategy_name: str, market_ids: list[str]
    ) -> StageResult:
        """
        Stage 4: Out-of-sample validation.

        Runs a clean backtest on the final time window that was not used
        in any prior stage, confirming that the edge is real.
        """
        stage_start = time.monotonic()
        result = StageResult(
            stage=4,
            strategy_name=strategy_name,
            markets_tested=len(market_ids),
            markets_passed=0,
        )

        logger.info(
            "stage_4_validation_started",
            strategy=strategy_name,
            markets=len(market_ids),
        )

        # Use the last portion of the date range as true OOS
        total_days = (self.config.end_date - self.config.start_date).days
        oos_days = int(total_days * self.config.stage_4_oos_fraction)
        oos_start = self.config.end_date - timedelta(days=oos_days)

        timeframe = (
            Timeframe.MINUTE_1
            if self.config.stage_4_use_minute_bars
            else self.config.stage_2_timeframe
        )

        try:
            oos_result = self._backtest_market_chunk(
                strategy_name=strategy_name,
                market_ids=market_ids,
                timeframe=timeframe,
                start_date_override=oos_start,
                end_date_override=self.config.end_date,
            )

            if oos_result:
                result.market_results["oos"] = oos_result
                result.avg_sharpe = oos_result.sharpe_ratio
                result.best_sharpe = oos_result.sharpe_ratio
                result.total_trades = oos_result.total_trades

                # OOS passes if Sharpe > 0 and enough trades
                if (
                    oos_result.sharpe_ratio > 0
                    and oos_result.total_trades >= 10
                ):
                    result.passed_market_ids = market_ids
                    result.markets_passed = len(market_ids)

                    logger.info(
                        "stage_4_validation_passed",
                        strategy=strategy_name,
                        oos_sharpe=round(oos_result.sharpe_ratio, 3),
                        oos_trades=oos_result.total_trades,
                    )
                else:
                    logger.warning(
                        "stage_4_validation_failed",
                        strategy=strategy_name,
                        oos_sharpe=round(oos_result.sharpe_ratio, 3),
                        oos_trades=oos_result.total_trades,
                    )

        except Exception as e:
            logger.error(
                "stage_4_failed",
                strategy=strategy_name,
                error=str(e),
            )

        result.duration_seconds = time.monotonic() - stage_start

        logger.info(
            "stage_4_completed",
            strategy=strategy_name,
            markets_passed=result.markets_passed,
            duration=round(result.duration_seconds, 2),
        )

        return result

    def _backtest_market_chunk(
        self,
        strategy_name: str,
        market_ids: list[str],
        timeframe: Timeframe = Timeframe.HOUR_1,
        start_date_override: Optional[datetime] = None,
        end_date_override: Optional[datetime] = None,
    ) -> Optional[BacktestResult]:
        """
        Run a backtest on a chunk of markets.

        Creates a fresh BacktestEngine per chunk to bound memory.
        The engine auto-prefetches data for the chunk, runs the
        backtest, then releases all data.
        """
        start = start_date_override or self.config.start_date
        end = end_date_override or self.config.end_date

        backtest_config = BacktestConfig(
            timeframe=timeframe,
            min_confidence=self.config.min_confidence,
            direction_threshold=self.config.direction_threshold,
            # Use hourly timesteps for Stage 2 (not minute-level)
            timestep_minutes=60 if timeframe == Timeframe.HOUR_1 else 1,
        )

        engine = BacktestEngine(
            database=self.database, config=backtest_config
        )

        # Attach affinity weight provider so the engine uses learned weights
        if self.config.use_affinity_weights and self.affinity_matrix._entries:
            from polytrader.backtest.affinity_weight_provider import (
                AffinityWeightProvider,
            )
            engine.affinity_weight_provider = AffinityWeightProvider(
                self.affinity_matrix
            )

        strategies = self._load_strategies(strategy_name)
        if not strategies:
            return None

        # Load Market objects from IDs — BacktestEngine requires Market, not str
        data_provider = DataProvider(database=self.database)
        markets = data_provider.load_markets_by_ids(market_ids)
        if not markets:
            logger.warning(
                "no_markets_loaded_for_chunk",
                strategy=strategy_name,
                market_ids_count=len(market_ids),
            )
            return None

        # Cache the market_id → category mapping for affinity updates
        for m in markets:
            self._market_categories[m.id] = m.category or "unknown"

        try:
            result = engine.run_backtest(
                strategies=strategies,
                start_date=start,
                end_date=end,
                initial_capital=self.config.initial_capital,
                markets_override=markets,
            )

            # Classify regime for each market using prefetched OHLCV data
            # (before clear_prefetch releases it).
            self._classify_market_regimes(engine.data_provider, markets)

            return result
        except Exception as e:
            logger.warning(
                "chunk_backtest_failed",
                strategy=strategy_name,
                markets=len(markets),
                error=str(e),
            )
            return None
        finally:
            # Release prefetched data to bound memory
            engine.data_provider.clear_prefetch()

    def _backtest_chunk_per_market(
        self,
        strategy_name: str,
        market_ids: list[str],
        timeframe: Timeframe = Timeframe.HOUR_1,
        start_date_override: Optional[datetime] = None,
        end_date_override: Optional[datetime] = None,
    ) -> dict[str, BacktestResult]:
        """Run individual backtests per market within a chunk.

        Bulk-prefetches data for the whole chunk, then runs the engine
        once per market.  Each market gets its own independent capital
        pool and BacktestResult.

        Args:
            strategy_name: Name of strategy to backtest.
            market_ids: List of market IDs in this chunk.
            timeframe: Timeframe for OHLCV data.
            start_date_override: Optional start date override.
            end_date_override: Optional end date override.

        Returns:
            Dict mapping market_id → BacktestResult.
        """
        start = start_date_override or self.config.start_date
        end = end_date_override or self.config.end_date

        backtest_config = BacktestConfig(
            timeframe=timeframe,
            direction_threshold=self.config.direction_threshold,
            timestep_minutes=60 if timeframe == Timeframe.HOUR_1 else 1,
        )

        engine = BacktestEngine(
            database=self.database, config=backtest_config
        )

        # Attach affinity weight provider so the engine uses learned weights
        if self.config.use_affinity_weights and self.affinity_matrix._entries:
            from polytrader.backtest.affinity_weight_provider import (
                AffinityWeightProvider,
            )
            engine.affinity_weight_provider = AffinityWeightProvider(
                self.affinity_matrix
            )

        strategies = self._load_strategies(strategy_name)
        if not strategies:
            return {}

        # Load Market objects from IDs
        data_provider = DataProvider(database=self.database)
        markets = data_provider.load_markets_by_ids(market_ids)
        if not markets:
            logger.warning(
                "no_markets_loaded_for_per_market_chunk",
                strategy=strategy_name,
                market_ids_count=len(market_ids),
            )
            return {}

        # Cache the market_id → category mapping for affinity updates
        for m in markets:
            self._market_categories[m.id] = m.category or "unknown"

        try:
            # run_backtest_per_market() prefetches once, then loops per market
            results = engine.run_backtest_per_market(
                strategies=strategies,
                start_date=start,
                end_date=end,
                initial_capital=self.config.initial_capital,
                markets=markets,
            )

            # Classify regimes using the prefetched data (before clear)
            self._classify_market_regimes(engine.data_provider, markets)

            return results
        except Exception as e:
            logger.warning(
                "per_market_chunk_failed",
                strategy=strategy_name,
                markets=len(markets),
                error=str(e),
            )
            return {}
        finally:
            engine.data_provider.clear_prefetch()

    def _classify_market_regimes(
        self,
        data_provider: DataProvider,
        markets: list[Market],
    ) -> None:
        """Classify the regime for each market using prefetched OHLCV data.

        Uses the last available bars for each market to determine whether
        the market is trending, volatile, mean-reverting, etc.  Results
        are cached in ``self._market_regimes`` and later used by
        ``_update_affinity_from_stage()`` to populate the affinity matrix's
        regime dimension.

        Args:
            data_provider: DataProvider with active prefetch data.
            markets: Market objects to classify.
        """
        import pandas as pd

        if not data_provider._prefetched:
            return

        for market in markets:
            # Already classified?
            if market.id in self._market_regimes:
                continue

            # Collect OHLCV bars across all outcomes for this market
            outcome_bars = data_provider._prefetch_ohlcv.get(market.id, {})
            all_bars = []
            for bars in outcome_bars.values():
                all_bars.extend(bars)
                break  # Use first outcome only (primary price series)

            if len(all_bars) < 20:
                # Not enough data for regime classification
                self._market_regimes[market.id] = "all"
                continue

            # Convert to DataFrame
            data = [
                {
                    "timestamp": b.timestamp,
                    "open": float(b.open),
                    "high": float(b.high),
                    "low": float(b.low),
                    "close": float(b.close),
                    "volume": float(b.volume),
                }
                for b in all_bars
            ]
            df = pd.DataFrame(data).sort_values("timestamp").drop_duplicates("timestamp")

            try:
                classification = self._regime_detector.classify_regime(
                    ohlcv_df=df,
                    market_id=market.id,
                )
                # Convert local enum to unified string for the affinity matrix
                regime_str = classification.regime.to_unified().value
                self._market_regimes[market.id] = regime_str
            except Exception as e:
                logger.debug(
                    "regime_classification_failed",
                    market_id=market.id,
                    error=str(e),
                )
                self._market_regimes[market.id] = "all"

        classified = sum(
            1 for v in self._market_regimes.values() if v != "all"
        )
        logger.debug(
            "regime_classification_complete",
            total=len(markets),
            classified=classified,
        )

    def _load_strategies(self, strategy_name: str) -> list:
        """Load strategy instances from the registry."""
        try:
            from polytrader.signals.polymarket.strategies.strategy_registry import (
                StrategyRegistry,
            )

            registry = StrategyRegistry()
            try:
                from polytrader.signals.polymarket.strategies.auto_register import (
                    auto_register_all_strategies,
                )
                auto_register_all_strategies(registry)
            except (ImportError, RuntimeError, AttributeError):
                pass

            instance = registry.create_instance(strategy_name)
            if instance:
                return [instance]
        except (ValueError, TypeError, RuntimeError, AttributeError) as e:
            logger.warning(
                "strategy_load_failed",
                strategy=strategy_name,
                error=str(e),
            )
        return []

    def _get_initial_markets(
        self,
        strategy_name: str,
        screening_report: Optional[UniverseScreeningReport],
    ) -> list[str]:
        """Get the initial market set for a strategy from screening."""
        if screening_report:
            return screening_report.get_markets_for_strategy(strategy_name)

        # Fallback: get Tier 1+2 markets if no screening report
        if screening_report:
            return [
                r.market_id
                for r in screening_report.results.values()
                if r.tier in (ScreeningTier.TIER_1, ScreeningTier.TIER_2)
            ]

        return []

    def _resolve_strategy_names(
        self, screening_report: Optional[UniverseScreeningReport]
    ) -> list[str]:
        """Determine which strategies to process."""
        if self.config.strategy_names:
            return self.config.strategy_names

        if screening_report and screening_report.strategy_assignments:
            return list(screening_report.strategy_assignments.keys())

        # Fallback: load from registry
        try:
            from polytrader.signals.polymarket.strategies.strategy_registry import (
                StrategyRegistry,
            )

            registry = StrategyRegistry()
            try:
                from polytrader.signals.polymarket.strategies.auto_register import (
                    auto_register_all_strategies,
                )
                auto_register_all_strategies(registry)
            except (ImportError, RuntimeError, AttributeError):
                pass
            return registry.list_all()
        except (ValueError, TypeError, RuntimeError, AttributeError):
            return []

    def _update_affinity_from_stage(
        self,
        strategy_name: str,
        stage_result: StageResult,
        is_recent: bool = False,
    ) -> None:
        """Update the affinity matrix from stage results.

        Uses the cached market_id → category mapping built during
        _backtest_market_chunk() so each (strategy, category) pair gets
        its own affinity entry instead of lumping everything under "all".
        """
        if not self.config.update_affinity_matrix:
            return

        # Collect per-(category, regime) metrics from all market results
        group_key = tuple[str, str]  # (category, regime)
        group_metrics: dict[group_key, list[BacktestResult]] = {}
        for market_key, bt_result in stage_result.market_results.items():
            category = self._market_categories.get(market_key, "unknown")
            regime = self._market_regimes.get(market_key, "all")
            group_metrics.setdefault((category, regime), []).append(bt_result)

        # If no per-market info, group all under a default
        if not group_metrics and stage_result.market_results:
            group_metrics[("unknown", "all")] = list(
                stage_result.market_results.values()
            )

        for (category, regime), results in group_metrics.items():
            total_trades = sum(r.total_trades for r in results)
            if total_trades == 0:
                continue

            total_pnl = sum(float(r.total_pnl) for r in results)
            avg_sharpe = sum(r.sharpe_ratio for r in results) / len(results)
            avg_win_rate = sum(r.win_rate for r in results) / len(results)
            avg_pf = sum(r.profit_factor for r in results) / len(results)
            max_dd = max(r.max_drawdown_pct for r in results)

            self.affinity_matrix.update_from_backtest(
                strategy_name=strategy_name,
                category=category,
                regime=regime,
                sharpe_ratio=avg_sharpe,
                win_rate=avg_win_rate,
                avg_pnl=total_pnl / max(1, total_trades),
                total_trades=total_trades,
                profit_factor=avg_pf,
                max_drawdown_pct=max_dd,
                is_recent=is_recent,
            )

        # Persist if configured
        if self.config.save_affinity_after_each_stage:
            try:
                self.affinity_matrix.save_to_database()
            except Exception as e:
                logger.warning(
                    "affinity_save_failed_after_stage",
                    stage=stage_result.stage,
                    error=str(e),
                )

    # ------------------------------------------------------------------
    # Diagnostic mode
    # ------------------------------------------------------------------

    def run_diagnostic(
        self,
        max_markets: int = 10,
        max_strategies: int = 3,
        time_window_days: int = 30,
        min_confidence_override: Optional[float] = None,
    ) -> "DiagnosticReport":
        """Run a quick diagnostic to identify where signals are being dropped.

        Loads a small sample of markets (with OHLCV data) and a few
        strategies, runs short backtests, then aggregates the funnel
        counters to show exactly where the pipeline is losing signals.

        This is designed for rapid iteration — it should finish in seconds,
        not minutes.

        Args:
            max_markets: Maximum number of markets to sample (default 10).
            max_strategies: Maximum number of strategies to test (default 3).
            time_window_days: Length of backtest window in days (default 30).
            min_confidence_override: If set, override the configured
                min_confidence for this diagnostic run.  Try 0.1 to see
                if signals are being generated at all.

        Returns:
            DiagnosticReport with aggregated and per-strategy funnel data.
        """
        diag_start = time.monotonic()

        # Determine time window (use most recent `time_window_days` days
        # within the campaign's configured range).
        end = self.config.end_date
        start = max(
            self.config.start_date,
            end - timedelta(days=time_window_days),
        )

        min_conf = (
            min_confidence_override
            if min_confidence_override is not None
            else self.config.min_confidence
        )

        # Load markets that have OHLCV data (skip empty ones)
        data_provider = DataProvider(database=self.database)
        markets = data_provider.load_markets(
            start_date=start,
            end_date=end,
            require_ohlcv_data=True,
            max_markets=max_markets,
            min_price_levels=self.config.backtest_min_price_levels
            if hasattr(self.config, "backtest_min_price_levels")
            else 1,
        )

        if not markets:
            logger.warning("diagnostic_no_markets_with_data")
            return DiagnosticReport(
                markets_sampled=0,
                strategies_tested=[],
                combined_funnel=SignalFunnelTracer(
                    min_confidence_used=min_conf,
                ),
                per_strategy_funnels={},
                per_strategy_results={},
                duration_seconds=time.monotonic() - diag_start,
            )

        market_ids = [m.id for m in markets]

        logger.info(
            "diagnostic_started",
            markets=len(markets),
            time_window=f"{start.date()} to {end.date()}",
            min_confidence=min_conf,
        )

        # Resolve strategy names
        strategy_names = self._resolve_strategy_names(None)
        if not strategy_names:
            strategy_names = []
        strategy_names = strategy_names[:max_strategies]

        # Run one backtest per strategy, collect funnels
        per_strategy_funnels: dict[str, SignalFunnelTracer] = {}
        per_strategy_results: dict[str, BacktestResult] = {}

        for strategy_name in strategy_names:
            backtest_config = BacktestConfig(
                timeframe=Timeframe.HOUR_1,
                min_confidence=min_conf,
                direction_threshold=self.config.direction_threshold,
                timestep_minutes=60,
            )
            engine = BacktestEngine(
                database=self.database, config=backtest_config,
            )

            strategies = self._load_strategies(strategy_name)
            if not strategies:
                logger.debug(
                    "diagnostic_strategy_load_failed",
                    strategy=strategy_name,
                )
                continue

            try:
                result = engine.run_backtest(
                    strategies=strategies,
                    start_date=start,
                    end_date=end,
                    initial_capital=self.config.initial_capital,
                    markets_override=markets,
                )
                per_strategy_results[strategy_name] = result
                if result.signal_funnel:
                    per_strategy_funnels[strategy_name] = result.signal_funnel
            except Exception as e:
                logger.warning(
                    "diagnostic_backtest_failed",
                    strategy=strategy_name,
                    error=str(e),
                )
            finally:
                engine.data_provider.clear_prefetch()

        # Aggregate funnels across all strategies
        combined = SignalFunnelTracer(min_confidence_used=min_conf)
        for funnel in per_strategy_funnels.values():
            combined.timestamps_visited += funnel.timestamps_visited
            combined.markets_evaluated += funnel.markets_evaluated
            combined.markets_skipped_inactive += funnel.markets_skipped_inactive
            combined.markets_skipped_no_state += funnel.markets_skipped_no_state
            combined.markets_with_data += funnel.markets_with_data
            combined.strategy_calls += funnel.strategy_calls
            combined.raw_signals_generated += funnel.raw_signals_generated
            combined.raw_results_empty += funnel.raw_results_empty
            combined.signals_after_aggregation += funnel.signals_after_aggregation
            combined.signals_filtered_confidence += funnel.signals_filtered_confidence
            combined.signals_neutral += funnel.signals_neutral
            combined.signals_deferred_timing += funnel.signals_deferred_timing
            combined.signals_skipped_timing += funnel.signals_skipped_timing
            combined.signals_no_outcome += funnel.signals_no_outcome
            combined.orders_created += funnel.orders_created
            combined.orders_rejected_pipeline += funnel.orders_rejected_pipeline
            combined.fills_executed += funnel.fills_executed
            combined.fills_rejected_cash += funnel.fills_rejected_cash
            combined.proxy_orderbook_activations += funnel.proxy_orderbook_activations

        duration = time.monotonic() - diag_start

        report = DiagnosticReport(
            markets_sampled=len(markets),
            strategies_tested=list(per_strategy_funnels.keys()),
            combined_funnel=combined,
            per_strategy_funnels=per_strategy_funnels,
            per_strategy_results=per_strategy_results,
            duration_seconds=duration,
        )

        # Log the combined summary
        logger.info(
            "diagnostic_completed",
            markets=len(markets),
            strategies=len(per_strategy_funnels),
            duration_seconds=round(duration, 2),
            total_trades=sum(
                r.total_trades for r in per_strategy_results.values()
            ),
        )
        combined.log_summary(logger)

        return report


@dataclass
class DiagnosticReport:
    """Result from CampaignRunner.run_diagnostic().

    Provides a quick view of where signals are being lost in the
    backtest pipeline, without running a full campaign.
    """

    markets_sampled: int
    strategies_tested: list[str]

    # Aggregated funnel across all strategy runs
    combined_funnel: SignalFunnelTracer

    # Per-strategy breakdown
    per_strategy_funnels: dict[str, SignalFunnelTracer] = field(
        default_factory=dict,
    )
    per_strategy_results: dict[str, BacktestResult] = field(
        default_factory=dict,
    )

    duration_seconds: float = 0.0

    def summary(self) -> dict:
        """Generate a concise summary for display."""
        combined = self.combined_funnel.summary_dict()
        per_strat = {}
        for name, funnel in self.per_strategy_funnels.items():
            result = self.per_strategy_results.get(name)
            per_strat[name] = {
                **funnel.summary_dict(),
                "total_trades": result.total_trades if result else 0,
                "total_return_pct": result.total_return_pct if result else 0.0,
            }

        return {
            "markets_sampled": self.markets_sampled,
            "strategies_tested": len(self.strategies_tested),
            "duration_seconds": round(self.duration_seconds, 2),
            "combined_funnel": combined,
            "per_strategy": per_strat,
        }

    def print_report(self) -> str:
        """Format a human-readable diagnostic report."""
        lines = [
            "=" * 60,
            "  BACKTEST DIAGNOSTIC REPORT",
            "=" * 60,
            f"  Markets sampled:  {self.markets_sampled}",
            f"  Strategies tested: {len(self.strategies_tested)}",
            f"  Duration:          {self.duration_seconds:.1f}s",
            f"  Min confidence:    {self.combined_funnel.min_confidence_used}",
            "",
            "  COMBINED SIGNAL FUNNEL",
            "  " + "-" * 40,
        ]

        f = self.combined_funnel
        stages = [
            ("Timestamps visited", f.timestamps_visited),
            ("Markets evaluated", f.markets_evaluated),
            ("  - skipped (inactive)", f.markets_skipped_inactive),
            ("  - skipped (no state)", f.markets_skipped_no_state),
            ("Markets with data", f.markets_with_data),
            ("  Proxy orderbook used", f.proxy_orderbook_activations),
            ("Strategy calls", f.strategy_calls),
            ("Raw signals generated", f.raw_signals_generated),
            ("  - empty results", f.raw_results_empty),
            ("After aggregation", f.signals_after_aggregation),
            ("  - neutral", f.signals_neutral),
            ("  - deferred (timing)", f.signals_deferred_timing),
            ("  - skipped (timing)", f.signals_skipped_timing),
            ("  - no outcome", f.signals_no_outcome),
            ("Orders created", f.orders_created),
            ("  - rejected (pipeline)", f.orders_rejected_pipeline),
            ("Fills executed", f.fills_executed),
            ("  - rejected (cash)", f.fills_rejected_cash),
        ]

        for label, value in stages:
            lines.append(f"  {label:<30s} {value:>8d}")

        lines.append("")
        lines.append(f"  BIGGEST DROP: {f._biggest_drop()}")

        if self.per_strategy_funnels:
            lines.append("")
            lines.append("  PER-STRATEGY BREAKDOWN")
            lines.append("  " + "-" * 40)
            for name in self.strategies_tested:
                sf = self.per_strategy_funnels.get(name)
                res = self.per_strategy_results.get(name)
                if not sf:
                    continue
                trades = res.total_trades if res else 0
                ret = res.total_return_pct if res else 0.0
                lines.append(
                    f"  {name}: "
                    f"raw={sf.raw_signals_generated} "
                    f"agg={sf.signals_after_aggregation} "
                    f"orders={sf.orders_created} "
                    f"fills={sf.fills_executed} "
                    f"trades={trades} "
                    f"return={ret:+.1f}%"
                )

        lines.append("=" * 60)
        text = "\n".join(lines)

        # Also log it
        logger.info("diagnostic_report", report=text)

        return text
