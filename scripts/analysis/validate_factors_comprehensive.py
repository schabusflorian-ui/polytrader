#!/usr/bin/env python3
"""
Comprehensive Factor Validation System.

Reconstructs factor values from OHLCV history at specific lead times before
each market's resolution. Detects look-ahead bias, validates IC out-of-sample,
and identifies redundant factors.

8 Tests:
  1. Lead-Time IC         - Look-ahead bias detection (CRITICAL)
  2. Temporal CV          - Out-of-sample cross-validation by quarter
  3. All-Factor Sweep     - IC for all reconstructable factors, FDR corrected
  4. Correlation Matrix   - Pairwise Spearman, flag |r|>0.7
  5. Category IC          - Per-category IC stratification
  6. Continuous vs Binary - resolved_price vs win/loss IC comparison
  7. Rolling IC           - 90-day rolling window IC stability
  8. Composite Validation - composite_score IC vs best individual

Usage:
    python scripts/analysis/validate_factors_comprehensive.py
    python scripts/analysis/validate_factors_comprehensive.py --tests lead_time all_factors
    python scripts/analysis/validate_factors_comprehensive.py --max-markets 500 --output-dir reports
"""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from scipy import stats

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from sqlalchemy import text, select
from sqlalchemy.orm import selectinload

setup_logging()
logger = get_logger(__name__)

# Suppress verbose SQL echo logging
import logging as _logging
_logging.getLogger("sqlalchemy.engine").setLevel(_logging.WARNING)

# ============================================================
# Constants
# ============================================================

# Factors reconstructable from OHLCV/market data (no external services)
RECONSTRUCTABLE_FACTORS = [
    "liquidity_factor",
    "volume_factor",
    "time_to_close_factor",
    "momentum_factor",
    "volatility_factor",
    "market_age_factor",
]

# Category flags (always available)
CATEGORY_FACTORS = [
    "is_politics",
    "is_crypto",
    "is_sports",
]

ALL_TESTABLE_FACTORS = RECONSTRUCTABLE_FACTORS + CATEGORY_FACTORS

LEAD_TIMES_DAYS = [7, 14, 30, 60, 90]

MIN_SAMPLE_IC = 30
MIN_SAMPLE_ROLLING = 20
BOOTSTRAP_ITERATIONS = 500  # Reduced from 1000 for speed (still statistically sound)
FDR_ALPHA = 0.05
MAX_CONCURRENT = 10  # Semaphore for parallel factor computation


# ============================================================
# Data classes
# ============================================================

@dataclass
class ICResult:
    factor: str
    ic: float
    ic_std: float
    t_stat: float
    p_value: float
    p_value_fdr: float = 1.0
    significant: bool = False
    sample_size: int = 0
    ci_lower: float = 0.0
    ci_upper: float = 0.0


# ============================================================
# MarketLoader — load resolved markets from DB
# ============================================================

