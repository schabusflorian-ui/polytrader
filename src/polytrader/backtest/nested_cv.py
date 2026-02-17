"""
Nested Cross-Validation for Backtesting.

Provides proper cross-validation for hyperparameter tuning that prevents
overfitting in parameter selection by using separate inner and outer loops.
"""

from __future__ import annotations

import gc
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Callable, Optional

import numpy as np

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.backtest.results import BacktestResult

logger = get_logger(__name__)


@dataclass
class CVFold:
    """A single cross-validation fold."""

    fold_id: int
    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    train_size: int = 0
    test_size: int = 0


@dataclass
class NestedCVResult:
    """Result of nested cross-validation."""

    outer_folds: int
    """Number of outer folds."""
    
    inner_folds: int
    """Number of inner folds."""
    
    best_params_per_fold: list[dict[str, Any]]
    """Best parameters found in each outer fold."""
    
    test_performance_per_fold: list[float]
    """Test performance in each outer fold."""
    
    mean_test_performance: float
    """Mean test performance across outer folds."""
    
    std_test_performance: float
    """Standard deviation of test performance."""
    
    selected_params: dict[str, Any]
    """Final selected parameters (most common across folds)."""
    
    overfitting_score: float
    """Difference between inner CV and outer test performance."""
    
    param_stability_score: float
    """How consistent are parameters across folds (0-1)."""
    
    warnings: list[str] = field(default_factory=list)


@dataclass
class WalkForwardFold:
    """A walk-forward validation fold."""

    fold_id: int
    train_start: datetime
    train_end: datetime
    test_start: datetime
    test_end: datetime
    purge_start: Optional[datetime] = None
    purge_end: Optional[datetime] = None


@dataclass
class PurgedKFoldResult:
    """Result of purged K-fold cross-validation."""

    n_folds: int
    purge_period_days: int
    fold_results: list[dict[str, float]]
    mean_performance: float
    std_performance: float
    overfitting_probability: float


