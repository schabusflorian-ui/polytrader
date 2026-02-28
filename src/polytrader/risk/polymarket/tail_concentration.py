"""
Tail risk concentration monitoring (C2).

Aggregates tail-risk optionality positions by category and by time-to-resolution
and reports concentration metrics. Use for monitoring/alerting when one bucket
dominates (e.g. >40% in one category or horizon).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Strategy names considered "tail" for concentration
TAIL_STRATEGY_NAMES = frozenset({"tail_risk_optionality", "tail_risk_optionality_conservative"})

# Default soft limit: alert if >40% of tail capital in one bucket
DEFAULT_CONCENTRATION_ALERT_PCT = 0.40


@dataclass
class TailPositionRecord:
    """One tail position for concentration aggregation."""

    notional: Decimal
    """Capital at risk (quantity * entry_price or equivalent)."""
    category: Optional[str] = None
    """Market category (e.g. Politics, Crypto)."""
    end_date: Optional[datetime] = None
    """Market resolution/end date for horizon bucket."""
    strategy_name: Optional[str] = None
    """Strategy that opened (e.g. tail_risk_optionality)."""


@dataclass
class TailConcentrationMetrics:
    """Concentration metrics for tail positions."""

    total_tail_notional: Decimal = Decimal("0")
    position_count: int = 0
    by_category: dict[str, Decimal] = field(default_factory=dict)
    """Category -> notional."""
    by_horizon_bucket: dict[str, Decimal] = field(default_factory=dict)
    """Bucket label -> notional (e.g. '0-30d', '30-60d', '60-90d', '90d+')."""
    category_pct: dict[str, float] = field(default_factory=dict)
    """Category -> % of total tail notional."""
    horizon_pct: dict[str, float] = field(default_factory=dict)
    """Horizon bucket -> % of total."""
    warnings: list[str] = field(default_factory=list)
    """Concentration alerts (e.g. >40% in one bucket)."""


def compute_tail_concentration(
    positions: list[TailPositionRecord],
    as_of: Optional[datetime] = None,
    alert_pct: float = DEFAULT_CONCENTRATION_ALERT_PCT,
) -> TailConcentrationMetrics:
    """Compute concentration of tail positions by category and by time-to-resolution.

    Args:
        positions: List of tail position records (notional, category, end_date).
        as_of: Reference time for horizon buckets (default: now).
        alert_pct: Soft limit; warn if any bucket has > this fraction (default 0.40).

    Returns:
        TailConcentrationMetrics with aggregates and optional warnings.
    """
    as_of = as_of or datetime.now(timezone.utc)
    total = sum(p.notional for p in positions)
    count = len(positions)

    by_cat: dict[str, Decimal] = {}
    by_bucket: dict[str, Decimal] = {}

    for p in positions:
        cat = p.category or "unknown"
        by_cat[cat] = by_cat.get(cat, Decimal("0")) + p.notional

        if p.end_date is not None:
            try:
                end = p.end_date
                if isinstance(end, str):
                    from dateutil.parser import parse as parse_dt
                    end = parse_dt(end)
                if hasattr(end, "timestamp") and hasattr(as_of, "timestamp"):
                    days = (end - as_of).days
                else:
                    days = (end - as_of).days if hasattr(end, "__sub__") else 0
                if days <= 30:
                    bucket = "0-30d"
                elif days <= 60:
                    bucket = "30-60d"
                elif days <= 90:
                    bucket = "60-90d"
                else:
                    bucket = "90d+"
            except (ValueError, TypeError, AttributeError) as e:
                logger.debug("tail_concentration_bucket_calc_failed", error=str(e))
                bucket = "unknown"
        else:
            bucket = "unknown"
        by_bucket[bucket] = by_bucket.get(bucket, Decimal("0")) + p.notional

    total_f = float(total) if total else 1.0
    category_pct = {k: float(v) / total_f for k, v in by_cat.items()}
    horizon_pct = {k: float(v) / total_f for k, v in by_bucket.items()}

    warnings: list[str] = []
    if total > 0 and alert_pct > 0:
        for k, pct in category_pct.items():
            if pct >= alert_pct:
                warnings.append(
                    f"Tail concentration: {pct:.0%} of tail notional in category '{k}' (>{alert_pct:.0%})"
                )
        for k, pct in horizon_pct.items():
            if pct >= alert_pct:
                warnings.append(
                    f"Tail concentration: {pct:.0%} of tail notional in horizon '{k}' (>{alert_pct:.0%})"
                )

    for w in warnings:
        logger.warning("tail_concentration_alert", message=w)

    return TailConcentrationMetrics(
        total_tail_notional=total,
        position_count=count,
        by_category=by_cat,
        by_horizon_bucket=by_bucket,
        category_pct=category_pct,
        horizon_pct=horizon_pct,
        warnings=warnings,
    )
