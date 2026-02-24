"""
Skip Metrics - Track intentional skips/filtering across the trading pipeline.

Provides centralized metrics for all skip lists documented in docs/SKIP_LISTS.md.
Use these metrics to monitor skip rates, identify data quality issues, and tune
validation thresholds.

Metrics exported:
- polytrader_skips_total{component, reason, category} - Counter of skips
- polytrader_skip_rate{component} - Gauge of skip rate % (skips / total)

Example queries:
- Skip rate by component: rate(polytrader_skips_total[5m])
- Execution validation rejections: polytrader_skips_total{component="execution_validator"}
- High skip rate alert: polytrader_skip_rate > 0.5
"""

from __future__ import annotations

from typing import Optional
from polytrader.observability.metrics import get_counter, get_gauge
from polytrader.core.logging import get_logger

logger = get_logger(__name__)

# Global metrics
_skip_counter = get_counter(
    "polytrader_skips_total",
    "Total number of intentional skips/filtering by component and reason"
)

_skip_rate_gauge = get_gauge(
    "polytrader_skip_rate",
    "Skip rate (skipped / total processed) by component"
)

# Processed counter (for calculating skip rate)
_processed_counter = get_counter(
    "polytrader_processed_total",
    "Total items processed by component (for skip rate calculation)"
)


def record_skip(
    component: str,
    reason: str,
    category: str = "unknown",
    count: int = 1,
) -> None:
    """Record intentional skip/filtering.

    Args:
        component: Component name (e.g., "execution_validator", "correlation_monitor")
        reason: Skip reason (e.g., "spread_too_wide", "condition_id_market")
        category: Skip category (e.g., "validation", "id_resolution", "risk")
        count: Number of items skipped (default 1)

    Example:
        >>> record_skip("execution_validator", "spread_too_wide", "validation")
        >>> record_skip("correlation_monitor", "condition_id_market", "id_resolution", count=5)
    """
    _skip_counter.inc(
        value=count,
        labels={
            "component": component,
            "reason": reason,
            "category": category,
        }
    )
    logger.debug(
        "skip_recorded",
        component=component,
        reason=reason,
        category=category,
        count=count,
    )


def record_processed(
    component: str,
    count: int = 1,
    skipped: int = 0,
) -> None:
    """Record items processed by component (for skip rate calculation).

    Args:
        component: Component name
        count: Number of items processed
        skipped: Number of items skipped (optional, for updating skip rate)

    Example:
        >>> record_processed("execution_validator", count=10, skipped=3)
        # Skip rate = 3/10 = 30%
    """
    _processed_counter.inc(value=count, labels={"component": component})

    if skipped > 0:
        total_processed = _processed_counter.get(labels={"component": component})
        total_skipped = _skip_counter.get(labels={"component": component})

        if total_processed > 0:
            skip_rate = total_skipped / total_processed
            _skip_rate_gauge.set(skip_rate, labels={"component": component})

            logger.debug(
                "skip_rate_updated",
                component=component,
                skip_rate_pct=round(skip_rate * 100, 1),
                total_processed=total_processed,
                total_skipped=total_skipped,
            )


# Component-specific helpers for common skip patterns


def record_execution_validator_rejection(
    reason: str,
    market_id: str,
) -> None:
    """Record ExecutionValidator rejection.

    Args:
        reason: Rejection reason (spread_too_wide, price_too_high, insufficient_net_edge, etc.)
        market_id: Market ID (for logging only, not in metrics labels)
    """
    record_skip(
        component="execution_validator",
        reason=reason,
        category="validation",
    )
    logger.info(
        "execution_validator_rejected",
        reason=reason,
        market_id=market_id,
    )


def record_correlation_monitor_skip(
    reason: str,
    count: int = 1,
) -> None:
    """Record CorrelationMonitor skip.

    Args:
        reason: Skip reason (condition_id_markets, insufficient_data, etc.)
        count: Number of markets skipped
    """
    record_skip(
        component="correlation_monitor",
        reason=reason,
        category="risk",
        count=count,
    )


def record_market_filter_rejection(
    reason: str,
    market_id: str,
) -> None:
    """Record MarketFilter rejection.

    Args:
        reason: Rejection reason (low_liquidity, low_volume, etc.)
        market_id: Market ID (for logging only)
    """
    record_skip(
        component="market_filter",
        reason=reason,
        category="filtering",
    )
    logger.debug(
        "market_filter_rejected",
        reason=reason,
        market_id=market_id,
    )


def record_realtime_ingestion_skip(
    reason: str,
    wire_id: Optional[str] = None,
) -> None:
    """Record RealtimeIngestion skip.

    Args:
        reason: Skip reason (heartbeat_unresolved_market, message_parse_error, etc.)
        wire_id: Wire ID (for logging only)
    """
    record_skip(
        component="realtime_ingestion",
        reason=reason,
        category="data_collection",
    )
    if wire_id:
        logger.debug(
            "realtime_ingestion_skip",
            reason=reason,
            wire_id=wire_id,
        )


def record_entry_timing_skip(
    action: str,
    market_id: str,
) -> None:
    """Record EntryTimingOptimizer skip/wait decision.

    Args:
        action: Action taken (WAIT, SKIP)
        market_id: Market ID (for logging only)
    """
    record_skip(
        component="entry_timing_optimizer",
        reason=action.lower(),
        category="timing",
    )
    logger.debug(
        "entry_timing_action",
        action=action,
        market_id=market_id,
    )


def record_orderbook_streaming_skip(
    reason: str,
    market_id: str,
) -> None:
    """Record OrderbookStreaming skip.

    Args:
        reason: Skip reason (not_canonicalized, outcome_not_found, etc.)
        market_id: Market ID (for logging only)
    """
    record_skip(
        component="orderbook_streaming",
        reason=reason,
        category="data_collection",
    )
    logger.debug(
        "orderbook_streaming_skip",
        reason=reason,
        market_id=market_id,
    )


# Observability helpers


def get_skip_summary() -> dict[str, dict]:
    """Get summary of all skip metrics.

    Returns:
        Dictionary with skip counts and rates by component.

    Example:
        {
            "execution_validator": {
                "total_skipped": 150,
                "reasons": {"spread_too_wide": 100, "price_too_high": 50},
                "skip_rate": 0.3
            },
            ...
        }
    """
    summary = {}

    # Get all skip counts grouped by component
    all_skips = _skip_counter.get_all()
    for label_tuple, count in all_skips.items():
        labels = dict(label_tuple)
        component = labels.get("component", "unknown")
        reason = labels.get("reason", "unknown")

        if component not in summary:
            summary[component] = {
                "total_skipped": 0,
                "reasons": {},
            }

        summary[component]["total_skipped"] += count
        summary[component]["reasons"][reason] = count

    # Add skip rates
    all_rates = _skip_rate_gauge.get_all()
    for label_tuple, rate in all_rates.items():
        labels = dict(label_tuple)
        component = labels.get("component", "unknown")

        if component in summary:
            summary[component]["skip_rate"] = round(rate, 3)

    return summary


def log_skip_summary() -> None:
    """Log summary of all skip metrics (useful for debugging)."""
    summary = get_skip_summary()

    logger.info(
        "skip_metrics_summary",
        components=len(summary),
        summary=summary,
    )
