"""
Strategy-Market Affinity Matrix.

Persistent tracking of strategy performance across market categories,
regimes, and individual markets. This is the feedback mechanism that
allows agents to learn which markets they perform well in and which
to avoid.

The affinity matrix stores (strategy × category × regime) → performance
metrics, updated after every backtest run. Agents query this matrix
to select their market universe and set expectations for edge magnitude.

Storage is both in-memory (for fast lookups during backtesting) and
persisted to the database (for cross-session learning).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.types import MarketRegime
from polytrader.data.storage import Database, get_database

logger = get_logger(__name__)


@dataclass
class AffinityEntry:
    """Performance record for a (strategy, category, regime) triple."""

    strategy_name: str
    category: str  # Market category (e.g., "politics", "crypto")
    regime: str  # Market regime (e.g., "calm", "volatile")

    # Performance metrics (updated incrementally)
    sharpe_ratio: float = 0.0
    win_rate: float = 0.0
    avg_pnl: float = 0.0
    total_trades: int = 0
    profit_factor: float = 0.0
    max_drawdown_pct: float = 0.0
    avg_edge: float = 0.0  # Average edge captured per trade

    # Statistical confidence
    sample_size: int = 0  # Number of backtest windows contributing
    confidence_score: float = 0.0  # 0-1, based on sample size and consistency
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Decay tracking
    recent_sharpe: float = 0.0  # Sharpe from last 30 days of backtesting
    baseline_sharpe: float = 0.0  # Sharpe from 90+ days of backtesting
    edge_decay_rate: float = 0.0  # (baseline - recent) / baseline

    @property
    def is_profitable(self) -> bool:
        """Whether this combination has a positive expected value."""
        return self.sharpe_ratio > 0 and self.total_trades >= 10

    @property
    def is_statistically_significant(self) -> bool:
        """Whether we have enough data to trust the metrics."""
        return self.sample_size >= 3 and self.total_trades >= 30

    @property
    def is_decaying(self) -> bool:
        """Whether edge appears to be decaying significantly."""
        return self.edge_decay_rate > 0.3 and self.is_statistically_significant


@dataclass
class AffinityQuery:
    """Query parameters for affinity lookups."""

    strategy_name: Optional[str] = None
    category: Optional[str] = None
    regime: Optional[str] = None
    min_sharpe: Optional[float] = None
    min_win_rate: Optional[float] = None
    min_trades: Optional[int] = None
    min_confidence: Optional[float] = None
    exclude_decaying: bool = False
    max_results: int = 100


class AffinityMatrix:
    """
    Persistent strategy-market performance tracker.

    Maintains a matrix of (strategy × category × regime) → performance
    metrics. Updated after backtests, queried during market selection.

    The matrix supports:
    - Incremental updates (new backtest results merged with existing)
    - Decay-weighted metrics (recent performance weighted more heavily)
    - Confidence scoring (based on sample size and consistency)
    - Database persistence (survives restarts)
    """

    def __init__(
        self,
        database: Optional[Database] = None,
        decay_halflife_days: float = 30.0,
    ) -> None:
        self.database = database or get_database()
        self.decay_halflife_days = decay_halflife_days

        # In-memory cache: (strategy, category, regime) → AffinityEntry
        self._entries: dict[tuple[str, str, str], AffinityEntry] = {}
        self._loaded = False

    def load_from_database(self) -> int:
        """
        Load existing affinity data from the database.

        Returns:
            Number of entries loaded.
        """
        from polytrader.data.storage.models import StrategyMarketAffinityModel

        count = 0
        try:
            with self.database.session() as session:
                rows = session.query(StrategyMarketAffinityModel).all()
                for row in rows:
                    key = (row.strategy_name, row.category, row.regime)
                    entry = AffinityEntry(
                        strategy_name=row.strategy_name,
                        category=row.category,
                        regime=row.regime,
                        sharpe_ratio=float(row.sharpe_ratio or 0),
                        win_rate=float(row.win_rate or 0),
                        avg_pnl=float(row.avg_pnl or 0),
                        total_trades=int(row.total_trades or 0),
                        profit_factor=float(row.profit_factor or 0),
                        max_drawdown_pct=float(row.max_drawdown_pct or 0),
                        avg_edge=float(row.avg_edge or 0),
                        sample_size=int(row.sample_size or 0),
                        confidence_score=float(row.confidence_score or 0),
                        last_updated=row.last_updated or datetime.now(timezone.utc),
                        recent_sharpe=float(row.recent_sharpe or 0),
                        baseline_sharpe=float(row.baseline_sharpe or 0),
                        edge_decay_rate=float(row.edge_decay_rate or 0),
                    )
                    self._entries[key] = entry
                    count += 1
        except Exception as e:
            logger.warning(
                "affinity_matrix_load_failed",
                error=str(e),
                message="Table may not exist yet. Run migration 049.",
            )

        self._loaded = True
        logger.info("affinity_matrix_loaded", entries=count)
        return count

    def save_to_database(self) -> int:
        """
        Persist all in-memory entries to the database.

        Uses upsert semantics: insert if new, update if exists.

        Returns:
            Number of entries saved.
        """
        from polytrader.data.storage.models import StrategyMarketAffinityModel

        count = 0
        try:
            with self.database.session() as session:
                for key, entry in self._entries.items():
                    existing = (
                        session.query(StrategyMarketAffinityModel)
                        .filter_by(
                            strategy_name=entry.strategy_name,
                            category=entry.category,
                            regime=entry.regime,
                        )
                        .first()
                    )

                    if existing:
                        existing.sharpe_ratio = entry.sharpe_ratio
                        existing.win_rate = entry.win_rate
                        existing.avg_pnl = entry.avg_pnl
                        existing.total_trades = entry.total_trades
                        existing.profit_factor = entry.profit_factor
                        existing.max_drawdown_pct = entry.max_drawdown_pct
                        existing.avg_edge = entry.avg_edge
                        existing.sample_size = entry.sample_size
                        existing.confidence_score = entry.confidence_score
                        existing.last_updated = entry.last_updated
                        existing.recent_sharpe = entry.recent_sharpe
                        existing.baseline_sharpe = entry.baseline_sharpe
                        existing.edge_decay_rate = entry.edge_decay_rate
                    else:
                        new_row = StrategyMarketAffinityModel(
                            strategy_name=entry.strategy_name,
                            category=entry.category,
                            regime=entry.regime,
                            sharpe_ratio=entry.sharpe_ratio,
                            win_rate=entry.win_rate,
                            avg_pnl=entry.avg_pnl,
                            total_trades=entry.total_trades,
                            profit_factor=entry.profit_factor,
                            max_drawdown_pct=entry.max_drawdown_pct,
                            avg_edge=entry.avg_edge,
                            sample_size=entry.sample_size,
                            confidence_score=entry.confidence_score,
                            last_updated=entry.last_updated,
                            recent_sharpe=entry.recent_sharpe,
                            baseline_sharpe=entry.baseline_sharpe,
                            edge_decay_rate=entry.edge_decay_rate,
                        )
                        session.add(new_row)
                    count += 1

                session.commit()
        except Exception as e:
            logger.error(
                "affinity_matrix_save_failed",
                error=str(e),
            )
            raise

        logger.info("affinity_matrix_saved", entries=count)
        return count

    def update_from_backtest(
        self,
        strategy_name: str,
        category: str,
        regime: str,
        sharpe_ratio: float,
        win_rate: float,
        avg_pnl: float,
        total_trades: int,
        profit_factor: float = 0.0,
        max_drawdown_pct: float = 0.0,
        is_recent: bool = True,
    ) -> AffinityEntry:
        """
        Update the affinity matrix with results from a backtest run.

        Uses exponential moving average to merge new results with existing,
        weighting recent results more heavily.

        Args:
            strategy_name: Name of the strategy.
            category: Market category tested.
            regime: Market regime during test.
            sharpe_ratio: Sharpe from this backtest window.
            win_rate: Win rate from this window.
            avg_pnl: Average P&L per trade.
            total_trades: Number of trades in this window.
            profit_factor: Profit factor.
            max_drawdown_pct: Max drawdown percentage.
            is_recent: Whether this is a recent window (for decay tracking).

        Returns:
            Updated AffinityEntry.
        """
        import math

        key = (strategy_name, category, regime)
        entry = self._entries.get(key)

        if entry is None:
            # First observation
            entry = AffinityEntry(
                strategy_name=strategy_name,
                category=category,
                regime=regime,
                sharpe_ratio=sharpe_ratio,
                win_rate=win_rate,
                avg_pnl=avg_pnl,
                total_trades=total_trades,
                profit_factor=profit_factor,
                max_drawdown_pct=max_drawdown_pct,
                sample_size=1,
                last_updated=datetime.now(timezone.utc),
            )
            if is_recent:
                entry.recent_sharpe = sharpe_ratio
            else:
                entry.baseline_sharpe = sharpe_ratio
        else:
            # Exponential moving average merge
            # Weight based on how many samples we already have
            n = entry.sample_size
            # Decay factor: newer observations matter more
            alpha = 2.0 / (n + 2)  # Standard EMA decay

            entry.sharpe_ratio = alpha * sharpe_ratio + (1 - alpha) * entry.sharpe_ratio
            entry.win_rate = alpha * win_rate + (1 - alpha) * entry.win_rate
            entry.avg_pnl = alpha * avg_pnl + (1 - alpha) * entry.avg_pnl
            entry.total_trades += total_trades
            entry.profit_factor = (
                alpha * profit_factor + (1 - alpha) * entry.profit_factor
            )
            entry.max_drawdown_pct = max(
                entry.max_drawdown_pct, max_drawdown_pct
            )
            entry.sample_size += 1
            entry.last_updated = datetime.now(timezone.utc)

            # Update decay tracking
            if is_recent:
                entry.recent_sharpe = (
                    alpha * sharpe_ratio + (1 - alpha) * entry.recent_sharpe
                )
            else:
                entry.baseline_sharpe = (
                    alpha * sharpe_ratio + (1 - alpha) * entry.baseline_sharpe
                )

            if entry.baseline_sharpe > 0:
                entry.edge_decay_rate = max(
                    0.0,
                    (entry.baseline_sharpe - entry.recent_sharpe)
                    / entry.baseline_sharpe,
                )

        # Update confidence score
        entry.confidence_score = self._calculate_confidence(entry)

        self._entries[key] = entry
        return entry

    def query(self, query: AffinityQuery) -> list[AffinityEntry]:
        """
        Query the affinity matrix with filters.

        Args:
            query: Query parameters.

        Returns:
            List of matching AffinityEntry records, sorted by Sharpe descending.
        """
        if not self._loaded:
            self.load_from_database()

        results: list[AffinityEntry] = []
        for entry in self._entries.values():
            # Apply filters
            if query.strategy_name and entry.strategy_name != query.strategy_name:
                continue
            if query.category and entry.category != query.category:
                continue
            if query.regime and entry.regime != query.regime:
                continue
            if query.min_sharpe is not None and entry.sharpe_ratio < query.min_sharpe:
                continue
            if query.min_win_rate is not None and entry.win_rate < query.min_win_rate:
                continue
            if query.min_trades is not None and entry.total_trades < query.min_trades:
                continue
            if (
                query.min_confidence is not None
                and entry.confidence_score < query.min_confidence
            ):
                continue
            if query.exclude_decaying and entry.is_decaying:
                continue

            results.append(entry)

        # Sort by Sharpe descending
        results.sort(key=lambda e: -e.sharpe_ratio)
        return results[: query.max_results]

    def get_best_categories_for_strategy(
        self,
        strategy_name: str,
        min_trades: int = 30,
        min_confidence: float = 0.3,
        exclude_decaying: bool = True,
    ) -> list[tuple[str, float]]:
        """
        Get the best-performing categories for a strategy.

        This is the key method for performance-based market selection:
        agents call this to decide which market categories to focus on.

        Args:
            strategy_name: Strategy to query.
            min_trades: Minimum trades for inclusion.
            min_confidence: Minimum confidence score.
            exclude_decaying: Whether to exclude decaying edges.

        Returns:
            List of (category, sharpe_ratio) sorted by performance.
        """
        entries = self.query(
            AffinityQuery(
                strategy_name=strategy_name,
                min_trades=min_trades,
                min_confidence=min_confidence,
                exclude_decaying=exclude_decaying,
            )
        )

        # Aggregate across regimes to get per-category performance
        category_perf: dict[str, list[float]] = {}
        category_trades: dict[str, int] = {}
        for entry in entries:
            if entry.category not in category_perf:
                category_perf[entry.category] = []
                category_trades[entry.category] = 0
            category_perf[entry.category].append(entry.sharpe_ratio)
            category_trades[entry.category] += entry.total_trades

        # Weighted average Sharpe by category
        result: list[tuple[str, float]] = []
        for cat, sharpes in category_perf.items():
            if category_trades[cat] >= min_trades:
                avg_sharpe = sum(sharpes) / len(sharpes)
                result.append((cat, avg_sharpe))

        result.sort(key=lambda x: -x[1])
        return result

    def get_worst_categories_for_strategy(
        self,
        strategy_name: str,
        min_trades: int = 30,
    ) -> list[tuple[str, float]]:
        """
        Get the worst-performing categories for a strategy.

        Agents use this to build exclusion lists.

        Returns:
            List of (category, sharpe_ratio) sorted worst-first.
        """
        entries = self.query(
            AffinityQuery(
                strategy_name=strategy_name,
                min_trades=min_trades,
                min_sharpe=-999,  # Include negative Sharpe
            )
        )

        category_perf: dict[str, list[float]] = {}
        category_trades: dict[str, int] = {}
        for entry in entries:
            if entry.category not in category_perf:
                category_perf[entry.category] = []
                category_trades[entry.category] = 0
            category_perf[entry.category].append(entry.sharpe_ratio)
            category_trades[entry.category] += entry.total_trades

        result: list[tuple[str, float]] = []
        for cat, sharpes in category_perf.items():
            if category_trades[cat] >= min_trades:
                avg_sharpe = sum(sharpes) / len(sharpes)
                if avg_sharpe < 0:
                    result.append((cat, avg_sharpe))

        result.sort(key=lambda x: x[1])  # Worst first
        return result

    def get_decaying_strategies(
        self,
        decay_threshold: float = 0.3,
    ) -> list[AffinityEntry]:
        """
        Find strategy-category combinations where edge is decaying.

        Agents use this to trigger re-optimization.

        Returns:
            List of decaying AffinityEntry records.
        """
        return [
            entry
            for entry in self._entries.values()
            if entry.edge_decay_rate >= decay_threshold
            and entry.is_statistically_significant
        ]

    def get_strategy_summary(self, strategy_name: str) -> dict:
        """
        Get an overall summary of strategy performance across all categories.

        Returns:
            Dict with aggregate metrics and per-category breakdown.
        """
        entries = self.query(AffinityQuery(strategy_name=strategy_name))

        if not entries:
            return {
                "strategy_name": strategy_name,
                "total_categories": 0,
                "total_trades": 0,
                "overall_sharpe": 0.0,
                "categories": {},
            }

        total_trades = sum(e.total_trades for e in entries)
        # Trade-weighted Sharpe
        weighted_sharpe = (
            sum(e.sharpe_ratio * e.total_trades for e in entries)
            / total_trades
            if total_trades > 0
            else 0.0
        )

        categories: dict[str, dict] = {}
        for entry in entries:
            if entry.category not in categories:
                categories[entry.category] = {
                    "sharpe": entry.sharpe_ratio,
                    "win_rate": entry.win_rate,
                    "trades": entry.total_trades,
                    "decaying": entry.is_decaying,
                }

        return {
            "strategy_name": strategy_name,
            "total_categories": len(categories),
            "total_trades": total_trades,
            "overall_sharpe": weighted_sharpe,
            "best_category": entries[0].category if entries else None,
            "best_sharpe": entries[0].sharpe_ratio if entries else 0.0,
            "decaying_count": sum(1 for e in entries if e.is_decaying),
            "categories": categories,
        }

    @staticmethod
    def _calculate_confidence(entry: AffinityEntry) -> float:
        """
        Calculate confidence score based on sample size and consistency.

        Confidence increases with more samples and more trades,
        following a logistic curve that saturates at 1.0.
        """
        import math

        # Sample size contribution (saturates around 10 samples)
        sample_conf = 1.0 - math.exp(-0.3 * entry.sample_size)

        # Trade count contribution (saturates around 100 trades)
        trade_conf = 1.0 - math.exp(-0.03 * entry.total_trades)

        return 0.5 * sample_conf + 0.5 * trade_conf
