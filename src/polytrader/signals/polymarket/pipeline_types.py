"""
Typed dataclasses for the trade planning pipeline stages.

These define the contracts between pipeline stages. Each stage receives
typed input and produces typed output. No mutable shared state crosses
stage boundaries except for PipelineAccumulators (timings, counters).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from polytrader.analytics.context.models import MarketContext
    from polytrader.analytics.biases.exploitability_service import MarketExploitabilityMetrics
    from polytrader.analytics.factors.factor_calculator import MarketFactors
    from polytrader.analytics.factors.open_interest_factor import OpenInterestFactors
    from polytrader.core.models import Order
    from polytrader.core.models_polymarket import Market
    from polytrader.signals.polymarket.market_conditions import MarketConditions
    from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal
    from polytrader.signals.polymarket.strategies.base_strategy import BaseStrategy
    from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
    from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
    from polytrader.signals.polymarket.strategy_selector import StrategySelection


# ─── Pipeline-level shared accumulators (mutable, passed by reference) ───


@dataclass
class PipelineAccumulators:
    """Mutable counters and timings shared across all stages.

    Accumulated across the per-market loop and reported at the end.
    Passed by reference to each stage so mutations are visible in the orchestrator.
    """

    timings: dict[str, float] = field(default_factory=lambda: {
        "total": 0.0,
        "position_loading": 0.0,
        "strategy_selection": 0.0,
        "signal_generation": 0.0,
        "signal_aggregation": 0.0,
        "order_creation": 0.0,
        "hrp_optimization": 0.0,
        "exploitability_check": 0.0,
        "batch_market_data_load": 0.0,
        "batch_factor_load": 0.0,
    })

    skip_counters: dict[str, int] = field(default_factory=lambda: {
        "no_strategies_selected": 0,
        "no_strategies_match_preferences": 0,
        "no_signals_generated": 0,
        "aggregation_empty": 0,  # Signals lost during aggregation (confidence/direction thresholds)
        "signals_below_threshold": 0,
        "signals_rejected": 0,
        "signals_processed": 0,
        # Granular Stage 6 rejection counters (previously invisible)
        "timing_deferred": 0,
        "timing_skipped": 0,
        "slippage_rejected": 0,
        "order_creation_failed": 0,
        "exit_signal_no_position": 0,
        "exit_orders_created": 0,
    })

    # Tracks which execution_validator check killed each signal
    execution_rejection_reasons: dict[str, int] = field(default_factory=dict)

    # Per-rejection detail: actual values vs thresholds (capped at 20 entries)
    execution_rejection_details: list[dict[str, Any]] = field(default_factory=list)

    # Stage-level funnel: how many markets reached each stage
    stage_funnel: dict[str, int] = field(default_factory=lambda: {
        "markets_offered": 0,
        "markets_enriched": 0,
        "markets_with_strategies": 0,
        "markets_with_signals": 0,
        "markets_with_aggregated": 0,
        "markets_with_orders": 0,
        "markets_errored": 0,
    })


# ─── Stage 1 output: Pipeline initialization ───


@dataclass
class PipelineState:
    """Output of Stage 1 (initialization). Context for the entire pipeline run.

    Contains everything computed once and shared across all market iterations.
    The accumulators field is mutable; all other fields should be treated as read-only.
    """

    current_positions: dict[str, Any]
    """market_id -> Position (expunged from ORM session)."""

    regime_position_scale: float
    """Regime-adjusted position scale (1.0 = no scaling)."""

    context: "StrategyContext"
    """Base StrategyContext. Will be cloned per-market via dataclasses.replace()."""

    market_data_cache: dict[str, Any]
    """market_id -> MarketData from batch pre-load."""

    factor_cache: dict[str, Any]
    """market_id -> MarketFactors from batch pre-load."""

    markets_to_process: list[Any]
    """Markets to iterate over (after cap + slicing)."""

    account_equity: Decimal
    """Account equity for this pipeline run."""

    max_trades: int
    """Maximum number of trades to plan this cycle."""

    min_signal_strength: float
    """Minimum signal strength threshold for order creation."""

    markets: list[Any]
    """Original unsliced market list (needed by HRP optimization)."""

    accumulators: PipelineAccumulators
    """Mutable accumulators for timings and skip counters."""


# ─── Stage 2 output: Per-market context enrichment ───


@dataclass
class EnrichedMarketContext:
    """Output of Stage 2 (per-market enrichment).

    Contains the market, analyzed conditions, and all enrichment data.
    The StrategyContext has been cloned with per-market fields set.
    """

    market: Any  # Market
    conditions: Any  # MarketConditions
    context: "StrategyContext"
    """StrategyContext with market_conditions, market_context,
    exploitability_metrics, and open_interest set for THIS market."""


# ─── Stage 3 output: Strategy selection and filtering ───


@dataclass
class SelectedStrategies:
    """Output of Stage 3 (strategy selection + preference filtering).

    Contains strategy instances that survived both meta-strategy
    selection and per-strategy market preference filtering.
    """

    market: Any  # Market
    context: "StrategyContext"
    strategies: list[Any]  # list[BaseStrategy]
    """Strategy instances that passed selection + preference filter."""

    strategy_selections: list[Any]  # list[StrategySelection]
    """Raw selections from StrategySelector (kept for diagnostics)."""


# ─── Stage 4 output: Signal generation ───


@dataclass
class GeneratedSignals:
    """Output of Stage 4 (signal generation).

    Contains the raw StrategyResults from SignalEngine.
    The results list MUST travel forward because
    get_representative_strategy_result() needs it during order creation.
    """

    market: Any  # Market
    context: "StrategyContext"
    results: list[Any]  # list[StrategyResult]
    """Raw strategy results from SignalEngine.generate_signals_sync().
    MUST be preserved for get_representative_strategy_result() in Stage 6."""

    total_signals: int
    """Sum of len(r.signals) for r in results."""


# ─── Stage 5 output: Signal aggregation ───


@dataclass
class AggregatedSignals:
    """Output of Stage 5 (signal aggregation + optional unified/UMA signals).

    Contains the final list of aggregated signals ready for order creation,
    plus the original results needed for representative result lookup.
    """

    market: Any  # Market
    context: "StrategyContext"
    aggregated_signals: list[Any]  # list[AggregatedSignal]
    results: list[Any]  # list[StrategyResult]
    """Original results, forwarded from Stage 4 for
    get_representative_strategy_result() in Stage 6."""