class NestedCrossValidator:
    """Nested cross-validation for hyperparameter tuning.
    
    Uses outer loop for model evaluation and inner loop for parameter
    selection, preventing overfitting in parameter selection.
    """
    
    def __init__(
        self,
        outer_folds: int = 5,
        inner_folds: int = 3,
        purge_days: int = 0,
        embargo_days: int = 0,
        random_seed: Optional[int] = None,
    ):
        """Initialize nested CV.
        
        Args:
            outer_folds: Number of outer folds for evaluation.
            inner_folds: Number of inner folds for parameter selection.
            purge_days: Days to purge between train and test (prevents leakage).
            embargo_days: Days to embargo after test (prevents reverse leakage).
            random_seed: Seed for reproducibility.
        """
        self.outer_folds = outer_folds
        self.inner_folds = inner_folds
        self.purge_days = purge_days
        self.embargo_days = embargo_days
        self.random_seed = random_seed
        
        if random_seed is not None:
            np.random.seed(random_seed)
    
    def create_temporal_folds(
        self,
        start_date: datetime,
        end_date: datetime,
        n_folds: int,
        min_train_days: int = 30,
    ) -> list[CVFold]:
        """Create temporal cross-validation folds.
        
        Respects temporal ordering: all train data before test data.
        
        Args:
            start_date: Start of data period.
            end_date: End of data period.
            n_folds: Number of folds.
            min_train_days: Minimum training period.
        
        Returns:
            List of CV folds.
        """
        total_days = (end_date - start_date).days
        if total_days < min_train_days * 2:
            raise ValueError(f"Insufficient data: {total_days} days for {n_folds} folds")
        
        # Calculate fold sizes
        fold_size = total_days // (n_folds + 1)  # +1 because first fold is always train
        
        folds = []
        for i in range(n_folds):
            # Train: from start to current fold boundary
            train_end = start_date + timedelta(days=fold_size * (i + 1))
            train_start = start_date
            
            # Purge period
            purge_end = train_end + timedelta(days=self.purge_days)
            
            # Test: after purge to next fold boundary (or end)
            test_start = purge_end
            test_end = min(
                start_date + timedelta(days=fold_size * (i + 2)),
                end_date
            )
            
            # Skip if test period too short
            if (test_end - test_start).days < 7:
                continue
            
            folds.append(CVFold(
                fold_id=i,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
            ))
        
        logger.info(
            "temporal_folds_created",
            n_folds=len(folds),
            total_days=total_days,
            fold_size_days=fold_size,
        )
        
        return folds
    
    def create_walk_forward_folds(
        self,
        start_date: datetime,
        end_date: datetime,
        train_days: int = 90,
        test_days: int = 30,
        step_days: int = 30,
    ) -> list[WalkForwardFold]:
        """Create walk-forward validation folds.
        
        Slides a training window forward through time.
        
        Args:
            start_date: Start of data period.
            end_date: End of data period.
            train_days: Training period length.
            test_days: Test period length.
            step_days: Step size between folds.
        
        Returns:
            List of walk-forward folds.
        """
        folds = []
        fold_id = 0
        current_start = start_date
        
        while True:
            train_start = current_start
            train_end = train_start + timedelta(days=train_days)
            
            # Purge period
            purge_start = train_end
            purge_end = train_end + timedelta(days=self.purge_days)
            
            test_start = purge_end
            test_end = test_start + timedelta(days=test_days)
            
            # Stop if test end exceeds data
            if test_end > end_date:
                break
            
            folds.append(WalkForwardFold(
                fold_id=fold_id,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                purge_start=purge_start if self.purge_days > 0 else None,
                purge_end=purge_end if self.purge_days > 0 else None,
            ))
            
            fold_id += 1
            current_start += timedelta(days=step_days)
        
        logger.info(
            "walk_forward_folds_created",
            n_folds=len(folds),
            train_days=train_days,
            test_days=test_days,
            step_days=step_days,
        )
        
        return folds
    
    def run_nested_cv(
        self,
        start_date: datetime,
        end_date: datetime,
        param_space: dict[str, list[Any]],
        backtest_func: Callable[[datetime, datetime, dict], float],
        objective: str = "maximize",
    ) -> NestedCVResult:
        """Run nested cross-validation.
        
        Args:
            start_date: Start of data period.
            end_date: End of data period.
            param_space: Dict of param_name -> list of values to try.
            backtest_func: Function(train_start, train_end, params) -> metric.
            objective: 'maximize' or 'minimize'.
        
        Returns:
            Nested CV result.
        """
        # Create outer folds
        outer_folds = self.create_temporal_folds(
            start_date, end_date, self.outer_folds
        )
        
        best_params_per_fold: list[dict[str, Any]] = []
        test_performance_per_fold: list[float] = []
        inner_cv_performance: list[float] = []
        warnings: list[str] = []
        
        for outer_fold in outer_folds:
            logger.info(
                "running_outer_fold",
                fold_id=outer_fold.fold_id,
                train_end=str(outer_fold.train_end),
                test_end=str(outer_fold.test_end),
            )
            
            # Inner CV to select best parameters
            best_params, best_inner_score = self._run_inner_cv(
                outer_fold.train_start,
                outer_fold.train_end,
                param_space,
                backtest_func,
                objective,
            )
            
            inner_cv_performance.append(best_inner_score)
            best_params_per_fold.append(best_params)
            
            # Evaluate on outer test set
            test_score = backtest_func(
                outer_fold.test_start,
                outer_fold.test_end,
                best_params,
            )
            test_performance_per_fold.append(test_score)
            
            logger.info(
                "outer_fold_complete",
                fold_id=outer_fold.fold_id,
                best_params=best_params,
                inner_cv_score=best_inner_score,
                test_score=test_score,
            )

            # Force garbage collection between folds to prevent memory accumulation
            # in long-running nested CV operations
            gc.collect()

        # Calculate summary statistics
        mean_test = float(np.mean(test_performance_per_fold))
        std_test = float(np.std(test_performance_per_fold))
        mean_inner = float(np.mean(inner_cv_performance))
        
        # Overfitting score: how much worse is test vs inner CV
        overfitting_score = mean_inner - mean_test if objective == "maximize" else mean_test - mean_inner
        
        # Parameter stability: how consistent are selected parameters
        param_stability = self._calculate_param_stability(best_params_per_fold)
        
        # Select final parameters (most common or average)
        selected_params = self._select_final_params(best_params_per_fold, param_space)
        
        # Warnings
        if overfitting_score > 0.3 * abs(mean_inner):
            warnings.append(
                f"High overfitting detected: inner CV {mean_inner:.3f} vs test {mean_test:.3f}"
            )
        
        if param_stability < 0.5:
            warnings.append(
                f"Low parameter stability: {param_stability:.2f}. Parameters vary across folds."
            )
        
        result = NestedCVResult(
            outer_folds=len(outer_folds),
            inner_folds=self.inner_folds,
            best_params_per_fold=best_params_per_fold,
            test_performance_per_fold=test_performance_per_fold,
            mean_test_performance=mean_test,
            std_test_performance=std_test,
            selected_params=selected_params,
            overfitting_score=overfitting_score,
            param_stability_score=param_stability,
            warnings=warnings,
        )
        
        logger.info(
            "nested_cv_complete",
            mean_test_performance=mean_test,
            std_test_performance=std_test,
            overfitting_score=overfitting_score,
            param_stability=param_stability,
            warnings=warnings,
        )
        
        return result
    
    def _run_inner_cv(
        self,
        train_start: datetime,
        train_end: datetime,
        param_space: dict[str, list[Any]],
        backtest_func: Callable,
        objective: str,
    ) -> tuple[dict[str, Any], float]:
        """Run inner CV loop for parameter selection."""
        # Create inner folds
        inner_folds = self.create_temporal_folds(
            train_start, train_end, self.inner_folds, min_train_days=14
        )
        
        # Generate parameter combinations
        param_combos = self._generate_param_combinations(param_space)
        
        # Evaluate each parameter combination
        param_scores: dict[str, list[float]] = {
            self._params_to_key(p): [] for p in param_combos
        }
        
        for fold in inner_folds:
            for params in param_combos:
                try:
                    score = backtest_func(fold.train_start, fold.train_end, params)
                    param_scores[self._params_to_key(params)].append(score)
                except Exception as e:
                    logger.warning(
                        "inner_cv_fold_failed",
                        params=params,
                        error=str(e),
                    )
            # GC after each inner fold to prevent memory buildup
            gc.collect()

        # Find best parameters
        best_params = None
        best_score = float("-inf") if objective == "maximize" else float("inf")
        
        for params in param_combos:
            scores = param_scores[self._params_to_key(params)]
            if not scores:
                continue
            mean_score = np.mean(scores)
            
            if objective == "maximize" and mean_score > best_score:
                best_score = mean_score
                best_params = params
            elif objective == "minimize" and mean_score < best_score:
                best_score = mean_score
                best_params = params
        
        return best_params or param_combos[0], float(best_score)
    
    def _generate_param_combinations(
        self,
        param_space: dict[str, list[Any]],
    ) -> list[dict[str, Any]]:
        """Generate all parameter combinations."""
        import itertools
        
        keys = list(param_space.keys())
        values = [param_space[k] for k in keys]
        
        combinations = []
        for combo in itertools.product(*values):
            combinations.append(dict(zip(keys, combo)))
        
        return combinations
    
    def _params_to_key(self, params: dict[str, Any]) -> str:
        """Convert parameters to hashable key."""
        return str(sorted(params.items()))
    
    def _calculate_param_stability(
        self,
        params_per_fold: list[dict[str, Any]],
    ) -> float:
        """Calculate how stable parameters are across folds.
        
        Returns value between 0 (completely different) and 1 (identical).
        """
        if len(params_per_fold) < 2:
            return 1.0
        
        # For each parameter, calculate proportion of folds with same value
        all_params = set()
        for p in params_per_fold:
            all_params.update(p.keys())
        
        stability_scores = []
        for param in all_params:
            values = [p.get(param) for p in params_per_fold]
            # Most common value frequency
            from collections import Counter
            counts = Counter(values)
            most_common_freq = counts.most_common(1)[0][1] / len(values)
            stability_scores.append(most_common_freq)
        
        return float(np.mean(stability_scores))
    
    def _select_final_params(
        self,
        params_per_fold: list[dict[str, Any]],
        param_space: dict[str, list[Any]],
    ) -> dict[str, Any]:
        """Select final parameters from fold results.
        
        Uses most common value for categorical, median for numerical.
        """
        from collections import Counter
        
        final_params = {}
        
        for param in param_space.keys():
            values = [p.get(param) for p in params_per_fold if param in p]
            if not values:
                final_params[param] = param_space[param][0]  # Default
                continue
            
            # Try to determine if numerical or categorical
            try:
                numeric_values = [float(v) for v in values]
                # Use median for numerical
                final_params[param] = type(values[0])(np.median(numeric_values))
            except (TypeError, ValueError):
                # Use most common for categorical
                counts = Counter(values)
                final_params[param] = counts.most_common(1)[0][0]
        
        return final_params


