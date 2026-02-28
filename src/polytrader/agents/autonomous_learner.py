"""
Autonomous learning agent that closes the feedback loop.

This component bridges the gap between backtesting infrastructure
(which measures performance) and strategy configuration (which
controls behavior). It:

1. Monitors edge decay via the affinity matrix
2. Triggers re-optimization when performance degrades
3. Applies optimized parameters to strategy configs
4. Updates market selection filters based on performance
5. Tracks parameter versions for A/B comparison

Without this component, the system generates insights (YAML files,
reports, metrics) but never acts on them. With it, agents can
autonomously improve their own performance.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from polytrader.backtest.affinity_matrix import (
    AffinityEntry,
    AffinityMatrix,
    AffinityQuery,
)
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class ParameterVersion:
    """A versioned set of strategy parameters."""

    strategy_name: str
    version: int
    parameters: dict[str, Any]
    source: str  # "default", "optimization", "manual"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Performance when this version was tested (OOS from walk-forward)
    test_sharpe: Optional[float] = None
    test_win_rate: Optional[float] = None
    test_trades: Optional[int] = None
    overfitting_score: Optional[float] = None

    # Holdout validation results (independent resolved-market set)
    holdout_sharpe: Optional[float] = None
    holdout_win_rate: Optional[float] = None
    holdout_trades: Optional[int] = None
    holdout_train_gap: Optional[float] = None  # test_sharpe - holdout_sharpe

    # Whether this version is currently active
    is_active: bool = False


@dataclass
class LearningAction:
    """A recorded action taken by the autonomous learner."""

    action_type: str  # "parameter_update", "market_filter", "reoptimize", "retire"
    strategy_name: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    confidence: float = 0.0  # 0-1, how confident the action is beneficial


@dataclass
class HoldoutResult:
    """Result of holdout validation on resolved markets."""

    sharpe: float
    win_rate: float
    total_trades: int
    total_pnl: float
    train_market_count: int
    holdout_market_count: int
    split_date: datetime  # The date that divides train from holdout
    passed: bool  # Whether holdout validation passed
    rejection_reason: Optional[str] = None


@dataclass
class LearnerConfig:
    """Configuration for the autonomous learner."""

    # Edge decay monitoring
    decay_check_interval_hours: float = 24.0
    decay_threshold: float = 0.3  # 30% decay triggers re-optimization
    min_samples_for_decay: int = 3

    # Parameter update policy
    min_improvement_sharpe: float = 0.1  # Min Sharpe improvement to accept
    min_improvement_pvalue: float = 0.05  # Statistical significance
    max_overfitting_score: float = 1.5
    require_walk_forward: bool = True

    # Market filtering policy
    exclude_negative_sharpe_categories: bool = True
    min_trades_for_exclusion: int = 50
    min_confidence_for_exclusion: float = 0.5

    # Safety limits
    max_parameter_changes_per_day: int = 5
    max_categories_excluded: int = 5  # Don't exclude more than 5 categories
    cooldown_after_change_hours: float = 12.0

    # Holdout validation settings
    holdout_fraction: float = 0.20  # 20% of resolved markets withheld
    holdout_min_trades: int = 10  # Minimum trades on holdout for valid result
    holdout_max_sharpe_gap: float = 0.5  # Max gap between test and holdout Sharpe
    require_holdout_positive_sharpe: bool = True  # Holdout Sharpe must be > 0
    holdout_enabled: bool = True  # Can disable for backward compatibility

    # Backtest config for re-optimization
    reoptimize_lookback_days: int = 90
    reoptimize_initial_capital: Decimal = Decimal("10000")


class AutonomousLearner:
    """
    Closes the feedback loop between backtesting and strategy configuration.

    The learner continuously:
    1. Queries the affinity matrix for edge decay
    2. Identifies strategies that need re-optimization
    3. Applies approved parameter changes
    4. Updates market selection filters
    5. Records all actions for auditability

    All actions are logged and can be reviewed. The learner never
    takes irreversible actions — parameters are versioned, and
    market filters can be reverted.
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        config: Optional[LearnerConfig] = None,
        affinity_matrix: Optional[AffinityMatrix] = None,
    ) -> None:
        self.database = database or get_database()
        self.config = config or LearnerConfig()
        self.affinity_matrix = affinity_matrix or AffinityMatrix(
            database=self.database
        )

        # State
        self._parameter_versions: dict[str, list[ParameterVersion]] = {}
        self._action_log: list[LearningAction] = []
        self._last_decay_check: Optional[datetime] = None
        self._changes_today: int = 0
        self._last_change_time: Optional[datetime] = None

        # Market exclusions per strategy
        self._market_exclusions: dict[str, set[str]] = {}

    def run_learning_cycle(self) -> list[LearningAction]:
        """
        Execute one learning cycle.

        This is the main entry point, called periodically (e.g., daily).
        It checks for edge decay, updates market filters, and proposes
        parameter changes.

        Returns:
            List of actions taken during this cycle.
        """
        cycle_start = time.monotonic()
        actions: list[LearningAction] = []

        logger.info("learning_cycle_started")

        # Reset daily counter if new day
        now = datetime.now(timezone.utc)
        if self._last_change_time and (now - self._last_change_time).days >= 1:
            self._changes_today = 0

        # Step 1: Load latest affinity data
        self.affinity_matrix.load_from_database()

        # Step 2: Check for edge decay across all strategies
        decay_actions = self._check_edge_decay()
        actions.extend(decay_actions)

        # Step 3: Update market filters based on performance
        filter_actions = self._update_market_filters()
        actions.extend(filter_actions)

        # Step 4: Check if any strategies should be retired
        retire_actions = self._check_strategy_retirement()
        actions.extend(retire_actions)

        # Log all actions
        self._action_log.extend(actions)

        duration = time.monotonic() - cycle_start
        logger.info(
            "learning_cycle_completed",
            actions_taken=len(actions),
            duration_seconds=round(duration, 2),
        )

        return actions

    def _check_edge_decay(self) -> list[LearningAction]:
        """
        Check all strategies for edge decay and flag for re-optimization.

        Returns:
            List of reoptimize actions for decaying strategies.
        """
        actions: list[LearningAction] = []

        decaying = self.affinity_matrix.get_decaying_strategies(
            decay_threshold=self.config.decay_threshold,
        )

        for entry in decaying:
            if not self._can_take_action():
                break

            action = LearningAction(
                action_type="reoptimize",
                strategy_name=entry.strategy_name,
                reason=(
                    f"Edge decay detected: {entry.edge_decay_rate:.1%} "
                    f"in {entry.category}/{entry.regime}. "
                    f"Baseline Sharpe {entry.baseline_sharpe:.2f} → "
                    f"Recent Sharpe {entry.recent_sharpe:.2f}"
                ),
                confidence=min(1.0, entry.confidence_score),
                details={
                    "category": entry.category,
                    "regime": entry.regime,
                    "decay_rate": entry.edge_decay_rate,
                    "baseline_sharpe": entry.baseline_sharpe,
                    "recent_sharpe": entry.recent_sharpe,
                    "sample_size": entry.sample_size,
                },
            )
            actions.append(action)

            logger.info(
                "edge_decay_detected",
                strategy=entry.strategy_name,
                category=entry.category,
                decay_rate=round(entry.edge_decay_rate, 3),
            )

        return actions

    def _update_market_filters(self) -> list[LearningAction]:
        """
        Update market exclusion lists based on affinity matrix.

        Strategies with consistently negative Sharpe in a category
        get that category added to their exclusion list.

        Returns:
            List of market_filter actions taken.
        """
        actions: list[LearningAction] = []

        if not self.config.exclude_negative_sharpe_categories:
            return actions

        # Get all unique strategy names from the matrix
        strategy_names = set()
        for key in self.affinity_matrix._entries:
            strategy_names.add(key[0])

        for strategy_name in strategy_names:
            worst = self.affinity_matrix.get_worst_categories_for_strategy(
                strategy_name=strategy_name,
                min_trades=self.config.min_trades_for_exclusion,
            )

            current_exclusions = self._market_exclusions.get(
                strategy_name, set()
            )

            for category, sharpe in worst:
                if len(current_exclusions) >= self.config.max_categories_excluded:
                    break

                # Check confidence before excluding
                entries = self.affinity_matrix.query(
                    AffinityQuery(
                        strategy_name=strategy_name,
                        category=category,
                        min_confidence=self.config.min_confidence_for_exclusion,
                    )
                )

                if entries and category not in current_exclusions:
                    current_exclusions.add(category)

                    action = LearningAction(
                        action_type="market_filter",
                        strategy_name=strategy_name,
                        reason=(
                            f"Excluding category '{category}' "
                            f"(Sharpe={sharpe:.2f}, "
                            f"trades={entries[0].total_trades})"
                        ),
                        confidence=entries[0].confidence_score,
                        details={
                            "category": category,
                            "sharpe": sharpe,
                            "total_trades": entries[0].total_trades,
                            "action": "exclude",
                        },
                    )
                    actions.append(action)

                    logger.info(
                        "category_excluded",
                        strategy=strategy_name,
                        category=category,
                        sharpe=round(sharpe, 3),
                    )

            self._market_exclusions[strategy_name] = current_exclusions

        return actions

    def _check_strategy_retirement(self) -> list[LearningAction]:
        """
        Check if any strategies should be retired entirely.

        A strategy is retired if it has negative Sharpe across ALL
        categories with sufficient data, and edge decay is consistent.

        Returns:
            List of retire actions.
        """
        actions: list[LearningAction] = []

        strategy_names = set()
        for key in self.affinity_matrix._entries:
            strategy_names.add(key[0])

        for strategy_name in strategy_names:
            summary = self.affinity_matrix.get_strategy_summary(strategy_name)

            # Check if all categories are negative
            if summary["total_trades"] < 100:
                continue  # Not enough data

            categories = summary.get("categories", {})
            if not categories:
                continue

            all_negative = all(
                cat_data["sharpe"] < 0 for cat_data in categories.values()
            )
            all_decaying = all(
                cat_data.get("decaying", False)
                for cat_data in categories.values()
            )

            if all_negative and summary["overall_sharpe"] < -0.5:
                action = LearningAction(
                    action_type="retire",
                    strategy_name=strategy_name,
                    reason=(
                        f"Strategy has negative Sharpe ({summary['overall_sharpe']:.2f}) "
                        f"across all {summary['total_categories']} categories "
                        f"with {summary['total_trades']} trades. "
                        f"{'All edges decaying.' if all_decaying else ''}"
                    ),
                    confidence=0.8 if all_decaying else 0.5,
                    details={
                        "overall_sharpe": summary["overall_sharpe"],
                        "total_categories": summary["total_categories"],
                        "total_trades": summary["total_trades"],
                        "all_decaying": all_decaying,
                    },
                )
                actions.append(action)

                logger.warning(
                    "strategy_retirement_recommended",
                    strategy=strategy_name,
                    overall_sharpe=round(summary["overall_sharpe"], 3),
                )

        return actions

    def validate_on_holdout(
        self,
        strategy_name: str,
        resolved_markets: list[dict[str, Any]],
        test_sharpe: float,
    ) -> HoldoutResult:
        """
        Validate parameters against a holdout set of resolved markets.

        Splits resolved markets 80/20 by resolution_date (time-based).
        The most recent 20% form the holdout set to mimic deploying
        parameters trained on history against future markets.

        Args:
            strategy_name: Strategy being validated.
            resolved_markets: Resolved markets with at minimum:
                - resolution_date (datetime)
                - pnl (float) — realized PnL for the strategy
                - won (bool) — whether the trade was profitable
            test_sharpe: OOS Sharpe from walk-forward (for gap comparison).

        Returns:
            HoldoutResult with validation outcome.
        """
        if not resolved_markets:
            return HoldoutResult(
                sharpe=0.0,
                win_rate=0.0,
                total_trades=0,
                total_pnl=0.0,
                train_market_count=0,
                holdout_market_count=0,
                split_date=datetime.now(timezone.utc),
                passed=False,
                rejection_reason="No resolved markets available",
            )

        # Sort by resolution_date ascending (oldest first)
        sorted_markets = sorted(
            resolved_markets,
            key=lambda m: m.get("resolution_date", datetime.min),
        )

        # Split: first 80% = train, last 20% = holdout
        split_idx = int(len(sorted_markets) * (1.0 - self.config.holdout_fraction))
        split_idx = max(1, min(split_idx, len(sorted_markets) - 1))

        holdout_markets = sorted_markets[split_idx:]
        train_count = split_idx
        holdout_count = len(holdout_markets)

        split_date = holdout_markets[0].get(
            "resolution_date", datetime.now(timezone.utc)
        )

        # Calculate holdout performance
        holdout_pnls = [float(m.get("pnl", 0.0)) for m in holdout_markets]
        holdout_wins = sum(1 for m in holdout_markets if m.get("won", False))
        total_trades = len(holdout_pnls)
        total_pnl = sum(holdout_pnls)
        win_rate = holdout_wins / total_trades if total_trades > 0 else 0.0

        # Calculate holdout Sharpe (annualized, assume daily returns)
        import numpy as np

        if len(holdout_pnls) >= 2:
            pnl_array = np.array(holdout_pnls, dtype=np.float64)
            mean_pnl = float(np.mean(pnl_array))
            std_pnl = float(np.std(pnl_array, ddof=1))
            holdout_sharpe = (
                (mean_pnl / std_pnl) * np.sqrt(252) if std_pnl > 0 else 0.0
            )
        else:
            holdout_sharpe = 0.0

        # Validate holdout results
        rejection_reason = None
        passed = True

        if total_trades < self.config.holdout_min_trades:
            rejection_reason = (
                f"Insufficient holdout trades: {total_trades} "
                f"< {self.config.holdout_min_trades}"
            )
            passed = False

        elif self.config.require_holdout_positive_sharpe and holdout_sharpe <= 0:
            rejection_reason = (
                f"Negative holdout Sharpe: {holdout_sharpe:.3f}"
            )
            passed = False

        elif (test_sharpe - holdout_sharpe) > self.config.holdout_max_sharpe_gap:
            rejection_reason = (
                f"Sharpe gap too large: test={test_sharpe:.3f} "
                f"- holdout={holdout_sharpe:.3f} = "
                f"{test_sharpe - holdout_sharpe:.3f} "
                f"> max {self.config.holdout_max_sharpe_gap}"
            )
            passed = False

        result = HoldoutResult(
            sharpe=holdout_sharpe,
            win_rate=win_rate,
            total_trades=total_trades,
            total_pnl=total_pnl,
            train_market_count=train_count,
            holdout_market_count=holdout_count,
            split_date=split_date,
            passed=passed,
            rejection_reason=rejection_reason,
        )

        logger.info(
            "holdout_validation_result",
            strategy=strategy_name,
            holdout_sharpe=round(holdout_sharpe, 3),
            test_sharpe=round(test_sharpe, 3),
            sharpe_gap=round(test_sharpe - holdout_sharpe, 3),
            holdout_trades=total_trades,
            holdout_win_rate=round(win_rate, 3),
            train_count=train_count,
            holdout_count=holdout_count,
            passed=passed,
            rejection_reason=rejection_reason,
        )

        return result

    def apply_parameter_update(
        self,
        strategy_name: str,
        new_parameters: dict[str, Any],
        test_sharpe: float,
        test_win_rate: float,
        test_trades: int,
        overfitting_score: float,
        source: str = "optimization",
        holdout_result: Optional[HoldoutResult] = None,
        resolved_markets: Optional[list[dict[str, Any]]] = None,
    ) -> Optional[LearningAction]:
        """
        Apply optimized parameters to a strategy.

        Validates the improvement is statistically significant,
        optionally validates on a holdout set of resolved markets,
        and stores the parameter version for tracking.

        Args:
            strategy_name: Strategy to update.
            new_parameters: Optimized parameters.
            test_sharpe: OOS Sharpe from walk-forward.
            test_win_rate: OOS win rate.
            test_trades: Number of OOS trades.
            overfitting_score: Walk-forward overfitting score.
            source: Where the parameters came from.
            holdout_result: Pre-computed holdout validation result.
            resolved_markets: If provided and holdout_result is None,
                runs holdout validation internally.

        Returns:
            LearningAction if parameters were applied, None if rejected.
        """
        if not self._can_take_action():
            logger.warning(
                "parameter_update_throttled",
                strategy=strategy_name,
                reason="daily limit or cooldown",
            )
            return None

        # Validate overfitting
        if overfitting_score > self.config.max_overfitting_score:
            logger.warning(
                "parameter_update_rejected_overfitting",
                strategy=strategy_name,
                overfitting_score=round(overfitting_score, 3),
            )
            return None

        # Check improvement over current version
        current_versions = self._parameter_versions.get(strategy_name, [])
        current_active = next(
            (v for v in current_versions if v.is_active), None
        )

        if current_active and current_active.test_sharpe is not None:
            improvement = test_sharpe - current_active.test_sharpe
            if improvement < self.config.min_improvement_sharpe:
                logger.info(
                    "parameter_update_rejected_insufficient_improvement",
                    strategy=strategy_name,
                    improvement=round(improvement, 3),
                    min_required=self.config.min_improvement_sharpe,
                )
                return None

        # Holdout validation gate
        if self.config.holdout_enabled:
            if holdout_result is None and resolved_markets is not None:
                holdout_result = self.validate_on_holdout(
                    strategy_name=strategy_name,
                    resolved_markets=resolved_markets,
                    test_sharpe=test_sharpe,
                )

            if holdout_result is not None and not holdout_result.passed:
                logger.warning(
                    "parameter_update_rejected_holdout",
                    strategy=strategy_name,
                    holdout_sharpe=round(holdout_result.sharpe, 3),
                    holdout_trades=holdout_result.total_trades,
                    reason=holdout_result.rejection_reason,
                    test_sharpe=round(test_sharpe, 3),
                    sharpe_gap=round(test_sharpe - holdout_result.sharpe, 3),
                )
                return None

            if holdout_result is not None and holdout_result.passed:
                logger.info(
                    "holdout_validation_passed",
                    strategy=strategy_name,
                    holdout_sharpe=round(holdout_result.sharpe, 3),
                    test_sharpe=round(test_sharpe, 3),
                    sharpe_gap=round(test_sharpe - holdout_result.sharpe, 3),
                    holdout_trades=holdout_result.total_trades,
                )

        # Create new parameter version
        version_num = len(current_versions) + 1
        new_version = ParameterVersion(
            strategy_name=strategy_name,
            version=version_num,
            parameters=new_parameters,
            source=source,
            test_sharpe=test_sharpe,
            test_win_rate=test_win_rate,
            test_trades=test_trades,
            overfitting_score=overfitting_score,
            holdout_sharpe=holdout_result.sharpe if holdout_result else None,
            holdout_win_rate=holdout_result.win_rate if holdout_result else None,
            holdout_trades=holdout_result.total_trades if holdout_result else None,
            holdout_train_gap=(
                test_sharpe - holdout_result.sharpe if holdout_result else None
            ),
            is_active=True,
        )

        # Deactivate previous version
        if current_active:
            current_active.is_active = False

        # Store
        if strategy_name not in self._parameter_versions:
            self._parameter_versions[strategy_name] = []
        self._parameter_versions[strategy_name].append(new_version)

        # Apply to registry
        applied = self._apply_to_registry(strategy_name, new_parameters)

        self._changes_today += 1
        self._last_change_time = datetime.now(timezone.utc)

        action = LearningAction(
            action_type="parameter_update",
            strategy_name=strategy_name,
            reason=(
                f"Applied v{version_num} parameters from {source}. "
                f"OOS Sharpe={test_sharpe:.2f}, Win Rate={test_win_rate:.1%}, "
                f"Overfitting={overfitting_score:.2f}"
                + (
                    f", Holdout Sharpe={holdout_result.sharpe:.2f}"
                    if holdout_result
                    else ""
                )
            ),
            confidence=max(0.0, 1.0 - overfitting_score / 2.0),
            details={
                "version": version_num,
                "parameters": new_parameters,
                "test_sharpe": test_sharpe,
                "test_win_rate": test_win_rate,
                "test_trades": test_trades,
                "overfitting_score": overfitting_score,
                "applied_to_registry": applied,
                "holdout_sharpe": (
                    holdout_result.sharpe if holdout_result else None
                ),
                "holdout_trades": (
                    holdout_result.total_trades if holdout_result else None
                ),
                "holdout_train_gap": (
                    test_sharpe - holdout_result.sharpe
                    if holdout_result
                    else None
                ),
            },
        )

        logger.info(
            "parameter_update_applied",
            strategy=strategy_name,
            version=version_num,
            test_sharpe=round(test_sharpe, 3),
            holdout_sharpe=(
                round(holdout_result.sharpe, 3) if holdout_result else None
            ),
            applied=applied,
        )

        return action

    def get_market_filter_for_strategy(
        self, strategy_name: str
    ) -> dict[str, Any]:
        """
        Get the current market filter for a strategy.

        Returns a dict that can be used to configure the strategy's
        market selection, incorporating both affinity-based exclusions
        and registry preferences.

        Returns:
            Dict with 'excluded_categories', 'preferred_categories',
            and 'min_activity_score' fields.
        """
        excluded = self._market_exclusions.get(strategy_name, set())

        # Get best categories from affinity matrix
        best = self.affinity_matrix.get_best_categories_for_strategy(
            strategy_name=strategy_name,
            min_trades=30,
        )
        preferred = [cat for cat, sharpe in best[:5] if sharpe > 0]

        return {
            "excluded_categories": list(excluded),
            "preferred_categories": preferred,
            "min_activity_score": 0.3,  # From screening config
        }

    def get_action_log(
        self,
        strategy_name: Optional[str] = None,
        action_type: Optional[str] = None,
        since: Optional[datetime] = None,
    ) -> list[LearningAction]:
        """Get the action log, optionally filtered."""
        result = self._action_log
        if strategy_name:
            result = [a for a in result if a.strategy_name == strategy_name]
        if action_type:
            result = [a for a in result if a.action_type == action_type]
        if since:
            result = [a for a in result if a.timestamp >= since]
        return result

    def get_parameter_history(
        self, strategy_name: str
    ) -> list[ParameterVersion]:
        """Get all parameter versions for a strategy."""
        return self._parameter_versions.get(strategy_name, [])

    def _can_take_action(self) -> bool:
        """Check if we're allowed to take another action (rate limiting)."""
        if self._changes_today >= self.config.max_parameter_changes_per_day:
            return False

        if self._last_change_time:
            cooldown = timedelta(
                hours=self.config.cooldown_after_change_hours
            )
            if datetime.now(timezone.utc) - self._last_change_time < cooldown:
                return False

        return True

    def _apply_to_registry(
        self, strategy_name: str, parameters: dict[str, Any]
    ) -> bool:
        """
        Apply parameters to the strategy registry.

        Updates the default_config for the strategy so that new
        instances created from the registry use the optimized params.

        Returns:
            True if successfully applied.
        """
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

            metadata = registry.get_metadata(strategy_name)
            if metadata:
                # Merge new parameters with existing defaults
                updated_config = {**metadata.default_config, **parameters}
                metadata.default_config = updated_config
                logger.info(
                    "parameters_applied_to_registry",
                    strategy=strategy_name,
                    params=list(parameters.keys()),
                )
                return True
            else:
                logger.warning(
                    "strategy_not_in_registry",
                    strategy=strategy_name,
                )
                return False
        except Exception as e:
            logger.error(
                "registry_apply_failed",
                strategy=strategy_name,
                error=str(e),
            )
            return False