class MarketLoader:
    """Load resolved markets with outcomes from database."""

    def __init__(self, session):
        self.session = session

    async def load_resolved_markets(
        self,
        max_markets: int = 2000,
        min_resolution_date: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Load resolved markets with outcomes as plain dicts.

        Converts ORM objects to dicts to avoid lazy-loading issues when used
        outside the session context or in concurrent coroutines.
        """
        query = (
            select(MarketModel)
            .options(selectinload(MarketModel.outcomes))
            .where(
                MarketModel.resolved_outcome_id.isnot(None),
                MarketModel.resolution_date.isnot(None),
            )
        )

        if min_resolution_date:
            query = query.where(MarketModel.resolution_date >= min_resolution_date)

        query = query.order_by(MarketModel.resolution_date.desc()).limit(max_markets)

        result = await self.session.execute(query)
        orm_markets = result.scalars().unique().all()

        markets = []
        for m in orm_markets:
            outcomes = []
            first_outcome_id = None
            for o in m.outcomes:
                outcomes.append({
                    "id": o.id,
                    "name": getattr(o, "name", None),
                    "resolved_price": o.resolved_price,
                    "is_winning": o.is_winning,
                })
                if first_outcome_id is None:
                    first_outcome_id = o.id

            markets.append({
                "id": m.id,
                "category": m.category,
                "resolution_date": m.resolution_date,
                "start_date": getattr(m, "start_date", None),
                "end_date": getattr(m, "end_date", None),
                "resolved_outcome_id": m.resolved_outcome_id,
                "outcome_id": first_outcome_id,
                "outcomes": outcomes,
            })

        # Reverse so oldest first
        return list(reversed(markets))

    async def get_data_stats(self) -> Dict[str, Any]:
        """Get database statistics for diagnostics."""
        r1 = await self.session.execute(text("""
            SELECT COUNT(*) FROM markets WHERE resolved_outcome_id IS NOT NULL
        """))
        r2 = await self.session.execute(text("""
            SELECT MIN(resolution_date), MAX(resolution_date)
            FROM markets WHERE resolved_outcome_id IS NOT NULL
        """))
        r3 = await self.session.execute(text("""
            SELECT COUNT(*) FROM ohlcv_bars
        """))
        row2 = r2.fetchone()
        return {
            "total_resolved_markets": r1.scalar(),
            "earliest_resolution": row2[0].isoformat() if row2[0] else None,
            "latest_resolution": row2[1].isoformat() if row2[1] else None,
            "total_ohlcv_bars": r3.scalar(),
        }


# ============================================================
# FactorReconstructor — compute factors at historical dates
# ============================================================

class FactorReconstructor:
    """Reconstruct base factors at historical reference dates using OHLCV."""

    def __init__(self, db):
        self.db = db
        self._semaphore = asyncio.Semaphore(MAX_CONCURRENT)

    @staticmethod
    def _detach_market(market: MarketModel) -> MarketModel:
        """Eagerly materialize all market attributes into a detached copy.

        This prevents MissingGreenlet errors when FactorCalculator's sync methods
        access market attributes after _batch_load_factor_data expires the session.
        """
        from sqlalchemy.orm import make_transient
        # Access all columns to force them into __dict__ before detaching
        _ = (market.id, market.slug, market.question, market.description,
             market.category, market.status, market.market_type,
             market.condition_id, market.start_date, market.end_date,
             market.resolution_date, market.resolved_outcome_id,
             market.volume_total, market.volume_24h, market.liquidity,
             market.created_at, market.updated_at)
        # Also force outcome loading
        for o in (market.outcomes or []):
            _ = (o.id, o.name, o.resolved_price, o.is_winning)
        make_transient(market)
        return market

    async def compute_factors_at_date(
        self,
        market_id: str,
        outcome_id: str,
        reference_date: datetime,
    ) -> Optional[MarketFactors]:
        """Compute base factors for a market at a historical reference date.

        Re-loads the market in a fresh session and detaches it to prevent
        lazy-loading errors in sync factor computation methods.
        """
        async with self._semaphore:
            try:
                async with self.db.async_session() as session:
                    result = await session.execute(
                        select(MarketModel)
                        .options(selectinload(MarketModel.outcomes))
                        .where(MarketModel.id == market_id)
                    )
                    market = result.scalar_one_or_none()
                    if market is None:
                        return None

                    # Detach market to prevent lazy loading after rollback
                    market = self._detach_market(market)

                    calculator = FactorCalculator(session)
                    factors = await calculator.calculate_factors(
                        market=market,
                        outcome_id=outcome_id,
                        reference_date=reference_date,
                        include_phase2_factors=False,
                    )
                    return factors
            except Exception:
                return None

    async def compute_batch_at_lead_time(
        self,
        markets: List[Dict[str, Any]],
        lead_days: int,
    ) -> Dict[str, MarketFactors]:
        """Compute factors for all markets at T-lead_days before resolution.

        Args:
            markets: List of market dicts (plain data, not ORM objects)
            lead_days: Days before resolution to compute factors

        Returns dict of market_id -> MarketFactors.
        """
        tasks = []
        for m in markets:
            rd = m["resolution_date"]
            if rd is None:
                continue
            if rd.tzinfo is None:
                rd = rd.replace(tzinfo=timezone.utc)
            target_date = rd - timedelta(days=lead_days)
            tasks.append((m, target_date))

        results = {}
        computed = 0
        failed = 0
        total = len(tasks)

        # Process sequentially with individual sessions to avoid shared-session issues
        # Semaphore still limits concurrency for db pool
        batch_size = 10
        for i in range(0, total, batch_size):
            batch = tasks[i:i + batch_size]
            coros = [
                self.compute_factors_at_date(
                    m["id"], m["outcome_id"], d
                )
                for m, d in batch
            ]
            batch_results = await asyncio.gather(*coros, return_exceptions=True)

            for (m, _), result in zip(batch, batch_results):
                if isinstance(result, MarketFactors):
                    results[m["id"]] = result
                    computed += 1
                else:
                    failed += 1

            if (i + batch_size) % 100 == 0 or i + batch_size >= total:
                print(f"    Progress: {min(i + batch_size, total)}/{total} markets, "
                      f"{computed} successful, {failed} failed")

        return results


# ============================================================
# ICEngine
# ============================================================

class ICEngine:
    """Core IC computation: Spearman, bootstrap CI, Benjamini-Hochberg FDR."""

    @staticmethod
    def spearman_ic(
        factor_scores: np.ndarray,
        outcomes: np.ndarray,
    ) -> Tuple[float, float, float]:
        """Returns (ic, t_stat, p_value)."""
        if len(factor_scores) < 3:
            return 0.0, 0.0, 1.0

        mask = ~(np.isnan(factor_scores) | np.isnan(outcomes))
        fs = factor_scores[mask]
        oc = outcomes[mask]

        if len(fs) < 3:
            return 0.0, 0.0, 1.0

        correlation, p_value = stats.spearmanr(fs, oc)
        if np.isnan(correlation):
            return 0.0, 0.0, 1.0

        n = len(fs)
        r_sq = correlation ** 2
        t_stat = 0.0 if r_sq >= 1.0 else correlation * np.sqrt((n - 2) / (1 - r_sq))

        return float(correlation), float(t_stat), float(p_value)

    @staticmethod
    def bootstrap_ic_ci(
        factor_scores: np.ndarray,
        outcomes: np.ndarray,
        n_bootstrap: int = BOOTSTRAP_ITERATIONS,
    ) -> Tuple[float, float, float]:
        """Block bootstrap for IC std and 95% CI. Returns (ic_std, ci_lower, ci_upper)."""
        n = len(factor_scores)
        if n < 10:
            return 0.0, 0.0, 0.0

        block_size = max(2, int(np.sqrt(n)))
        ics = []

        for _ in range(n_bootstrap):
            if n >= block_size * 2:
                n_block_starts = n - block_size + 1
                n_blocks_needed = int(np.ceil(n / block_size))
                block_starts = np.random.randint(0, n_block_starts, size=n_blocks_needed)
                indices = []
                for start in block_starts:
                    indices.extend(range(start, start + block_size))
                indices = np.array(indices[:n])
            else:
                indices = np.random.choice(n, size=n, replace=True)

            rs = factor_scores[indices]
            ro = outcomes[indices]
            mask = ~(np.isnan(rs) | np.isnan(ro))
            rs, ro = rs[mask], ro[mask]
            if len(rs) < 3:
                continue
            corr, _ = stats.spearmanr(rs, ro)
            if not np.isnan(corr):
                ics.append(corr)

        if len(ics) < 10:
            return 0.0, 0.0, 0.0

        return float(np.std(ics)), float(np.percentile(ics, 2.5)), float(np.percentile(ics, 97.5))

    @staticmethod
    def fdr_correction(results: List[ICResult], alpha: float = FDR_ALPHA) -> List[ICResult]:
        """Benjamini-Hochberg FDR correction."""
        if not results:
            return results
        m = len(results)
        sorted_results = sorted(results, key=lambda x: x.p_value)
        adjusted = [r.p_value * (m / (i + 1)) for i, r in enumerate(sorted_results)]
        for i in range(m - 2, -1, -1):
            adjusted[i] = min(adjusted[i], adjusted[i + 1])
        for i, r in enumerate(sorted_results):
            r.p_value_fdr = min(adjusted[i], 1.0)
            r.significant = r.p_value_fdr < alpha
        return sorted_results

    def compute_ic_for_factor(
        self,
        factor_outcome_pairs: List[Tuple[float, float]],
        factor_name: str,
    ) -> Optional[ICResult]:
        """Compute IC from (factor_value, outcome) pairs."""
        if len(factor_outcome_pairs) < MIN_SAMPLE_IC:
            return None

        fs = np.array([p[0] for p in factor_outcome_pairs])
        oc = np.array([p[1] for p in factor_outcome_pairs])

        ic, t_stat, p_value = self.spearman_ic(fs, oc)
        ic_std, ci_lower, ci_upper = self.bootstrap_ic_ci(fs, oc)

        return ICResult(
            factor=factor_name,
            ic=round(ic, 4),
            ic_std=round(ic_std, 4),
            t_stat=round(t_stat, 3),
            p_value=round(p_value, 6),
            sample_size=len(factor_outcome_pairs),
            ci_lower=round(ci_lower, 4),
            ci_upper=round(ci_upper, 4),
        )


# ============================================================
# Helpers
# ============================================================

def extract_factor_outcome_pairs(
    markets: List[Dict[str, Any]],
    factors_dict: Dict[str, MarketFactors],
    factor_name: str,
    outcome_mode: str = "binary",
) -> List[Tuple[float, float]]:
    """Extract (factor_value, outcome) pairs from computed factors.

    Args:
        markets: plain dicts from MarketLoader (not ORM objects)
        factors_dict: market_id -> MarketFactors
        factor_name: attribute name on MarketFactors
        outcome_mode: "binary" (1/0) or "continuous" (resolved_price)
    """
    pairs = []
    for md in markets:
        mf = factors_dict.get(md["id"])
        if mf is None:
            continue

        fv = getattr(mf, factor_name, None)
        if fv is None or np.isnan(fv):
            continue

        outcomes = md["outcomes"]
        if not outcomes:
            continue

        first_outcome = outcomes[0]

        if outcome_mode == "binary":
            ov = 1.0 if first_outcome["is_winning"] else 0.0
        else:
            rp = first_outcome["resolved_price"]
            if rp is None:
                continue
            ov = float(rp)

        pairs.append((float(fv), ov))
    return pairs


# ============================================================
# Test 1: Lead-Time IC (Look-Ahead Bias Detection)
# ============================================================

async def test_lead_time_ic(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """IC at multiple lead times before resolution to detect look-ahead bias."""
    result = {
        "test_name": "lead_time_ic",
        "description": "IC at T-N days before resolution. Sharp drop from T-7 to T-30 = look-ahead bias.",
        "lead_times": {},
        "convergence_analysis": {},
    }

    ic_by_lead: Dict[str, Dict[int, float]] = defaultdict(dict)

    for lead_days in LEAD_TIMES_DAYS:
        print(f"  Computing factors at T-{lead_days}d...")
        factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

        lead_result = {
            "markets_computed": len(factors_dict),
            "factors": {},
        }

        for factor_name in ALL_TESTABLE_FACTORS:
            pairs = extract_factor_outcome_pairs(markets, factors_dict, factor_name, "binary")
            ic_res = engine.compute_ic_for_factor(pairs, factor_name)
            if ic_res:
                lead_result["factors"][factor_name] = asdict(ic_res)
                ic_by_lead[factor_name][lead_days] = ic_res.ic

        result["lead_times"][f"{lead_days}d"] = lead_result

    # Convergence analysis
    for factor, lead_ics in ic_by_lead.items():
        if 7 not in lead_ics or 30 not in lead_ics:
            continue

        ic_7 = lead_ics[7]
        ic_30 = lead_ics[30]
        bias_ratio = abs(ic_7) / abs(ic_30) if abs(ic_30) > 0.001 else float("inf")

        clean_ics = [lead_ics[d] for d in [30, 60] if d in lead_ics]
        clean_ic = float(np.mean(clean_ics)) if clean_ics else ic_30

        result["convergence_analysis"][factor] = {
            "ic_by_lead": {str(k): round(v, 4) for k, v in sorted(lead_ics.items())},
            "bias_ratio": round(bias_ratio, 2),
            "is_likely_biased": bias_ratio > 2.0,
            "clean_ic_estimate": round(clean_ic, 4),
        }

    biased = sum(1 for v in result["convergence_analysis"].values() if v.get("is_likely_biased"))
    total = len(result["convergence_analysis"])
    result["verdict"] = "PREDOMINANTLY_BIASED" if biased > total / 2 else ("MIXED" if biased > 0 else "CLEAN")
    return result


# ============================================================
# Test 2: Temporal Cross-Validation
# ============================================================

async def test_temporal_cv(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
) -> Dict[str, Any]:
    """Out-of-sample IC by quarterly folds at T-30d."""
    print(f"  Computing factors at T-{lead_days}d...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    # Group by quarter
    folds: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for m in markets:
        rd = m["resolution_date"]
        if rd and m["id"] in factors_dict:
            quarter = f"{rd.year}-Q{(rd.month - 1) // 3 + 1}"
            folds[quarter].append(m)

    result = {"test_name": "temporal_cv", "lead_days_used": lead_days, "folds": {}, "stability": {}}
    ic_per_fold: Dict[str, List[float]] = defaultdict(list)

    for quarter in sorted(folds.keys()):
        fold_markets = folds[quarter]
        if len(fold_markets) < MIN_SAMPLE_IC:
            continue

        fold_result = {"n": len(fold_markets), "factors": {}}
        for factor_name in RECONSTRUCTABLE_FACTORS:
            pairs = extract_factor_outcome_pairs(fold_markets, factors_dict, factor_name, "binary")
            ic_res = engine.compute_ic_for_factor(pairs, factor_name)
            if ic_res:
                fold_result["factors"][factor_name] = {"ic": ic_res.ic, "n": ic_res.sample_size}
                ic_per_fold[factor_name].append(ic_res.ic)
        result["folds"][quarter] = fold_result

    for factor, ics in ic_per_fold.items():
        if len(ics) < 2:
            continue
        mean_ic = float(np.mean(ics))
        std_ic = float(np.std(ics))
        result["stability"][factor] = {
            "mean_ic": round(mean_ic, 4),
            "std_ic": round(std_ic, 4),
            "cv": round(abs(std_ic / mean_ic), 2) if abs(mean_ic) > 0.001 else None,
            "min_ic": round(float(np.min(ics)), 4),
            "max_ic": round(float(np.max(ics)), 4),
            "n_folds": len(ics),
        }
    return result


# ============================================================
# Test 3: All-Factor IC Sweep
# ============================================================

async def test_all_factor_sweep(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
) -> Dict[str, Any]:
    """IC for all reconstructable factors at T-30d, FDR corrected."""
    print(f"  Computing factors at T-{lead_days}d...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    ic_results = []
    for factor_name in ALL_TESTABLE_FACTORS:
        pairs = extract_factor_outcome_pairs(markets, factors_dict, factor_name, "binary")
        ic_res = engine.compute_ic_for_factor(pairs, factor_name)
        if ic_res:
            ic_results.append(ic_res)

    ic_results = engine.fdr_correction(ic_results)
    ic_results.sort(key=lambda x: abs(x.ic), reverse=True)

    return {
        "test_name": "all_factor_sweep",
        "lead_days_used": lead_days,
        "total_markets": len(markets),
        "markets_with_factors": len(factors_dict),
        "total_factors_tested": len(ic_results),
        "significant_count": sum(1 for r in ic_results if r.significant),
        "results": [asdict(r) for r in ic_results],
    }


# ============================================================
# Test 4: Factor Correlation Matrix
# ============================================================

async def test_correlation_matrix(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Pairwise Spearman correlation (uses current date factors for active markets)."""
    # Use the most recent date for correlation analysis
    now = datetime.now(timezone.utc)
    print(f"  Computing factors at current date for correlation analysis...")

    # Just use lead_days=0 on the provided markets (resolved, but we compute current factors)
    # Actually, compute at T-30d to reuse resolved markets we already have
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets[:500], 30)

    if len(factors_dict) < 10:
        return {"test_name": "factor_correlation", "error": f"Insufficient markets: {len(factors_dict)}"}

    # Build factor vectors
    factor_vectors: Dict[str, List[float]] = {f: [] for f in RECONSTRUCTABLE_FACTORS}
    market_ids_used = []

    for mid, mf in factors_dict.items():
        vals = {}
        for f in RECONSTRUCTABLE_FACTORS:
            v = getattr(mf, f, None)
            if v is not None and not np.isnan(v):
                vals[f] = float(v)
        # Only include if at least half the factors are present
        if len(vals) >= len(RECONSTRUCTABLE_FACTORS) // 2:
            market_ids_used.append(mid)
            for f in RECONSTRUCTABLE_FACTORS:
                factor_vectors[f].append(vals.get(f, float("nan")))

    high_corr_pairs = []
    for i, fa in enumerate(RECONSTRUCTABLE_FACTORS):
        for j, fb in enumerate(RECONSTRUCTABLE_FACTORS):
            if i >= j:
                continue
            a = np.array(factor_vectors[fa])
            b = np.array(factor_vectors[fb])
            mask = ~(np.isnan(a) | np.isnan(b))
            if mask.sum() < 10:
                continue
            rho, _ = stats.spearmanr(a[mask], b[mask])
            if not np.isnan(rho) and abs(rho) > 0.7:
                high_corr_pairs.append({
                    "factor_a": fa, "factor_b": fb,
                    "rho": round(rho, 3), "recommendation": "merge_or_drop_one",
                })

    return {
        "test_name": "factor_correlation",
        "n_markets": len(market_ids_used),
        "n_factors_analyzed": len(RECONSTRUCTABLE_FACTORS),
        "high_correlation_pairs": high_corr_pairs,
        "high_correlation_count": len(high_corr_pairs),
    }


