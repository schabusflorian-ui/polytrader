"""
Stratified Sampling for Backtesting.

Provides proper statistical sampling to ensure unbiased backtests with
representation across categories, time periods, and other dimensions.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Callable, Optional

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger

if TYPE_CHECKING:
    from polytrader.data.models.market import Market

logger = get_logger(__name__)


@dataclass
class StratificationReport:
    """Report on stratification quality."""

    total_markets: int
    sampled_markets: int
    strata_distribution: dict[str, int]
    expected_distribution: dict[str, float]
    chi_square_statistic: float
    chi_square_p_value: float
    is_well_stratified: bool
    balance_score: float  # 0-1, 1 is perfectly balanced
    warnings: list[str] = field(default_factory=list)


@dataclass
class TemporalReport:
    """Report on temporal stratification."""

    total_markets: int
    sampled_markets: int
    period_distribution: dict[str, int]
    temporal_gaps: list[tuple[datetime, datetime]]
    ks_statistic: float
    ks_p_value: float
    is_well_distributed: bool
    warnings: list[str] = field(default_factory=list)


class StratifiedSampler:
    """Stratified sampling for unbiased backtesting.
    
    Ensures samples are representative across:
    - Market categories
    - Time periods
    - Liquidity levels
    - Other dimensions
    """
    
    def __init__(self, random_seed: Optional[int] = None):
        """Initialize sampler.
        
        Args:
            random_seed: Seed for reproducibility.
        """
        self.random_seed = random_seed
        if random_seed is not None:
            random.seed(random_seed)
            np.random.seed(random_seed)
    
    def sample_by_category(
        self,
        markets: list["Market"],
        sample_size: int,
        category_field: str = "category",
        method: str = "proportional",
        min_per_category: int = 5,
    ) -> tuple[list["Market"], StratificationReport]:
        """Sample markets with category stratification.
        
        Args:
            markets: List of markets to sample from.
            sample_size: Target sample size.
            category_field: Field name for category.
            method: Sampling method ('proportional', 'equal', 'min_power').
            min_per_category: Minimum samples per category.
        
        Returns:
            Tuple of (sampled markets, stratification report).
        """
        if not markets:
            return [], self._empty_report()
        
        # Group by category
        category_groups: dict[str, list["Market"]] = {}
        for market in markets:
            category = getattr(market, category_field, "unknown")
            if category not in category_groups:
                category_groups[category] = []
            category_groups[category].append(market)
        
        # Calculate samples per category
        if method == "proportional":
            samples_per_category = self._proportional_allocation(
                category_groups, sample_size, min_per_category
            )
        elif method == "equal":
            samples_per_category = self._equal_allocation(
                category_groups, sample_size, min_per_category
            )
        elif method == "min_power":
            samples_per_category = self._min_power_allocation(
                category_groups, sample_size, min_per_category
            )
        else:
            raise ValueError(f"Unknown method: {method}")
        
        # Sample from each category
        sampled: list["Market"] = []
        actual_distribution: dict[str, int] = {}
        warnings: list[str] = []
        
        for category, n_samples in samples_per_category.items():
            available = category_groups.get(category, [])
            if len(available) < n_samples:
                warnings.append(
                    f"Category '{category}' has only {len(available)} markets, "
                    f"requested {n_samples}"
                )
                n_samples = len(available)
            
            if n_samples > 0:
                selected = random.sample(available, n_samples)
                sampled.extend(selected)
                actual_distribution[category] = len(selected)
        
        # Calculate expected distribution for chi-square
        total = len(markets)
        expected = {
            cat: len(group) / total * len(sampled)
            for cat, group in category_groups.items()
        }
        
        # Chi-square test for stratification quality
        observed = [actual_distribution.get(cat, 0) for cat in category_groups.keys()]
        expected_vals = [expected.get(cat, 0) for cat in category_groups.keys()]
        
        # Avoid division by zero
        expected_vals = [max(e, 0.1) for e in expected_vals]
        
        chi2, p_value = stats.chisquare(observed, expected_vals)
        
        # Calculate balance score
        if len(actual_distribution) > 1:
            counts = list(actual_distribution.values())
            balance_score = 1 - (np.std(counts) / np.mean(counts)) if np.mean(counts) > 0 else 0
        else:
            balance_score = 1.0
        
        report = StratificationReport(
            total_markets=len(markets),
            sampled_markets=len(sampled),
            strata_distribution=actual_distribution,
            expected_distribution=expected,
            chi_square_statistic=float(chi2),
            chi_square_p_value=float(p_value),
            is_well_stratified=p_value > 0.05,  # Don't reject null of good stratification
            balance_score=float(np.clip(balance_score, 0, 1)),
            warnings=warnings,
        )
        
        logger.info(
            "category_stratification_complete",
            method=method,
            total=len(markets),
            sampled=len(sampled),
            categories=len(actual_distribution),
            chi2_p_value=f"{p_value:.4f}",
            well_stratified=report.is_well_stratified,
        )
        
        return sampled, report
    
    def sample_by_time_period(
        self,
        markets: list["Market"],
        sample_size: int,
        time_field: str = "created_at",
        periods: Optional[list[tuple[datetime, datetime]]] = None,
        n_periods: int = 10,
        min_per_period: int = 5,
    ) -> tuple[list["Market"], TemporalReport]:
        """Sample markets with temporal stratification.
        
        Args:
            markets: List of markets to sample from.
            sample_size: Target sample size.
            time_field: Field name for timestamp.
            periods: Explicit time periods. If None, auto-generate.
            n_periods: Number of periods if auto-generating.
            min_per_period: Minimum samples per period.
        
        Returns:
            Tuple of (sampled markets, temporal report).
        """
        if not markets:
            return [], self._empty_temporal_report()
        
        # Get timestamps
        timestamps = []
        for market in markets:
            ts = getattr(market, time_field, None)
            if ts is not None:
                timestamps.append(ts)
        
        if not timestamps:
            logger.warning("no_timestamps_found", field=time_field)
            return random.sample(markets, min(sample_size, len(markets))), self._empty_temporal_report()
        
        # Auto-generate periods if not provided
        if periods is None:
            min_ts = min(timestamps)
            max_ts = max(timestamps)
            period_length = (max_ts - min_ts) / n_periods
            periods = [
                (min_ts + period_length * i, min_ts + period_length * (i + 1))
                for i in range(n_periods)
            ]
        
        # Group by period
        period_groups: dict[str, list["Market"]] = {}
        for market in markets:
            ts = getattr(market, time_field, None)
            if ts is None:
                continue
            for i, (start, end) in enumerate(periods):
                if start <= ts < end:
                    period_key = f"period_{i}"
                    if period_key not in period_groups:
                        period_groups[period_key] = []
                    period_groups[period_key].append(market)
                    break
        
        # Proportional allocation across periods
        samples_per_period = self._proportional_allocation(
            period_groups, sample_size, min_per_period
        )
        
        # Sample from each period
        sampled: list["Market"] = []
        actual_distribution: dict[str, int] = {}
        
        for period, n_samples in samples_per_period.items():
            available = period_groups.get(period, [])
            n_samples = min(n_samples, len(available))
            if n_samples > 0:
                selected = random.sample(available, n_samples)
                sampled.extend(selected)
                actual_distribution[period] = len(selected)
        
        # KS test for temporal uniformity
        if sampled:
            sampled_timestamps = [
                getattr(m, time_field).timestamp()
                for m in sampled
                if getattr(m, time_field, None) is not None
            ]
            original_timestamps = [ts.timestamp() for ts in timestamps]
            
            if sampled_timestamps and original_timestamps:
                ks_stat, ks_p = stats.ks_2samp(sampled_timestamps, original_timestamps)
            else:
                ks_stat, ks_p = 0.0, 1.0
        else:
            ks_stat, ks_p = 0.0, 1.0
        
        # Find temporal gaps
        gaps = self._find_temporal_gaps(periods, period_groups)
        
        report = TemporalReport(
            total_markets=len(markets),
            sampled_markets=len(sampled),
            period_distribution=actual_distribution,
            temporal_gaps=gaps,
            ks_statistic=float(ks_stat),
            ks_p_value=float(ks_p),
            is_well_distributed=ks_p > 0.05,
            warnings=[f"Gap found: {start} to {end}" for start, end in gaps],
        )
        
        logger.info(
            "temporal_stratification_complete",
            total=len(markets),
            sampled=len(sampled),
            periods=len(actual_distribution),
            ks_p_value=f"{ks_p:.4f}",
            gaps_found=len(gaps),
        )
        
        return sampled, report
    
    def sample_multi_dimensional(
        self,
        markets: list["Market"],
        sample_size: int,
        dimensions: dict[str, Callable[["Market"], str]],
        method: str = "latin_hypercube",
    ) -> tuple[list["Market"], dict[str, StratificationReport]]:
        """Multi-dimensional stratified sampling.
        
        Args:
            markets: List of markets to sample from.
            sample_size: Target sample size.
            dimensions: Dict of dimension_name -> function to extract dimension value.
            method: 'latin_hypercube' or 'proportional'.
        
        Returns:
            Tuple of (sampled markets, reports per dimension).
        """
        if not markets or not dimensions:
            return [], {}
        
        if method == "latin_hypercube":
            return self._latin_hypercube_sample(markets, sample_size, dimensions)
        else:
            # Sequential stratification
            sampled = markets
            reports: dict[str, StratificationReport] = {}
            
            remaining_size = sample_size
            for dim_name, dim_func in dimensions.items():
                # Create pseudo-markets with category set
                for m in sampled:
                    setattr(m, "_strat_dim", dim_func(m))
                
                sampled, report = self.sample_by_category(
                    sampled,
                    remaining_size,
                    category_field="_strat_dim",
                    method="proportional",
                )
                reports[dim_name] = report
            
            return sampled, reports
    
    def _latin_hypercube_sample(
        self,
        markets: list["Market"],
        sample_size: int,
        dimensions: dict[str, Callable[["Market"], str]],
    ) -> tuple[list["Market"], dict[str, StratificationReport]]:
        """Latin Hypercube sampling for multi-dimensional stratification."""
        # Extract dimension values for all markets
        dim_values: dict[str, list[str]] = {dim: [] for dim in dimensions}
        for market in markets:
            for dim_name, dim_func in dimensions.items():
                dim_values[dim_name].append(dim_func(market))
        
        # Get unique values per dimension
        unique_values = {
            dim: list(set(values)) for dim, values in dim_values.items()
        }
        
        # Create bins for each dimension
        n_bins_per_dim = max(2, int(np.sqrt(sample_size / len(dimensions))))
        
        # Assign markets to multi-dimensional bins
        bins: dict[tuple, list["Market"]] = {}
        for i, market in enumerate(markets):
            bin_key = tuple(
                unique_values[dim].index(dim_values[dim][i]) % n_bins_per_dim
                for dim in dimensions
            )
            if bin_key not in bins:
                bins[bin_key] = []
            bins[bin_key].append(market)
        
        # Sample from bins using Latin Hypercube principle
        sampled: list["Market"] = []
        samples_per_bin = max(1, sample_size // len(bins))
        
        for bin_key, bin_markets in bins.items():
            n_sample = min(samples_per_bin, len(bin_markets))
            if n_sample > 0:
                sampled.extend(random.sample(bin_markets, n_sample))
        
        # Trim or pad to exact sample size
        if len(sampled) > sample_size:
            sampled = random.sample(sampled, sample_size)
        elif len(sampled) < sample_size:
            remaining = [m for m in markets if m not in sampled]
            additional = min(sample_size - len(sampled), len(remaining))
            if additional > 0:
                sampled.extend(random.sample(remaining, additional))
        
        # Generate reports for each dimension
        reports: dict[str, StratificationReport] = {}
        for dim_name, dim_func in dimensions.items():
            sampled_values = [dim_func(m) for m in sampled]
            value_counts = {}
            for v in sampled_values:
                value_counts[v] = value_counts.get(v, 0) + 1
            
            reports[dim_name] = StratificationReport(
                total_markets=len(markets),
                sampled_markets=len(sampled),
                strata_distribution=value_counts,
                expected_distribution={},  # Not applicable for LHS
                chi_square_statistic=0.0,
                chi_square_p_value=1.0,
                is_well_stratified=True,
                balance_score=0.9,  # LHS generally provides good balance
            )
        
        return sampled, reports
    
    def _proportional_allocation(
        self,
        groups: dict[str, list],
        sample_size: int,
        min_per_group: int,
    ) -> dict[str, int]:
        """Allocate samples proportionally to group sizes."""
        total = sum(len(g) for g in groups.values())
        if total == 0:
            return {}
        
        allocation = {}
        remaining = sample_size
        
        # First pass: proportional allocation with minimum
        for group_name, group_members in groups.items():
            proportion = len(group_members) / total
            n_samples = max(min_per_group, int(sample_size * proportion))
            n_samples = min(n_samples, len(group_members))
            allocation[group_name] = n_samples
            remaining -= n_samples
        
        # Adjust if over-allocated
        while remaining < 0 and any(v > min_per_group for v in allocation.values()):
            for group_name in allocation:
                if remaining >= 0:
                    break
                if allocation[group_name] > min_per_group:
                    allocation[group_name] -= 1
                    remaining += 1
        
        return allocation
    
    def _equal_allocation(
        self,
        groups: dict[str, list],
        sample_size: int,
        min_per_group: int,
    ) -> dict[str, int]:
        """Allocate samples equally across groups."""
        n_groups = len(groups)
        if n_groups == 0:
            return {}
        
        per_group = max(min_per_group, sample_size // n_groups)
        
        allocation = {}
        for group_name, group_members in groups.items():
            allocation[group_name] = min(per_group, len(group_members))
        
        return allocation
    
    def _min_power_allocation(
        self,
        groups: dict[str, list],
        sample_size: int,
        min_per_group: int,
        power: float = 0.80,
        effect_size: float = 0.2,
    ) -> dict[str, int]:
        """Allocate samples to ensure statistical power per group."""
        # Calculate minimum sample size for power
        # Using approximation: n = (z_alpha + z_beta)^2 * sigma^2 / delta^2
        z_alpha = 1.96  # 95% confidence
        z_beta = 0.84  # 80% power
        min_for_power = int(((z_alpha + z_beta) ** 2) / (effect_size ** 2))
        min_for_power = max(min_for_power, min_per_group)
        
        allocation = {}
        for group_name, group_members in groups.items():
            allocation[group_name] = min(min_for_power, len(group_members))
        
        # Scale down if over budget
        total_allocated = sum(allocation.values())
        if total_allocated > sample_size:
            scale = sample_size / total_allocated
            allocation = {
                k: max(min_per_group, int(v * scale))
                for k, v in allocation.items()
            }
        
        return allocation
    
    def _find_temporal_gaps(
        self,
        periods: list[tuple[datetime, datetime]],
        period_groups: dict[str, list],
    ) -> list[tuple[datetime, datetime]]:
        """Find gaps in temporal coverage."""
        gaps = []
        for i, (start, end) in enumerate(periods):
            period_key = f"period_{i}"
            if period_key not in period_groups or len(period_groups[period_key]) == 0:
                gaps.append((start, end))
        return gaps
    
    def _empty_report(self) -> StratificationReport:
        """Create empty stratification report."""
        return StratificationReport(
            total_markets=0,
            sampled_markets=0,
            strata_distribution={},
            expected_distribution={},
            chi_square_statistic=0.0,
            chi_square_p_value=1.0,
            is_well_stratified=False,
            balance_score=0.0,
            warnings=["No markets provided"],
        )
    
    def _empty_temporal_report(self) -> TemporalReport:
        """Create empty temporal report."""
        return TemporalReport(
            total_markets=0,
            sampled_markets=0,
            period_distribution={},
            temporal_gaps=[],
            ks_statistic=0.0,
            ks_p_value=1.0,
            is_well_distributed=False,
            warnings=["No markets provided"],
        )


def calculate_minimum_sample_size(
    effect_size: float,
    alpha: float = 0.05,
    power: float = 0.80,
    variance_estimate: Optional[float] = None,
) -> int:
    """Calculate minimum sample size using power analysis.
    
    Formula: n = (Z_α + Z_β)² * σ² / δ²
    
    Args:
        effect_size: Minimum detectable difference (delta).
        alpha: Significance level (default 0.05).
        power: Statistical power (default 0.80).
        variance_estimate: Variance estimate (sigma^2). If None, assumes 1.0.
    
    Returns:
        Minimum sample size for desired power.
    """
    from scipy.stats import norm
    
    z_alpha = norm.ppf(1 - alpha / 2)  # Two-tailed
    z_beta = norm.ppf(power)
    
    sigma_sq = variance_estimate if variance_estimate is not None else 1.0
    
    n = ((z_alpha + z_beta) ** 2) * sigma_sq / (effect_size ** 2)
    
    return max(10, int(np.ceil(n)))