class PurgedKFoldCV:
    """K-Fold Cross-Validation with purging for financial data.
    
    Purging removes observations between train and test sets to
    prevent data leakage from overlapping labels.
    """
    
    def __init__(
        self,
        n_folds: int = 5,
        purge_days: int = 7,
        embargo_days: int = 0,
    ):
        """Initialize purged K-fold CV.
        
        Args:
            n_folds: Number of folds.
            purge_days: Days to purge between train and test.
            embargo_days: Days to embargo after test.
        """
        self.n_folds = n_folds
        self.purge_days = purge_days
        self.embargo_days = embargo_days
    
    def split(
        self,
        timestamps: list[datetime],
    ) -> list[tuple[list[int], list[int]]]:
        """Generate train/test splits with purging.
        
        Args:
            timestamps: List of observation timestamps.
        
        Returns:
            List of (train_indices, test_indices) tuples.
        """
        n = len(timestamps)
        indices = np.arange(n)
        
        # Sort by timestamp
        sorted_indices = sorted(range(n), key=lambda i: timestamps[i])
        
        # Create folds
        fold_size = n // self.n_folds
        splits = []
        
        for fold in range(self.n_folds):
            test_start = fold * fold_size
            test_end = (fold + 1) * fold_size if fold < self.n_folds - 1 else n
            
            test_indices = sorted_indices[test_start:test_end]
            
            # Train indices: all except test and purge/embargo
            if len(test_indices) == 0:
                continue
            
            test_start_time = timestamps[test_indices[0]]
            test_end_time = timestamps[test_indices[-1]]
            
            train_indices = []
            for i in sorted_indices:
                obs_time = timestamps[i]
                
                # Exclude test period
                if test_start <= sorted_indices.index(i) < test_end:
                    continue
                
                # Purge: exclude data too close before test
                if (test_start_time - obs_time).days < self.purge_days and obs_time < test_start_time:
                    continue
                
                # Embargo: exclude data too close after test
                if (obs_time - test_end_time).days < self.embargo_days and obs_time > test_end_time:
                    continue
                
                train_indices.append(i)
            
            splits.append((train_indices, list(test_indices)))
        
        return splits
    
    def run_cv(
        self,
        timestamps: list[datetime],
        backtest_func: Callable[[list[int], list[int]], float],
    ) -> PurgedKFoldResult:
        """Run purged K-fold cross-validation.
        
        Args:
            timestamps: Observation timestamps.
            backtest_func: Function(train_indices, test_indices) -> metric.
        
        Returns:
            CV result.
        """
        splits = self.split(timestamps)
        
        fold_results = []
        for train_idx, test_idx in splits:
            try:
                score = backtest_func(train_idx, test_idx)
                fold_results.append({
                    "train_size": len(train_idx),
                    "test_size": len(test_idx),
                    "score": score,
                })
            except Exception as e:
                logger.warning("purged_cv_fold_failed", error=str(e))
        
        scores = [r["score"] for r in fold_results]
        
        # Estimate overfitting probability using variance
        # High variance suggests overfitting
        if len(scores) > 1:
            cv_variance = np.var(scores)
            overfitting_prob = min(1.0, cv_variance / (abs(np.mean(scores)) + 1e-6))
        else:
            overfitting_prob = 0.5  # Unknown
        
        return PurgedKFoldResult(
            n_folds=len(fold_results),
            purge_period_days=self.purge_days,
            fold_results=fold_results,
            mean_performance=float(np.mean(scores)) if scores else 0.0,
            std_performance=float(np.std(scores)) if scores else 0.0,
            overfitting_probability=float(overfitting_prob),
        )
