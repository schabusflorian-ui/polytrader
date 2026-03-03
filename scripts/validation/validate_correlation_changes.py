#!/usr/bin/env python3
"""
Validate correlation system changes against production data.

Connects to the production database (read-only), computes correlations
with the current code, and produces a go/no-go report covering:
1. Matrix properties (symmetry, PSD, range)
2. P-value sensitivity (0.01 vs 0.10 acceptance rates)
3. Category default alignment
4. Correlation distribution
5. Regime adjustment correctness
6. Gap regularity rejection rates
7. Downstream impact (constraint enforcer, portfolio variance, Kelly sizing)

Usage:
    python scripts/validation/validate_correlation_changes.py
    python scripts/validation/validate_correlation_changes.py --max-markets 50
    python scripts/validation/validate_correlation_changes.py --output report.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    get_database,
)
from polytrader.risk.polymarket.kelly.category_defaults import (
    CategoryCorrelationDefaults,
)
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator

logger = get_logger(__name__)

# ── Report helpers ──────────────────────────────────────────────────────────

PASS_COUNT = 0
FAIL_COUNT = 0
RED_FLAGS: list[dict] = []


def check(description: str, condition: bool, detail: str = "") -> bool:
    """Record a pass/fail check."""
    global PASS_COUNT, FAIL_COUNT
    if condition:
        PASS_COUNT += 1
        print(f"  [PASS] {description}")
    else:
        FAIL_COUNT += 1
        msg = f"  [FAIL] {description}"
        if detail:
            msg += f"  -- {detail}"
        print(msg)
    return condition


def red_flag(description: str, severity: str, detail: str = ""):
    """Record a red flag."""
    RED_FLAGS.append(
        {"description": description, "severity": severity, "detail": detail}
    )
    marker = "BLOCKER" if severity == "BLOCKER" else "WARNING"
    print(f"  [{marker}] {description}")
    if detail:
        print(f"           {detail}")


# ── Data loading ────────────────────────────────────────────────────────────


def load_markets(database: Database, max_markets: int) -> list[Market]:
    """Load open markets from database (same logic as CorrelationMonitorService)."""
    with database.session() as session:
        repo = MarketRepository(session)
        models = repo.list_open(limit=max_markets)

        markets = []
        for m in models:
            if m.id and str(m.id).strip().lower().startswith("0x"):
                continue
            try:
                market = Market(
                    id=m.id,
                    slug=m.slug,
                    question=m.question,
                    description=m.description,
                    category=m.category,
                    status=MarketStatus(m.status) if m.status else MarketStatus.OPEN,
                    market_type=(
                        MarketType(m.market_type) if m.market_type else MarketType.BINARY
                    ),
                    start_date=m.start_date,
                    end_date=m.end_date,
                    volume_total=m.volume_total,
                    volume_24h=m.volume_24h,
                    liquidity=m.liquidity,
                )
                if market.liquidity and float(market.liquidity) > 100:
                    markets.append(market)
                elif market.volume_24h and float(market.volume_24h) > 100:
                    markets.append(market)
            except Exception:
                continue

        return markets[:max_markets]


def load_prices(
    database: Database, market_ids: list[str], lookback_hours: int, timeframe: str = "5m"
) -> dict[str, list[tuple[datetime, Decimal]]]:
    """Batch-load OHLCV prices for all markets."""
    with database.session() as session:
        repo = OHLCVBarRepository(session)
        return repo.get_recent_prices_for_markets(
            market_ids=market_ids,
            hours=lookback_hours,
            timeframe=timeframe,
        )


# ── Section 1: Matrix Properties ───────────────────────────────────────────


def validate_matrix_properties(matrix: np.ndarray, n: int) -> dict:
    """Validate basic matrix properties."""
    print("\n--- 1. Matrix Properties ---")

    result = {}
    result["shape"] = list(matrix.shape)

    check("Matrix is square", matrix.shape[0] == matrix.shape[1] == n)
    check("Matrix is symmetric", bool(np.allclose(matrix, matrix.T, atol=1e-10)))
    check(
        "Diagonal is 1.0",
        bool(np.allclose(np.diag(matrix), 1.0, atol=1e-10)),
    )
    check("No NaN values", bool(np.all(~np.isnan(matrix))))
    check("No Inf values", bool(np.all(~np.isinf(matrix))))
    check(
        "All values in [-1, 1]",
        bool(np.all(matrix >= -1.0) and np.all(matrix <= 1.0)),
    )

    if not np.all(~np.isnan(matrix)):
        red_flag("NaN values in correlation matrix", "BLOCKER")
    if not np.all(matrix >= -1.0) or not np.all(matrix <= 1.0):
        red_flag("Values outside [-1, 1]", "BLOCKER")

    return result


# ── Section 2: PSD Validation ──────────────────────────────────────────────


def validate_psd(matrix: np.ndarray, estimator: CorrelationEstimator) -> dict:
    """Validate positive semi-definiteness under all regimes."""
    print("\n--- 2. PSD Validation ---")

    result = {}

    # Calm regime (original matrix)
    try:
        np.linalg.cholesky(matrix)
        check("Cholesky succeeds (calm)", True)
        result["calm_psd"] = True
    except np.linalg.LinAlgError:
        check("Cholesky succeeds (calm)", False, "Matrix is not PSD")
        red_flag("Calm correlation matrix is not PSD", "BLOCKER")
        result["calm_psd"] = False

    eigenvalues = np.linalg.eigvalsh(matrix)
    min_eig = float(np.min(eigenvalues))
    result["min_eigenvalue_calm"] = min_eig
    check(f"Min eigenvalue >= 0 (got {min_eig:.6f})", min_eig >= -1e-10)

    # Volatile regime
    estimator.set_regime("volatile")
    volatile_matrix = estimator._apply_regime_adjustments(matrix.copy())
    estimator.set_regime("calm")  # Reset

    try:
        np.linalg.cholesky(volatile_matrix)
        check("Cholesky succeeds (volatile)", True)
        result["volatile_psd"] = True
    except np.linalg.LinAlgError:
        check("Cholesky succeeds (volatile)", False)
        red_flag("Volatile correlation matrix is not PSD", "BLOCKER")
        result["volatile_psd"] = False

    # Crisis regime
    estimator.set_regime("crisis")
    crisis_matrix = estimator._apply_regime_adjustments(matrix.copy())
    estimator.set_regime("calm")  # Reset

    try:
        np.linalg.cholesky(crisis_matrix)
        check("Cholesky succeeds (crisis)", True)
        result["crisis_psd"] = True
    except np.linalg.LinAlgError:
        check("Cholesky succeeds (crisis)", False)
        red_flag("Crisis correlation matrix is not PSD", "BLOCKER")
        result["crisis_psd"] = False

    return result


# ── Section 3: P-Value Sensitivity ─────────────────────────────────────────


def validate_pvalue_sensitivity(
    prices_by_market: dict,
    market_ids: list[str],
    config: KellyConfig,
    max_pairs: int = 5000,
) -> dict:
    """Compare acceptance rates at p<0.01 vs p<0.10."""
    print("\n--- 3. P-Value Sensitivity ---")

    result = {}
    min_obs = config.correlation_min_observations

    accepted_001 = 0
    accepted_010 = 0
    total_computed = 0
    dropped_correlations = []

    n = len(market_ids)
    pair_count = 0

    for i in range(n):
        for j in range(i + 1, n):
            if pair_count >= max_pairs:
                break
            pair_count += 1

            prices1 = prices_by_market.get(market_ids[i], [])
            prices2 = prices_by_market.get(market_ids[j], [])
            if not prices1 or not prices2:
                continue

            # Align by hour
            dict1 = {}
            for ts, price in prices1:
                dict1[ts.replace(minute=0, second=0, microsecond=0)] = float(price)
            dict2 = {}
            for ts, price in prices2:
                dict2[ts.replace(minute=0, second=0, microsecond=0)] = float(price)

            common_keys = sorted(set(dict1.keys()) & set(dict2.keys()))
            if len(common_keys) < min_obs:
                continue

            # Compute log returns
            returns1, returns2 = [], []
            for k in range(1, len(common_keys)):
                p1_prev = dict1[common_keys[k - 1]]
                p1_curr = dict1[common_keys[k]]
                p2_prev = dict2[common_keys[k - 1]]
                p2_curr = dict2[common_keys[k]]
                if p1_prev > 0 and p1_curr > 0 and p2_prev > 0 and p2_curr > 0:
                    returns1.append(math.log(p1_curr / p1_prev))
                    returns2.append(math.log(p2_curr / p2_prev))

            if len(returns1) < max(5, min_obs // 2):
                continue

            r1 = np.array(returns1)
            r2 = np.array(returns2)
            if np.std(r1) == 0 or np.std(r2) == 0:
                continue

            corr, p_value = stats.pearsonr(r1, r2)
            if np.isnan(corr):
                continue

            total_computed += 1

            if p_value <= 0.10:
                accepted_010 += 1
            if p_value <= 0.01:
                accepted_001 += 1
            elif p_value <= 0.10:
                # Accepted at 0.10 but rejected at 0.01
                dropped_correlations.append(abs(corr))
        if pair_count >= max_pairs:
            break

    result["total_pairs_computed"] = total_computed
    result["accepted_at_001"] = accepted_001
    result["accepted_at_010"] = accepted_010

    if accepted_010 > 0:
        acceptance_ratio = accepted_001 / accepted_010
        result["acceptance_ratio"] = round(acceptance_ratio, 3)
        print(f"  Accepted at p<0.10: {accepted_010}")
        print(f"  Accepted at p<0.01: {accepted_001}")
        print(f"  Acceptance ratio:   {acceptance_ratio:.1%}")

        check(
            "Acceptance ratio > 10%",
            acceptance_ratio > 0.10,
            f"Got {acceptance_ratio:.1%}",
        )
        if acceptance_ratio < 0.05:
            red_flag(
                "P-value 0.01 rejects >95% vs 0.10",
                "WARNING",
                f"Only {acceptance_ratio:.1%} retained",
            )
    else:
        print("  No pairs had p<0.10 (insufficient data)")
        result["acceptance_ratio"] = None

    if dropped_correlations:
        dropped_arr = np.array(dropped_correlations)
        result["dropped_median_abs_corr"] = round(float(np.median(dropped_arr)), 4)
        result["dropped_max_abs_corr"] = round(float(np.max(dropped_arr)), 4)
        strong_dropped = sum(1 for c in dropped_correlations if c > 0.5)
        result["strong_correlations_dropped"] = strong_dropped

        check(
            "No strong correlations (|r|>0.5) dropped",
            strong_dropped == 0,
            f"{strong_dropped} strong correlations rejected at 0.01",
        )
        print(f"  Dropped correlations: median |r|={np.median(dropped_arr):.3f}")
    else:
        result["dropped_median_abs_corr"] = None

    return result


# ── Section 4: Category Default Comparison ─────────────────────────────────


def validate_category_defaults(
    prices_by_market: dict,
    markets_dict: dict[str, Market],
    market_ids: list[str],
    config: KellyConfig,
    max_pairs: int = 5000,
) -> dict:
    """Compare price-based correlations against category defaults."""
    print("\n--- 4. Category Default Comparison ---")

    defaults = CategoryCorrelationDefaults()
    estimator = CorrelationEstimator(config)
    min_obs = config.correlation_min_observations

    category_data: dict[str, list[tuple[float, float]]] = defaultdict(list)
    n = len(market_ids)
    pair_count = 0

    for i in range(n):
        for j in range(i + 1, n):
            if pair_count >= max_pairs:
                break
            pair_count += 1

            m1 = markets_dict.get(market_ids[i])
            m2 = markets_dict.get(market_ids[j])
            if not m1 or not m2:
                continue

            cat1 = (m1.category or "unknown").lower()
            cat2 = (m2.category or "unknown").lower()
            cat_key = "_".join(sorted([cat1, cat2]))

            # Price-based correlation
            prices1 = prices_by_market.get(market_ids[i], [])
            prices2 = prices_by_market.get(market_ids[j], [])

            price_corr = None
            if prices1 and prices2:
                result = estimator._compute_aligned_correlation(prices1, prices2)
                if result is not None:
                    price_corr = result[0]

            # Category default
            default_corr = defaults.estimate_correlation(m1, m2)

            if price_corr is not None:
                category_data[cat_key].append((price_corr, default_corr))
        if pair_count >= max_pairs:
            break

    result = {}
    orphan_categories = []

    for cat_key, pairs in sorted(category_data.items(), key=lambda x: -len(x[1])):
        if len(pairs) < 3:
            continue
        price_corrs = [p[0] for p in pairs]
        default_corrs = [p[1] for p in pairs]
        median_price = float(np.median(price_corrs))
        median_default = float(np.median(default_corrs))
        rmse = float(np.sqrt(np.mean([(p - d) ** 2 for p, d in pairs])))

        result[cat_key] = {
            "count": len(pairs),
            "median_price_corr": round(median_price, 4),
            "median_default": round(median_default, 4),
            "rmse": round(rmse, 4),
        }
        if len(pairs) <= 3:
            print(f"  {cat_key}: {len(pairs)} pairs (sparse)")

    # Check for category orphans
    all_categories = set()
    for mid in market_ids:
        m = markets_dict.get(mid)
        if m and m.category:
            all_categories.add(m.category.lower())

    for cat in all_categories:
        same_cat_key = f"{cat}_{cat}"
        data = category_data.get(same_cat_key, [])
        cat_market_count = sum(
            1 for mid in market_ids
            if markets_dict.get(mid) and (markets_dict[mid].category or "").lower() == cat
        )
        if cat_market_count > 5 and len(data) == 0:
            orphan_categories.append(cat)

    if orphan_categories:
        red_flag(
            f"Categories with no price-based correlations: {orphan_categories}",
            "WARNING",
            f"{len(orphan_categories)} categories rely entirely on defaults",
        )
    else:
        check("All major categories have price-based correlations", True)

    result["orphan_categories"] = orphan_categories
    print(f"  Categories with price data: {len(result) - 1}")
    return result


# ── Section 5: Correlation Distribution ────────────────────────────────────


def validate_distribution(matrix: np.ndarray) -> dict:
    """Analyze distribution of correlation values."""
    print("\n--- 5. Correlation Distribution ---")

    n = matrix.shape[0]
    # Extract upper triangle (off-diagonal)
    upper_idx = np.triu_indices(n, k=1)
    values = matrix[upper_idx]

    result = {}
    if len(values) == 0:
        print("  No off-diagonal values")
        return result

    result["count"] = len(values)
    result["mean"] = round(float(np.mean(values)), 4)
    result["std"] = round(float(np.std(values)), 4)
    result["min"] = round(float(np.min(values)), 4)
    result["max"] = round(float(np.max(values)), 4)

    for p in [5, 10, 25, 50, 75, 90, 95]:
        result[f"p{p}"] = round(float(np.percentile(values, p)), 4)

    # Bins
    bins = [
        ("-1.0 to -0.5", -1.0, -0.5),
        ("-0.5 to 0.0", -0.5, 0.0),
        ("0.0 to 0.1", 0.0, 0.1),
        ("0.1 to 0.3", 0.1, 0.3),
        ("0.3 to 0.5", 0.3, 0.5),
        ("0.5 to 0.7", 0.5, 0.7),
        ("0.7 to 0.95", 0.7, 0.95),
        ("0.95 to 1.0", 0.95, 1.0),
    ]
    result["bins"] = {}
    for label, lo, hi in bins:
        count = int(np.sum((values >= lo) & (values < hi)))
        result["bins"][label] = count

    print(f"  Pairs: {len(values)}")
    print(f"  Mean: {result['mean']:.4f}  Std: {result['std']:.4f}")
    print(f"  Median: {result['p50']:.4f}")
    print(f"  Range: [{result['min']:.4f}, {result['max']:.4f}]")

    # Red flags
    super_high = int(np.sum(np.abs(values) > 0.95))
    if super_high > 0:
        red_flag(
            f"{super_high} pairs with |corr| > 0.95",
            "WARNING",
            "Suspiciously high — check if these are same-event markets",
        )
    check(f"No suspicious super-high correlations (found {super_high})", super_high == 0)

    if result["p50"] > 0.3:
        red_flag(
            f"Median correlation = {result['p50']:.3f} > 0.3",
            "WARNING",
            "Portfolio may be too correlated",
        )
    check(f"Median correlation <= 0.3 (got {result['p50']:.4f})", result["p50"] <= 0.3)

    # Check for default-value domination
    default_val = CategoryCorrelationDefaults.DEFAULT_CORRELATION  # 0.05
    at_default = int(np.sum(np.abs(values - default_val) < 0.001))
    default_pct = at_default / len(values) if len(values) > 0 else 0
    result["at_default_pct"] = round(default_pct, 3)
    if default_pct > 0.5:
        red_flag(
            f"{default_pct:.0%} of pairs at exact default ({default_val})",
            "WARNING",
            "Category defaults may be dominating",
        )
    check(
        f"Default value not dominating ({default_pct:.0%} at default)",
        default_pct <= 0.5,
    )

    return result


# ── Section 6: Regime Adjustments ──────────────────────────────────────────


def validate_regime_adjustments(
    base_matrix: np.ndarray, estimator: CorrelationEstimator, bet_ids: list[str]
) -> dict:
    """Verify regime adjustments shift correctly."""
    print("\n--- 6. Regime Adjustments ---")

    n = base_matrix.shape[0]
    result = {}

    # Compute adjusted matrices
    estimator.set_regime("volatile")
    volatile_matrix = estimator._apply_regime_adjustments(base_matrix.copy())
    estimator.set_regime("crisis")
    crisis_matrix = estimator._apply_regime_adjustments(base_matrix.copy())
    estimator.set_regime("calm")  # Reset

    mask = ~np.eye(n, dtype=bool)

    # Check monotonicity: crisis >= volatile >= calm (shift toward +1.0)
    # PSD clamping applied independently per regime can cause small element-wise
    # violations — only flag if max violation exceeds 0.05 (meaningful).
    vol_violations = base_matrix[mask] - volatile_matrix[mask]
    crisis_violations = volatile_matrix[mask] - crisis_matrix[mask]
    max_vol_violation = float(np.max(vol_violations)) if vol_violations.size > 0 else 0.0
    max_crisis_violation = float(np.max(crisis_violations)) if crisis_violations.size > 0 else 0.0

    mono_vol_calm = max_vol_violation <= 0.05
    mono_crisis_vol = max_crisis_violation <= 0.05

    check(
        "Volatile >= Calm (max violation <= 0.05)",
        mono_vol_calm,
        f"max violation={max_vol_violation:.4f}" if not mono_vol_calm else "",
    )
    check(
        "Crisis >= Volatile (max violation <= 0.05)",
        mono_crisis_vol,
        f"max violation={max_crisis_violation:.4f}" if not mono_crisis_vol else "",
    )

    if max_vol_violation > 0.10 or max_crisis_violation > 0.10:
        red_flag(
            "Regime monotonicity significantly violated",
            "BLOCKER",
            f"Max vol-calm violation: {max_vol_violation:.4f}, "
            f"max crisis-vol violation: {max_crisis_violation:.4f}",
        )
    elif not mono_vol_calm or not mono_crisis_vol:
        red_flag(
            "Small regime monotonicity violations from PSD clamping",
            "WARNING",
            f"Max vol-calm: {max_vol_violation:.4f}, max crisis-vol: {max_crisis_violation:.4f}",
        )

    # Check negative correlations move toward +1.0 (D1 fix)
    neg_mask = base_matrix[mask] < 0
    if np.any(neg_mask):
        neg_base = base_matrix[mask][neg_mask]
        neg_crisis = crisis_matrix[mask][neg_mask]
        all_less_negative = bool(np.all(neg_crisis >= neg_base - 1e-10))
        check(
            "Negative correlations become less negative in crisis",
            all_less_negative,
        )
        if not all_less_negative:
            red_flag(
                "Crisis regime pushes negative correlations more negative",
                "BLOCKER",
                "D1 fix may have regressed",
            )

        # Show example
        idx = np.argmin(neg_base)
        print(
            f"  Example: base={neg_base[idx]:.3f} → crisis={neg_crisis[idx]:.3f}"
        )
        result["negative_corr_example"] = {
            "base": round(float(neg_base[idx]), 4),
            "crisis": round(float(neg_crisis[idx]), 4),
        }

    # Show a positive example
    pos_mask = (base_matrix[mask] > 0.1) & (base_matrix[mask] < 0.9)
    if np.any(pos_mask):
        pos_base = base_matrix[mask][pos_mask]
        pos_crisis = crisis_matrix[mask][pos_mask]
        idx = len(pos_base) // 2  # Middle example
        print(
            f"  Example: base={pos_base[idx]:.3f} → volatile={volatile_matrix[mask][pos_mask][idx]:.3f} → crisis={pos_crisis[idx]:.3f}"
        )

    result["monotonicity_volatile_calm"] = mono_vol_calm
    result["monotonicity_crisis_volatile"] = mono_crisis_vol
    return result


# ── Section 7: Gap Regularity ──────────────────────────────────────────────


def validate_gap_regularity(
    prices_by_market: dict,
    market_ids: list[str],
    config: KellyConfig,
    max_pairs: int = 3000,
) -> dict:
    """Check gap regularity rejection rates (isolated from p-value filtering).

    Only counts pairs that have enough overlapping observations to reach the
    gap check.  This isolates the gap regularity filter from the p-value
    filter (validated separately in Section 3).
    """
    print("\n--- 7. Gap Regularity ---")

    min_obs = config.correlation_min_observations
    n = len(market_ids)
    pair_count = 0

    pairs_with_overlap = 0
    gap_rejected = 0
    gap_passed = 0

    for i in range(n):
        for j in range(i + 1, n):
            if pair_count >= max_pairs:
                break
            pair_count += 1

            prices1 = prices_by_market.get(market_ids[i], [])
            prices2 = prices_by_market.get(market_ids[j], [])
            if not prices1 or not prices2:
                continue

            # Align to hourly keys (same as _correlate_by_key)
            key_fn = lambda ts: ts.replace(minute=0, second=0, microsecond=0)
            dict1 = {}
            for ts, price in prices1:
                k = key_fn(ts)
                dict1[k] = float(price)
            dict2 = {}
            for ts, price in prices2:
                k = key_fn(ts)
                dict2[k] = float(price)

            common_keys = sorted(set(dict1.keys()) & set(dict2.keys()))
            if len(common_keys) < min_obs:
                continue  # Too few observations — not a gap regularity issue

            pairs_with_overlap += 1

            # Replicate the gap regularity check (3x median, 40% threshold)
            if len(common_keys) >= 3:
                gaps = []
                for k_idx in range(1, len(common_keys)):
                    gap = common_keys[k_idx] - common_keys[k_idx - 1]
                    gaps.append(gap.total_seconds())
                if gaps:
                    median_gap = float(np.median(gaps))
                    if median_gap > 0:
                        irregular = sum(1 for g in gaps if g > 3.0 * median_gap)
                        if irregular / len(gaps) > 0.4:
                            gap_rejected += 1
                            continue

            gap_passed += 1
        if pair_count >= max_pairs:
            break

    result = {
        "pairs_with_overlap": pairs_with_overlap,
        "gap_rejected": gap_rejected,
        "gap_passed": gap_passed,
    }

    if pairs_with_overlap > 0:
        rejection_rate = gap_rejected / pairs_with_overlap
        result["gap_rejection_rate"] = round(rejection_rate, 3)
        print(f"  Pairs with sufficient overlap: {pairs_with_overlap}")
        print(f"  Passed gap check: {gap_passed}")
        print(f"  Rejected by gap irregularity: {gap_rejected} ({rejection_rate:.1%})")

        if rejection_rate > 0.50:
            red_flag(
                f"Gap regularity rejects {rejection_rate:.0%} of overlapping pairs",
                "WARNING",
                "Check may be too aggressive for this data",
            )
        check(
            f"Gap rejection rate < 50% of overlapping pairs (got {rejection_rate:.0%})",
            rejection_rate <= 0.50,
        )
    else:
        print("  No pairs with sufficient overlap for gap check")
        check("At least some pairs have overlapping data", False)

    return result


# ── Section 8: Constraint Enforcer Impact ──────────────────────────────────


def validate_constraint_impact(
    matrix: np.ndarray, bet_ids: list[str]
) -> dict:
    """Analyze how many pairs exceed constraint thresholds."""
    print("\n--- 8. Constraint Enforcer Impact ---")

    n = matrix.shape[0]
    high_corr_threshold = 0.7
    systemic_threshold = 0.5

    high_corr_pairs = 0
    systemic_pairs = 0
    total_pairs = n * (n - 1) // 2

    for i in range(n):
        for j in range(i + 1, n):
            corr = abs(matrix[i, j])
            if corr >= high_corr_threshold:
                high_corr_pairs += 1
            if corr >= systemic_threshold:
                systemic_pairs += 1

    result = {
        "total_pairs": total_pairs,
        "high_correlation_pairs": high_corr_pairs,
        "systemic_risk_pairs": systemic_pairs,
        "high_corr_pct": round(high_corr_pairs / total_pairs, 4) if total_pairs > 0 else 0,
    }

    print(f"  Total pairs: {total_pairs}")
    print(
        f"  Pairs with |corr| >= 0.7 (constraint cap): {high_corr_pairs} ({result['high_corr_pct']:.1%})"
    )
    print(
        f"  Pairs with |corr| >= 0.5 (systemic risk): {systemic_pairs}"
    )

    check(
        "Some highly correlated pairs detected (sanity check)",
        high_corr_pairs > 0 or n < 10,
        f"Found {high_corr_pairs} pairs",
    )

    return result


# ── Section 9: Portfolio Variance Impact ───────────────────────────────────


def validate_portfolio_variance(
    matrix: np.ndarray,
    estimator: CorrelationEstimator,
    max_portfolio_variance: float,
) -> dict:
    """Estimate portfolio variance under different correlation scenarios."""
    print("\n--- 9. Portfolio Variance Impact ---")

    n = matrix.shape[0]
    if n == 0:
        print("  No positions to analyze")
        return {}

    # Use equal weights as proxy (1/n per position)
    weights = np.ones(n) / n
    # Use binary bet variance p*(1-p) with p=0.5 as proxy
    variances = np.full(n, 0.25)  # 0.5 * 0.5
    std_devs = np.sqrt(variances)

    def compute_portfolio_var(corr: np.ndarray) -> float:
        cov = np.outer(std_devs, std_devs) * corr
        return float(weights @ cov @ weights)

    # Current (calm) regime
    var_current = compute_portfolio_var(matrix)

    # Independent (identity)
    var_independent = compute_portfolio_var(np.eye(n))

    # Crisis regime
    estimator.set_regime("crisis")
    crisis_matrix = estimator._apply_regime_adjustments(matrix.copy())
    estimator.set_regime("calm")
    var_crisis = compute_portfolio_var(crisis_matrix)

    result = {
        "portfolio_size": n,
        "variance_current": round(var_current, 6),
        "variance_independent": round(var_independent, 6),
        "variance_crisis": round(var_crisis, 6),
        "max_portfolio_variance": max_portfolio_variance,
        "correlation_variance_ratio": (
            round(var_current / var_independent, 3) if var_independent > 0 else None
        ),
    }

    print(f"  Portfolio size: {n} markets")
    print(f"  Variance (independent): {var_independent:.6f}")
    print(f"  Variance (current):     {var_current:.6f}")
    print(f"  Variance (crisis):      {var_crisis:.6f}")
    print(f"  Max allowed:            {max_portfolio_variance:.6f}")

    if result["correlation_variance_ratio"]:
        print(f"  Correlation multiplier:  {result['correlation_variance_ratio']:.2f}x")

    check(
        f"Current variance <= max ({var_current:.6f} <= {max_portfolio_variance})",
        var_current <= max_portfolio_variance,
    )

    if var_crisis > max_portfolio_variance:
        print(
            f"  Note: Crisis variance ({var_crisis:.6f}) exceeds max — "
            "constraint enforcer would scale down positions"
        )

    return result


# ── Section 10: Kelly Fraction Estimation ──────────────────────────────────


def validate_kelly_impact(matrix: np.ndarray) -> dict:
    """Estimate Kelly fraction impact of correlations."""
    print("\n--- 10. Kelly Fraction Impact ---")

    n = matrix.shape[0]
    if n < 2:
        print("  Need at least 2 markets")
        return {}

    # Simplified Kelly: f = edge / variance, adjusted by correlations
    # Use proxy: uniform edge=0.05, p=0.5 (variance=0.25)
    edges = np.full(n, 0.05)
    variance = 0.25

    # Correlated Kelly: f = C^-1 * edge / variance
    try:
        cov_matrix = matrix * variance
        cov_inv = np.linalg.inv(cov_matrix)
        kelly_correlated = cov_inv @ edges
        kelly_correlated = np.clip(kelly_correlated, 0.0, 0.5)  # Sensible range
    except np.linalg.LinAlgError:
        print("  Matrix inversion failed — using pseudoinverse")
        cov_matrix = matrix * variance
        cov_inv = np.linalg.pinv(cov_matrix)
        kelly_correlated = cov_inv @ edges
        kelly_correlated = np.clip(kelly_correlated, 0.0, 0.5)

    # Independent Kelly: f = edge / variance (no correlation effect)
    kelly_independent = np.full(n, edges[0] / variance)
    kelly_independent = np.clip(kelly_independent, 0.0, 0.5)

    total_correlated = float(np.sum(kelly_correlated))
    total_independent = float(np.sum(kelly_independent))

    result = {
        "total_kelly_correlated": round(total_correlated, 4),
        "total_kelly_independent": round(total_independent, 4),
        "mean_fraction_correlated": round(float(np.mean(kelly_correlated)), 4),
        "mean_fraction_independent": round(float(np.mean(kelly_independent)), 4),
        "reduction_pct": (
            round(1.0 - total_correlated / total_independent, 3)
            if total_independent > 0
            else None
        ),
    }

    print(f"  Total Kelly (independent): {total_independent:.4f}")
    print(f"  Total Kelly (correlated):  {total_correlated:.4f}")
    if result["reduction_pct"] is not None:
        print(f"  Reduction from correlations: {result['reduction_pct']:.1%}")

    if total_correlated < 0.05 * n:
        red_flag(
            f"Total Kelly fraction very low ({total_correlated:.4f})",
            "WARNING",
            "Correlations may be over-reducing positions",
        )

    check(
        "Total Kelly fraction is non-trivial",
        total_correlated > 0.01 * n,
        f"Got {total_correlated:.4f} for {n} markets",
    )

    return result


# ── Main ───────────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="Validate correlation system changes against production data"
    )
    parser.add_argument(
        "--max-markets", type=int, default=200, help="Max markets to load"
    )
    parser.add_argument(
        "--lookback-hours", type=int, default=720, help="OHLCV lookback (hours)"
    )
    parser.add_argument(
        "--timeframe", type=str, default="5m",
        help="OHLCV timeframe (default: 5m; 1h data stopped Feb 2026)"
    )
    parser.add_argument(
        "--output",
        type=str,
        default="reports/validation/correlation_validation.json",
        help="Output JSON file",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    print("=" * 70)
    print("CORRELATION CHANGES VALIDATION REPORT")
    print("=" * 70)
    print(f"Date: {datetime.now(timezone.utc).isoformat()}")
    print(f"Max markets: {args.max_markets}")
    print(f"Lookback: {args.lookback_hours} hours ({args.lookback_hours // 24} days)")
    print(f"Timeframe: {args.timeframe}")

    start_time = time.time()

    # ── Connect to DB ──
    print("\n--- Data Loading ---")
    try:
        database = get_database()
        print("  Database connected")
    except Exception as e:
        print(f"  [FATAL] Database connection failed: {e}")
        sys.exit(1)

    # ── Load markets ──
    markets = load_markets(database, args.max_markets)
    print(f"  Markets loaded: {len(markets)}")
    if len(markets) < 2:
        print("  [FATAL] Need at least 2 markets")
        sys.exit(1)

    market_ids = [m.id for m in markets]
    markets_dict = {m.id: m for m in markets}

    # ── Load prices ──
    prices_by_market = load_prices(database, market_ids, args.lookback_hours, args.timeframe)
    ids_with_data = [mid for mid in market_ids if prices_by_market.get(mid)]
    print(f"  Markets with OHLCV: {len(ids_with_data)}")

    if len(ids_with_data) < 2:
        print("  [FATAL] Need at least 2 markets with price data")
        sys.exit(1)

    # ── Compute correlation matrix ──
    config = KellyConfig()
    estimator = CorrelationEstimator(config)

    print("  Computing correlation matrix...")
    corr_result = estimator.estimate_correlation_matrix_from_prices(
        bet_ids=ids_with_data,
        prices_by_market=prices_by_market,
        markets=markets_dict,
    )
    matrix = corr_result.matrix
    n = matrix.shape[0]
    print(f"  Matrix computed: {n}x{n} ({n * (n - 1) // 2} pairs)")

    report: dict = {
        "validation_date": datetime.now(timezone.utc).isoformat(),
        "data_summary": {
            "markets_loaded": len(markets),
            "markets_with_ohlcv": len(ids_with_data),
            "matrix_size": n,
            "total_pairs": n * (n - 1) // 2,
            "lookback_hours": args.lookback_hours,
            "timeframe": args.timeframe,
        },
        "sections": {},
    }

    # ── Run all validation sections ──
    report["sections"]["matrix_properties"] = validate_matrix_properties(matrix, n)
    report["sections"]["psd_validation"] = validate_psd(matrix, estimator)
    report["sections"]["pvalue_sensitivity"] = validate_pvalue_sensitivity(
        prices_by_market, ids_with_data, config
    )
    report["sections"]["category_defaults"] = validate_category_defaults(
        prices_by_market, markets_dict, ids_with_data, config
    )
    report["sections"]["distribution"] = validate_distribution(matrix)
    report["sections"]["regime_adjustments"] = validate_regime_adjustments(
        matrix, estimator, ids_with_data
    )
    report["sections"]["gap_regularity"] = validate_gap_regularity(
        prices_by_market, ids_with_data, config
    )
    report["sections"]["constraint_impact"] = validate_constraint_impact(
        matrix, ids_with_data
    )
    report["sections"]["portfolio_variance"] = validate_portfolio_variance(
        matrix, estimator, config.max_portfolio_variance
    )
    report["sections"]["kelly_impact"] = validate_kelly_impact(matrix)

    # ── Summary ──
    duration = time.time() - start_time

    blockers = [f for f in RED_FLAGS if f["severity"] == "BLOCKER"]
    warnings = [f for f in RED_FLAGS if f["severity"] == "WARNING"]

    if blockers:
        verdict = "UNSAFE -- DO NOT DEPLOY"
    elif warnings:
        verdict = "SAFE WITH CAVEATS -- review warnings below"
    else:
        verdict = "SAFE TO DEPLOY"

    report["summary"] = {
        "total_checks": PASS_COUNT + FAIL_COUNT,
        "passed": PASS_COUNT,
        "failed": FAIL_COUNT,
        "blockers": len(blockers),
        "warnings": len(warnings),
        "red_flags": RED_FLAGS,
        "verdict": verdict,
        "duration_seconds": round(duration, 1),
    }

    print("\n" + "=" * 70)
    print(f"VERDICT: {verdict}")
    print(f"Checks: {PASS_COUNT} passed, {FAIL_COUNT} failed")
    if blockers:
        print(f"BLOCKERS ({len(blockers)}):")
        for b in blockers:
            print(f"  - {b['description']}")
    if warnings:
        print(f"WARNINGS ({len(warnings)}):")
        for w in warnings:
            print(f"  - {w['description']}")
    print(f"Duration: {duration:.1f}s")
    print("=" * 70)

    # ── Write JSON report ──
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nJSON report written to: {output_path}")

    # Exit with error code if blockers found
    sys.exit(1 if blockers else 0)


if __name__ == "__main__":
    main()
