"""
Statistical tools for Agent 01 backtesting.

Provides bootstrap confidence intervals, multiple comparison correction,
and other statistical utilities.
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

try:
    from scipy import stats
    SCIPY_AVAILABLE = True
except ImportError:
    SCIPY_AVAILABLE = False
    logger.warning("scipy_not_available", message="Some statistical functions require scipy")


def bootstrap_confidence_intervals(
    data: list[float],
    statistic: Any = np.mean,
    confidence: float = 0.95,
    n_bootstrap: int = 1000,
    random_seed: Optional[int] = None,
) -> tuple[float, float]:
    """Calculate bootstrap confidence intervals for a statistic.
    
    Args:
        data: Sample data.
        statistic: Function to calculate statistic (default: mean).
        confidence: Confidence level (default: 0.95 for 95% CI).
        n_bootstrap: Number of bootstrap samples.
        random_seed: Optional random seed for reproducibility.
        
    Returns:
        Tuple of (lower_bound, upper_bound).
    """
    if not data or len(data) == 0:
        return (None, None)
    
    if random_seed is not None:
        np.random.seed(random_seed)
    
    n = len(data)
    bootstrap_samples = []
    
    for _ in range(n_bootstrap):
        # Resample with replacement
        sample = np.random.choice(data, size=n, replace=True)
        bootstrap_samples.append(statistic(sample))
    
    bootstrap_samples = np.array(bootstrap_samples)
    
    # Calculate percentiles
    alpha = 1 - confidence
    lower = np.percentile(bootstrap_samples, 100 * alpha / 2)
    upper = np.percentile(bootstrap_samples, 100 * (1 - alpha / 2))
    
    return (float(lower), float(upper))


def multiple_comparison_correction(
    p_values: list[float],
    method: str = "benjamini_hochberg",
    alpha: float = 0.05,
) -> list[tuple[float, bool]]:
    """Apply multiple comparison correction to p-values.
    
    Args:
        p_values: List of p-values to correct.
        method: Correction method ("benjamini_hochberg" or "bonferroni").
        alpha: Significance level.
        
    Returns:
        List of (corrected_p_value, is_significant) tuples.
    """
    if not p_values:
        return []
    
    p_values = np.array(p_values)
    n = len(p_values)
    
    if method == "benjamini_hochberg":
        # Benjamini-Hochberg FDR correction
        sorted_indices = np.argsort(p_values)
        sorted_p = p_values[sorted_indices]
        
        # Calculate adjusted p-values
        adjusted_p = np.zeros(n)
        for i in range(n - 1, -1, -1):
            if i == n - 1:
                adjusted_p[sorted_indices[i]] = sorted_p[i]
            else:
                adjusted_p[sorted_indices[i]] = min(
                    adjusted_p[sorted_indices[i + 1]],
                    sorted_p[i] * n / (i + 1)
                )
        
        results = [
            (float(adj_p), adj_p <= alpha)
            for adj_p in adjusted_p
        ]
    
    elif method == "bonferroni":
        # Bonferroni correction (more conservative)
        adjusted_p = p_values * n
        adjusted_p = np.minimum(adjusted_p, 1.0)  # Cap at 1.0
        
        results = [
            (float(adj_p), adj_p <= alpha)
            for adj_p in adjusted_p
        ]
    
    else:
        raise ValueError(f"Unknown correction method: {method}")
    
    return results


def calculate_overfitting_score(
    train_metric: float,
    test_metric: float,
    metric_name: str = "sharpe_ratio",
) -> dict[str, Any]:
    """Calculate overfitting score from train/test performance.
    
    Args:
        train_metric: Training set metric value.
        test_metric: Test set metric value.
        metric_name: Name of metric (for reporting).
        
    Returns:
        Dictionary with overfitting analysis.
    """
    if test_metric == 0:
        overfitting_ratio = float('inf') if train_metric > 0 else 0.0
    else:
        overfitting_ratio = train_metric / test_metric if test_metric != 0 else float('inf')
    
    overfitting_score = train_metric - test_metric
    
    # Determine status
    if overfitting_ratio > 1.5:
        status = "high_overfitting"
    elif overfitting_ratio > 1.2:
        status = "moderate_overfitting"
    elif overfitting_ratio > 1.0:
        status = "mild_overfitting"
    else:
        status = "no_overfitting"
    
    return {
        "train_metric": train_metric,
        "test_metric": test_metric,
        "overfitting_score": overfitting_score,
        "overfitting_ratio": overfitting_ratio,
        "status": status,
        "metric_name": metric_name,
    }


def calculate_ic(
    predictions: list[float],
    actuals: list[float],
) -> dict[str, Any]:
    """Calculate Information Coefficient (IC) between predictions and actuals.
    
    IC measures the correlation between predicted probabilities and actual outcomes.
    
    Args:
        predictions: List of predicted probabilities.
        actuals: List of actual outcomes (0 or 1).
        
    Returns:
        Dictionary with IC metrics.
    """
    if len(predictions) != len(actuals):
        raise ValueError("predictions and actuals must have same length")
    
    if len(predictions) == 0:
        return {
            "ic": None,
            "ic_abs": None,
            "ic_rank": None,
            "sample_size": 0,
        }
    
    predictions = np.array(predictions)
    actuals = np.array(actuals)
    
    # Pearson correlation (IC)
    if len(predictions) < 2 or np.std(predictions) == 0 or np.std(actuals) == 0:
        ic = None
        ic_abs = None
    else:
        ic = float(np.corrcoef(predictions, actuals)[0, 1])
        ic_abs = abs(ic) if ic is not None else None
    
    # Rank correlation (IC Rank)
    if SCIPY_AVAILABLE and len(predictions) >= 2:
        try:
            ic_rank, _ = stats.spearmanr(predictions, actuals)
            ic_rank = float(ic_rank) if not np.isnan(ic_rank) else None
        except (ValueError, TypeError, FloatingPointError):
            ic_rank = None
    else:
        ic_rank = None
    
    return {
        "ic": ic,
        "ic_abs": ic_abs,
        "ic_rank": ic_rank,
        "sample_size": len(predictions),
    }


def calculate_ic_by_horizon(
    signals: list[dict[str, Any]],
    horizons: list[int] = [1, 3, 7, 14, 30],
) -> dict[int, dict[str, Any]]:
    """Calculate IC at different time horizons.
    
    Args:
        signals: List of signal dictionaries with 'timestamp', 'prediction', 'actual'.
        horizons: List of horizon days to calculate IC for.
        
    Returns:
        Dictionary mapping horizon (days) to IC metrics.
    """
    results = {}
    
    for horizon in horizons:
        # Filter signals that have actual outcomes at this horizon
        horizon_signals = []
        for signal in signals:
            if "actual" in signal and signal["actual"] is not None:
                # Check if this signal's outcome is known at this horizon
                # (Simplified: assumes all signals have outcomes)
                horizon_signals.append(signal)
        
        if len(horizon_signals) < 2:
            results[horizon] = {
                "ic": None,
                "ic_abs": None,
                "sample_size": len(horizon_signals),
            }
            continue
        
        predictions = [s.get("prediction", 0.5) for s in horizon_signals]
        actuals = [s.get("actual", 0) for s in horizon_signals]
        
        ic_result = calculate_ic(predictions, actuals)
        results[horizon] = ic_result
    
    return results


def estimate_signal_half_life(
    ic_by_horizon: dict[int, dict[str, Any]],
) -> Optional[float]:
    """Estimate signal half-life from IC decay.
    
    Half-life is the time at which IC drops to half its initial value.
    
    Args:
        ic_by_horizon: Dictionary from calculate_ic_by_horizon().
        
    Returns:
        Estimated half-life in days, or None if cannot be estimated.
    """
    if not ic_by_horizon:
        return None
    
    # Get initial IC (shortest horizon)
    horizons = sorted(ic_by_horizon.keys())
    if not horizons:
        return None
    
    initial_ic = ic_by_horizon[horizons[0]].get("ic_abs")
    if initial_ic is None or initial_ic == 0:
        return None
    
    target_ic = initial_ic / 2
    
    # Find horizon where IC drops below target
    for horizon in horizons:
        ic_abs = ic_by_horizon[horizon].get("ic_abs")
        if ic_abs is not None and ic_abs < target_ic:
            return float(horizon)
    
    # If never drops below half, return longest horizon
    return float(max(horizons))