# ============================================================
# Test 5: Category-Stratified IC
# ============================================================

async def test_category_ic(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
    min_per_category: int = 20,
) -> Dict[str, Any]:
    """Per-category IC at T-30d."""
    print(f"  Computing factors at T-{lead_days}d...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    by_category: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for m in markets:
        cat = m["category"] or "unknown"
        if m["id"] in factors_dict:
            by_category[cat].append(m)

    result = {"test_name": "category_stratified_ic", "lead_days_used": lead_days, "categories": {}}

    for cat, cat_markets in sorted(by_category.items()):
        if len(cat_markets) < min_per_category:
            continue
        cat_result = {"n": len(cat_markets), "factors": {}}
        for factor_name in RECONSTRUCTABLE_FACTORS:
            pairs = extract_factor_outcome_pairs(cat_markets, factors_dict, factor_name, "binary")
            ic_res = engine.compute_ic_for_factor(pairs, factor_name)
            if ic_res:
                cat_result["factors"][factor_name] = {
                    "ic": ic_res.ic, "p_value": ic_res.p_value, "n": ic_res.sample_size,
                }
        result["categories"][cat] = cat_result
    return result


# ============================================================
# Test 6: Continuous vs Binary IC
# ============================================================

async def test_continuous_vs_binary(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
) -> Dict[str, Any]:
    """Compare binary (win/loss) vs continuous (resolved_price) IC."""
    print(f"  Computing factors at T-{lead_days}d...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    result = {
        "test_name": "continuous_vs_binary",
        "lead_days_used": lead_days,
        "markets_with_factors": len(factors_dict),
        "factors": {},
    }

    for factor_name in RECONSTRUCTABLE_FACTORS:
        pairs_bin = extract_factor_outcome_pairs(markets, factors_dict, factor_name, "binary")
        pairs_cont = extract_factor_outcome_pairs(markets, factors_dict, factor_name, "continuous")

        ic_bin = engine.compute_ic_for_factor(pairs_bin, factor_name)
        ic_cont = engine.compute_ic_for_factor(pairs_cont, factor_name)

        if ic_bin and ic_cont:
            result["factors"][factor_name] = {
                "ic_binary": ic_bin.ic,
                "ic_continuous": ic_cont.ic,
                "delta": round(ic_cont.ic - ic_bin.ic, 4),
                "better_mode": "continuous" if abs(ic_cont.ic) > abs(ic_bin.ic) else "binary",
            }
    return result


# ============================================================
# Test 7: Rolling Window IC Stability
# ============================================================

async def test_rolling_ic(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
    window_days: int = 90,
    step_days: int = 30,
) -> Dict[str, Any]:
    """Rolling window IC stability over time."""
    # Pre-compute factors for all markets at T-lead_days
    print(f"  Computing factors at T-{lead_days}d for all markets...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    sorted_markets = sorted(
        [m for m in markets if m["resolution_date"] and m["id"] in factors_dict],
        key=lambda m: m["resolution_date"],
    )
    if not sorted_markets:
        return {"test_name": "rolling_ic", "error": "No markets with factors"}

    earliest = sorted_markets[0]["resolution_date"]
    latest = sorted_markets[-1]["resolution_date"]

    result = {"test_name": "rolling_ic", "window_days": window_days, "step_days": step_days, "windows": []}
    ic_series: Dict[str, List[float]] = defaultdict(list)

    window_start = earliest
    while window_start + timedelta(days=window_days) <= latest + timedelta(days=1):
        window_end = window_start + timedelta(days=window_days)
        window_markets = [
            m for m in sorted_markets
            if window_start <= m["resolution_date"] < window_end
        ]

        if len(window_markets) >= MIN_SAMPLE_ROLLING:
            window_result = {
                "start": window_start.isoformat(),
                "end": window_end.isoformat(),
                "n": len(window_markets),
                "factors": {},
            }
            for factor_name in RECONSTRUCTABLE_FACTORS:
                pairs = extract_factor_outcome_pairs(window_markets, factors_dict, factor_name, "binary")
                ic_res = engine.compute_ic_for_factor(pairs, factor_name)
                if ic_res:
                    window_result["factors"][factor_name] = ic_res.ic
                    ic_series[factor_name].append(ic_res.ic)
            result["windows"].append(window_result)

        window_start += timedelta(days=step_days)

    # Trend analysis
    result["trend_analysis"] = {}
    for factor, ics in ic_series.items():
        if len(ics) < 3:
            continue
        x = np.arange(len(ics))
        slope, _, _, p_value, _ = stats.linregress(x, ics)
        result["trend_analysis"][factor] = {
            "slope_per_window": round(slope, 4),
            "is_degrading": slope < -0.005 and p_value < 0.10,
            "is_improving": slope > 0.005 and p_value < 0.10,
            "recent_ic": round(ics[-1], 4),
            "earliest_ic": round(ics[0], 4),
            "n_windows": len(ics),
        }
    return result


# ============================================================
# Test 8: Composite Score Validation
# ============================================================

async def test_composite_validation(
    reconstructor: FactorReconstructor,
    engine: ICEngine,
    markets: List[Dict[str, Any]],
    lead_days: int = 30,
) -> Dict[str, Any]:
    """Is composite_score better than the best individual factor?"""
    print(f"  Computing factors at T-{lead_days}d...")
    factors_dict = await reconstructor.compute_batch_at_lead_time(markets, lead_days)

    # Composite score won't be set by calculate_factors with include_phase2_factors=False
    # and no percentile rankings are run. So test individual factors only and compare.
    individual_ics = {}
    for factor_name in RECONSTRUCTABLE_FACTORS:
        pairs = extract_factor_outcome_pairs(markets, factors_dict, factor_name, "binary")
        ic_res = engine.compute_ic_for_factor(pairs, factor_name)
        if ic_res:
            individual_ics[factor_name] = ic_res

    best_factor = max(individual_ics.keys(), key=lambda k: abs(individual_ics[k].ic)) if individual_ics else None

    result = {
        "test_name": "composite_validation",
        "lead_days_used": lead_days,
        "markets_with_factors": len(factors_dict),
        "note": "Composite score not available for on-demand reconstruction. Showing individual factor ranking.",
        "best_individual_factor": best_factor,
        "best_individual_ic": asdict(individual_ics[best_factor]) if best_factor else None,
        "all_individual_ics": {k: asdict(v) for k, v in sorted(
            individual_ics.items(), key=lambda x: abs(x[1].ic), reverse=True
        )},
    }

    if best_factor:
        result["recommendation"] = (
            f"Best factor at T-{lead_days}d: {best_factor} "
            f"(IC={individual_ics[best_factor].ic:.4f}). "
            "Use this as the benchmark for composite score performance."
        )
    return result


# ============================================================
# Report Generator
# ============================================================

class ReportGenerator:

    @staticmethod
    def generate_json(results: Dict, output_dir: str) -> str:
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = f"{output_dir}/factor_validation_{ts}.json"

        def serializer(obj):
            if isinstance(obj, datetime):
                return obj.isoformat()
            if isinstance(obj, (np.floating, np.integer)):
                return float(obj)
            raise TypeError(f"Not serializable: {type(obj)}")

        with open(path, "w") as f:
            json.dump(results, f, indent=2, default=serializer)
        return path

    @staticmethod
    def print_summary(results: Dict) -> None:
        print("\n" + "=" * 76)
        print("COMPREHENSIVE FACTOR VALIDATION REPORT")
        print(f"Generated: {results.get('timestamp', 'N/A')}")
        print("=" * 76)

        stats_info = results.get("data_stats", {})
        print(f"\nData:")
        print(f"  Total resolved markets in DB:  {stats_info.get('total_resolved_markets', 'N/A')}")
        print(f"  Markets analyzed:              {results.get('markets_analyzed', 'N/A')}")
        print(f"  OHLCV bars available:          {stats_info.get('total_ohlcv_bars', 'N/A')}")
        print(f"  Factors tested:                {len(ALL_TESTABLE_FACTORS)} (base factors from OHLCV)")

        tests = results.get("tests", {})

        # Test 1
        t1 = tests.get("lead_time_ic")
        if t1:
            print(f"\n{'─' * 76}")
            print(f"TEST 1: LEAD-TIME IC (Look-Ahead Bias Detection) — Verdict: {t1.get('verdict')}")
            print(f"{'─' * 76}")

            leads = sorted(t1.get("lead_times", {}).keys())
            header = f"  {'Factor':<24s}"
            for ld in leads:
                header += f" {ld:>6s}"
            header += "  Biased?  Clean IC"
            print(header)
            print("  " + "-" * 70)

            conv = t1.get("convergence_analysis", {})
            for factor in sorted(conv.keys(), key=lambda f: abs(conv[f].get("clean_ic_estimate", 0)), reverse=True):
                info = conv[factor]
                row = f"  {factor:<24s}"
                for ld in leads:
                    day_str = ld.replace("d", "")
                    ic_val = info.get("ic_by_lead", {}).get(day_str)
                    row += f" {ic_val:>6.3f}" if ic_val is not None else f" {'N/A':>6s}"
                biased = "YES" if info.get("is_likely_biased") else "no"
                clean = info.get("clean_ic_estimate", 0)
                row += f"  {biased:<7s}  {clean:>6.3f}"
                print(row)

        # Test 3
        t3 = tests.get("all_factor_sweep")
        if t3:
            print(f"\n{'─' * 76}")
            print(f"TEST 3: ALL-FACTOR IC SWEEP (T-{t3.get('lead_days_used', 30)}d, FDR corrected)")
            print(f"  Markets with factors: {t3.get('markets_with_factors', 'N/A')}")
            print(f"  Significant: {t3.get('significant_count', 0)}/{t3.get('total_factors_tested', 0)}")
            print(f"{'─' * 76}")
            print(f"  {'#':<3s} {'Factor':<24s} {'IC':>7s} {'IC_std':>7s} {'t-stat':>7s} {'p_fdr':>7s} {'Sig':>4s} {'N':>5s}")
            print("  " + "-" * 68)
            for i, r in enumerate(t3.get("results", []), 1):
                sig = "Y" if r.get("significant") else ""
                print(
                    f"  {i:<3d} {r['factor']:<24s} {r['ic']:>7.3f} {r['ic_std']:>7.3f} "
                    f"{r['t_stat']:>7.2f} {r['p_value_fdr']:>7.4f} {sig:>4s} {r['sample_size']:>5d}"
                )

        # Test 4
        t4 = tests.get("factor_correlation")
        if t4 and not t4.get("error"):
            print(f"\n{'─' * 76}")
            print(f"TEST 4: FACTOR CORRELATION (n={t4.get('n_markets', 'N/A')} markets)")
            high = t4.get("high_correlation_pairs", [])
            if high:
                for pair in high:
                    print(f"  {pair['factor_a']:<24s} <-> {pair['factor_b']:<24s}  r={pair['rho']:>6.3f}")
            else:
                print("  No high-correlation pairs (|r|>0.7) found.")

        # Test 5
        t5 = tests.get("category_stratified_ic")
        if t5:
            print(f"\n{'─' * 76}")
            print("TEST 5: CATEGORY-STRATIFIED IC")
            print(f"{'─' * 76}")
            key_f = ["momentum_factor", "liquidity_factor", "volume_factor"]
            header = f"  {'Category':<20s}"
            for f in key_f:
                header += f" {f[:11]:>11s}"
            header += f" {'N':>5s}"
            print(header)
            print("  " + "-" * 55)
            for cat, info in sorted(t5.get("categories", {}).items()):
                row = f"  {cat:<20s}"
                for f in key_f:
                    fi = info.get("factors", {}).get(f, {})
                    ic = fi.get("ic")
                    row += f" {ic:>11.3f}" if ic is not None else f" {'N/A':>11s}"
                row += f" {info.get('n', 0):>5d}"
                print(row)

        # Test 6
        t6 = tests.get("continuous_vs_binary")
        if t6:
            print(f"\n{'─' * 76}")
            print("TEST 6: CONTINUOUS vs BINARY IC")
            print(f"{'─' * 76}")
            print(f"  {'Factor':<24s} {'Binary':>8s} {'Contin':>8s} {'Delta':>8s} {'Better':>10s}")
            print("  " + "-" * 60)
            for f, info in t6.get("factors", {}).items():
                print(f"  {f:<24s} {info['ic_binary']:>8.3f} {info['ic_continuous']:>8.3f} "
                      f"{info['delta']:>8.3f} {info['better_mode']:>10s}")

        # Test 8
        t8 = tests.get("composite_validation")
        if t8:
            print(f"\n{'─' * 76}")
            print("TEST 8: INDIVIDUAL FACTOR RANKING")
            print(f"{'─' * 76}")
            best = t8.get("best_individual_factor")
            best_ic = t8.get("best_individual_ic", {})
            print(f"  Best: {best} (IC={best_ic.get('ic', 'N/A')})")
            rec = t8.get("recommendation")
            if rec:
                print(f"  {rec}")

        print("\n" + "=" * 76)
        print("END OF REPORT")
        print("=" * 76)


# ============================================================
# main()
# ============================================================

async def run_validation(args):
    db = get_database()

    # Suppress SQL echo for clean output
    db.engine.echo = False
    db.async_engine.echo = False

    async with db.async_session() as session:
        loader = MarketLoader(session)
        engine = ICEngine()
        reconstructor = FactorReconstructor(db)

        # Data stats
        print("Loading data statistics...")
        data_stats = await loader.get_data_stats()
        print(f"  Total resolved: {data_stats['total_resolved_markets']}")
        print(f"  OHLCV bars: {data_stats['total_ohlcv_bars']}")

        # Load markets
        min_date = None
        if args.since_months:
            min_date = datetime.now(timezone.utc) - timedelta(days=args.since_months * 30)

        print(f"Loading up to {args.max_markets} resolved markets...")
        markets = await loader.load_resolved_markets(
            max_markets=args.max_markets,
            min_resolution_date=min_date,
        )
        print(f"  Loaded {len(markets)} markets")

        if len(markets) < args.min_markets:
            print(f"ERROR: Insufficient markets ({len(markets)} < {args.min_markets})")
            return

        all_results = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data_stats": data_stats,
            "markets_analyzed": len(markets),
            "tests": {},
        }

        tests_to_run = set(args.tests) if args.tests else {"all"}
        run_all = "all" in tests_to_run

        if run_all or "lead_time" in tests_to_run:
            print("\n--- Test 1: Lead-Time IC (bias detection) ---")
            all_results["tests"]["lead_time_ic"] = await test_lead_time_ic(
                reconstructor, engine, markets
            )
            print(f"  Verdict: {all_results['tests']['lead_time_ic'].get('verdict')}")

        if run_all or "temporal_cv" in tests_to_run:
            print("\n--- Test 2: Temporal Cross-Validation ---")
            all_results["tests"]["temporal_cv"] = await test_temporal_cv(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        if run_all or "all_factors" in tests_to_run:
            print("\n--- Test 3: All-Factor IC Sweep ---")
            all_results["tests"]["all_factor_sweep"] = await test_all_factor_sweep(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        if run_all or "correlation" in tests_to_run:
            print("\n--- Test 4: Factor Correlation Matrix ---")
            all_results["tests"]["factor_correlation"] = await test_correlation_matrix(
                reconstructor, engine, markets
            )

        if run_all or "category" in tests_to_run:
            print("\n--- Test 5: Category-Stratified IC ---")
            all_results["tests"]["category_stratified_ic"] = await test_category_ic(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        if run_all or "continuous_binary" in tests_to_run:
            print("\n--- Test 6: Continuous vs Binary IC ---")
            all_results["tests"]["continuous_vs_binary"] = await test_continuous_vs_binary(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        if run_all or "rolling" in tests_to_run:
            print("\n--- Test 7: Rolling IC Stability ---")
            all_results["tests"]["rolling_ic"] = await test_rolling_ic(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        if run_all or "composite" in tests_to_run:
            print("\n--- Test 8: Composite Validation ---")
            all_results["tests"]["composite_validation"] = await test_composite_validation(
                reconstructor, engine, markets, lead_days=args.lead_days
            )

        # Output
        report = ReportGenerator()
        json_path = report.generate_json(all_results, args.output_dir)
        print(f"\nJSON report: {json_path}")
        report.print_summary(all_results)


def main():
    parser = argparse.ArgumentParser(description="Comprehensive Factor Validation")
    parser.add_argument("--tests", nargs="+",
                        choices=["lead_time", "temporal_cv", "all_factors", "correlation",
                                 "category", "continuous_binary", "rolling", "composite", "all"],
                        default=["all"])
    parser.add_argument("--min-markets", type=int, default=30)
    parser.add_argument("--max-markets", type=int, default=1000,
                        help="Max resolved markets to analyze (default: 1000)")
    parser.add_argument("--since-months", type=int, default=None,
                        help="Only markets resolved in last N months")
    parser.add_argument("--lead-days", type=int, default=30)
    parser.add_argument("--output-dir", default="reports")
    args = parser.parse_args()
    asyncio.run(run_validation(args))


if __name__ == "__main__":
    main()
