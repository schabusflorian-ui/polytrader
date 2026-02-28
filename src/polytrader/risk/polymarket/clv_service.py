"""
Unified CLV (Closing Line Value) Service.

CLV is the gold standard for edge verification in professional betting.
Ed Thorp: "If you can't beat the closing line consistently, you don't have an edge."

This service provides:
1. Unified CLV tracking for live and backtest
2. Statistical edge validation with significance testing
3. Time-windowed CLV analysis (7d, 30d, 90d)
4. Strategy-level CLV reporting and alerts
5. Edge degradation detection

Key Insight: CLV validates edge WITHOUT needing probability estimation.
If you consistently beat the closing line, you have edge - regardless of
how you generate your signals.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional, Any
import math
import statistics

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class EdgeValidationStatus(Enum):
    """Status of edge validation for a strategy."""
    
    VALIDATED = "validated"  # Statistically significant positive CLV
    PROMISING = "promising"  # Positive CLV but not yet significant
    INSUFFICIENT_DATA = "insufficient_data"  # Not enough samples
    NO_EDGE = "no_edge"  # CLV not significantly positive
    DEGRADING = "degrading"  # Edge declining over time
    LOST_EDGE = "lost_edge"  # Previously validated, now negative


@dataclass
class CLVRecord:
    """Single CLV measurement."""
    
    bet_id: str
    market_id: str
    outcome_id: str
    strategy_name: str
    entry_price: Decimal
    closing_price: Decimal
    clv: float  # (closing - entry) / entry for LONG
    clv_dollars: Decimal
    side: str  # 'buy' or 'sell'
    bet_size: Decimal
    timestamp: datetime
    category: Optional[str] = None
    
    @property
    def is_positive(self) -> bool:
        return self.clv > 0


@dataclass
class CLVStatistics:
    """Statistical summary of CLV performance."""
    
    strategy_name: str
    period: str  # "7d", "30d", "90d", "all"
    
    # Sample info
    sample_size: int
    first_bet: Optional[datetime]
    last_bet: Optional[datetime]
    
    # CLV metrics
    mean_clv: float
    median_clv: float
    std_clv: float
    positive_clv_rate: float
    total_clv_dollars: Decimal
    
    # Statistical significance
    t_statistic: Optional[float]
    p_value: Optional[float]
    confidence_interval_lower: float
    confidence_interval_upper: float
    is_significant: bool
    
    # Edge validation
    validation_status: EdgeValidationStatus
    
    # Trend analysis
    recent_trend: Optional[float] = None  # CLV trend over last 10 bets
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "strategy_name": self.strategy_name,
            "period": self.period,
            "sample_size": self.sample_size,
            "mean_clv": self.mean_clv,
            "median_clv": self.median_clv,
            "std_clv": self.std_clv,
            "positive_clv_rate": self.positive_clv_rate,
            "total_clv_dollars": float(self.total_clv_dollars),
            "t_statistic": self.t_statistic,
            "p_value": self.p_value,
            "confidence_interval": [self.confidence_interval_lower, self.confidence_interval_upper],
            "is_significant": self.is_significant,
            "validation_status": self.validation_status.value,
            "recent_trend": self.recent_trend,
        }


@dataclass
class EdgeAlert:
    """Alert for edge degradation or loss."""
    
    strategy_name: str
    alert_type: str  # "degradation", "lost_edge", "recovered"
    severity: str  # "warning", "critical"
    message: str
    current_clv: float
    previous_clv: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class CLVService:
    """Unified CLV tracking and edge validation service.
    
    This is the recommended way to validate strategy edge:
    
    1. Record CLV for each bet (entry price vs closing price)
    2. Aggregate CLV statistics per strategy
    3. Test for statistical significance
    4. Monitor for edge degradation
    
    Usage:
        service = CLVService()
        
        # Record a bet
        service.record_clv(
            bet_id="bet-123",
            market_id="market-456",
            outcome_id="yes",
            strategy_name="mean_reversion",
            entry_price=Decimal("0.55"),
            closing_price=Decimal("0.60"),
            bet_size=Decimal("100"),
            side="buy",
        )
        
        # Get statistics
        stats = service.get_strategy_statistics("mean_reversion", period="30d")
        
        # Validate edge
        if stats.validation_status == EdgeValidationStatus.VALIDATED:
            print(f"Strategy has validated edge: {stats.mean_clv:.2%}")
    """
    
    # Configuration
    MIN_SAMPLES_FOR_SIGNIFICANCE = 30
    SIGNIFICANCE_LEVEL = 0.05  # 95% confidence
    DEGRADATION_THRESHOLD = -0.02  # Alert if recent CLV drops by 2%
    
    def __init__(self, max_history_days: int = 365):
        """Initialize CLV service.
        
        Args:
            max_history_days: Maximum days of CLV history to retain.
        """
        self.max_history_days = max_history_days
        self._records: list[CLVRecord] = []
        self._records_by_strategy: dict[str, list[CLVRecord]] = defaultdict(list)
        self._alerts: list[EdgeAlert] = []
        self._last_statistics: dict[str, CLVStatistics] = {}
    
    def record_clv(
        self,
        bet_id: str,
        market_id: str,
        outcome_id: str,
        strategy_name: str,
        entry_price: Decimal,
        closing_price: Decimal,
        bet_size: Decimal,
        side: str,
        category: Optional[str] = None,
        timestamp: Optional[datetime] = None,
    ) -> CLVRecord:
        """Record a CLV measurement.
        
        CLV = (closing_price - entry_price) / entry_price for buys
        CLV = (entry_price - closing_price) / entry_price for sells
        
        Args:
            bet_id: Unique bet identifier.
            market_id: Market ID.
            outcome_id: Outcome ID.
            strategy_name: Strategy that generated this bet.
            entry_price: Price at entry.
            closing_price: Final market price before resolution.
            bet_size: Size of bet in dollars.
            side: 'buy' or 'sell'.
            category: Optional market category.
            timestamp: Optional timestamp (defaults to now).
            
        Returns:
            CLVRecord with calculated CLV.
        """
        timestamp = timestamp or datetime.now(timezone.utc)
        
        # Calculate CLV
        if side.lower() == "buy":
            clv = float((closing_price - entry_price) / entry_price) if entry_price > 0 else 0.0
        else:  # sell
            clv = float((entry_price - closing_price) / entry_price) if entry_price > 0 else 0.0
        
        # Calculate CLV in dollars
        clv_dollars = bet_size * Decimal(str(clv))
        
        record = CLVRecord(
            bet_id=bet_id,
            market_id=market_id,
            outcome_id=outcome_id,
            strategy_name=strategy_name,
            entry_price=entry_price,
            closing_price=closing_price,
            clv=clv,
            clv_dollars=clv_dollars,
            side=side.lower(),
            bet_size=bet_size,
            timestamp=timestamp,
            category=category,
        )
        
        self._records.append(record)
        self._records_by_strategy[strategy_name].append(record)
        
        logger.info(
            "clv_recorded",
            bet_id=bet_id,
            strategy=strategy_name,
            entry_price=float(entry_price),
            closing_price=float(closing_price),
            clv=f"{clv:.4f}",
            clv_dollars=float(clv_dollars),
            is_positive=clv > 0,
        )
        
        # Check for edge degradation
        self._check_edge_degradation(strategy_name)
        
        return record
    
    def get_strategy_statistics(
        self,
        strategy_name: str,
        period: str = "30d",
    ) -> CLVStatistics:
        """Get CLV statistics for a strategy.
        
        Args:
            strategy_name: Strategy to analyze.
            period: Time period ("7d", "30d", "90d", "all").
            
        Returns:
            CLVStatistics with edge validation status.
        """
        # Get records for strategy
        records = self._records_by_strategy.get(strategy_name, [])
        
        # Filter by period
        if period != "all":
            days = int(period.replace("d", ""))
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            records = [r for r in records if r.timestamp >= cutoff]
        
        # Handle empty data
        if not records:
            return CLVStatistics(
                strategy_name=strategy_name,
                period=period,
                sample_size=0,
                first_bet=None,
                last_bet=None,
                mean_clv=0.0,
                median_clv=0.0,
                std_clv=0.0,
                positive_clv_rate=0.0,
                total_clv_dollars=Decimal("0"),
                t_statistic=None,
                p_value=None,
                confidence_interval_lower=0.0,
                confidence_interval_upper=0.0,
                is_significant=False,
                validation_status=EdgeValidationStatus.INSUFFICIENT_DATA,
            )
        
        # Calculate basic statistics
        clv_values = [r.clv for r in records]
        n = len(clv_values)
        mean_clv = statistics.mean(clv_values)
        median_clv = statistics.median(clv_values)
        std_clv = statistics.stdev(clv_values) if n > 1 else 0.0
        positive_rate = sum(1 for c in clv_values if c > 0) / n
        total_dollars = sum(r.clv_dollars for r in records)
        
        # Calculate statistical significance (t-test: mean > 0)
        t_stat = None
        p_value = None
        ci_lower = 0.0
        ci_upper = 0.0
        is_significant = False
        
        if n >= self.MIN_SAMPLES_FOR_SIGNIFICANCE and std_clv > 0:
            # t-statistic for testing if mean > 0
            se = std_clv / math.sqrt(n)
            t_stat = mean_clv / se
            
            # One-tailed p-value (we care if CLV > 0)
            # Using approximation for t-distribution
            p_value = self._approximate_t_pvalue(t_stat, n - 1)
            
            # 95% confidence interval
            t_critical = 1.96  # Approximate for large n
            ci_lower = mean_clv - t_critical * se
            ci_upper = mean_clv + t_critical * se
            
            is_significant = p_value < self.SIGNIFICANCE_LEVEL and mean_clv > 0
        
        # Determine validation status
        validation_status = self._determine_validation_status(
            n, mean_clv, is_significant, strategy_name
        )
        
        # Calculate recent trend (last 10 bets vs previous 10)
        recent_trend = None
        if n >= 20:
            recent_10 = [r.clv for r in sorted(records, key=lambda x: x.timestamp)[-10:]]
            previous_10 = [r.clv for r in sorted(records, key=lambda x: x.timestamp)[-20:-10]]
            recent_trend = statistics.mean(recent_10) - statistics.mean(previous_10)
        
        stats = CLVStatistics(
            strategy_name=strategy_name,
            period=period,
            sample_size=n,
            first_bet=min(r.timestamp for r in records),
            last_bet=max(r.timestamp for r in records),
            mean_clv=mean_clv,
            median_clv=median_clv,
            std_clv=std_clv,
            positive_clv_rate=positive_rate,
            total_clv_dollars=total_dollars,
            t_statistic=t_stat,
            p_value=p_value,
            confidence_interval_lower=ci_lower,
            confidence_interval_upper=ci_upper,
            is_significant=is_significant,
            validation_status=validation_status,
            recent_trend=recent_trend,
        )
        
        # Cache for comparison
        self._last_statistics[strategy_name] = stats
        
        logger.info(
            "clv_statistics_calculated",
            strategy=strategy_name,
            period=period,
            sample_size=n,
            mean_clv=f"{mean_clv:.4f}",
            positive_rate=f"{positive_rate:.2%}",
            is_significant=is_significant,
            validation_status=validation_status.value,
        )
        
        return stats
    
    def validate_strategy_edge(
        self,
        strategy_name: str,
        period: str = "30d",
    ) -> tuple[bool, EdgeValidationStatus, str]:
        """Validate if a strategy has statistically significant edge.
        
        This is the key method for edge validation:
        - Returns True if strategy has validated positive CLV
        - Provides status and explanation
        
        Args:
            strategy_name: Strategy to validate.
            period: Time period to analyze.
            
        Returns:
            Tuple of (has_edge: bool, status: EdgeValidationStatus, explanation: str).
        """
        stats = self.get_strategy_statistics(strategy_name, period)
        
        if stats.validation_status == EdgeValidationStatus.VALIDATED:
            explanation = (
                f"Strategy has validated edge. Mean CLV: {stats.mean_clv:.2%}, "
                f"p-value: {stats.p_value:.4f}, sample size: {stats.sample_size}"
            )
            return True, stats.validation_status, explanation
        
        elif stats.validation_status == EdgeValidationStatus.PROMISING:
            explanation = (
                f"Strategy shows positive CLV ({stats.mean_clv:.2%}) but not yet "
                f"statistically significant. Need more samples ({stats.sample_size} < {self.MIN_SAMPLES_FOR_SIGNIFICANCE})"
            )
            return False, stats.validation_status, explanation
        
        elif stats.validation_status == EdgeValidationStatus.INSUFFICIENT_DATA:
            explanation = f"Insufficient data for validation. Only {stats.sample_size} samples."
            return False, stats.validation_status, explanation
        
        elif stats.validation_status == EdgeValidationStatus.DEGRADING:
            explanation = (
                f"Edge degradation detected. Recent CLV trend: {stats.recent_trend:.2%}. "
                f"Consider pausing strategy for review."
            )
            return False, stats.validation_status, explanation
        
        else:  # NO_EDGE or LOST_EDGE
            explanation = (
                f"No statistically significant edge detected. "
                f"Mean CLV: {stats.mean_clv:.2%}, positive rate: {stats.positive_clv_rate:.1%}"
            )
            return False, stats.validation_status, explanation
    
    def get_all_strategy_statistics(
        self,
        period: str = "30d",
    ) -> dict[str, CLVStatistics]:
        """Get CLV statistics for all strategies.
        
        Args:
            period: Time period to analyze.
            
        Returns:
            Dict mapping strategy name to statistics.
        """
        result = {}
        for strategy_name in self._records_by_strategy.keys():
            result[strategy_name] = self.get_strategy_statistics(strategy_name, period)
        return result
    
    def get_strategy_ranking(
        self,
        period: str = "30d",
        min_samples: int = 10,
    ) -> list[tuple[str, CLVStatistics]]:
        """Get strategies ranked by CLV.
        
        Args:
            period: Time period to analyze.
            min_samples: Minimum samples required.
            
        Returns:
            List of (strategy_name, statistics) sorted by mean CLV descending.
        """
        all_stats = self.get_all_strategy_statistics(period)
        
        # Filter by minimum samples
        filtered = [
            (name, stats) for name, stats in all_stats.items()
            if stats.sample_size >= min_samples
        ]
        
        # Sort by mean CLV descending
        return sorted(filtered, key=lambda x: x[1].mean_clv, reverse=True)
    
    def get_alerts(self, since: Optional[datetime] = None) -> list[EdgeAlert]:
        """Get edge alerts.
        
        Args:
            since: Only return alerts after this time.
            
        Returns:
            List of EdgeAlert objects.
        """
        if since:
            return [a for a in self._alerts if a.timestamp >= since]
        return self._alerts.copy()
    
    def _determine_validation_status(
        self,
        n: int,
        mean_clv: float,
        is_significant: bool,
        strategy_name: str,
    ) -> EdgeValidationStatus:
        """Determine edge validation status."""
        if n < self.MIN_SAMPLES_FOR_SIGNIFICANCE:
            if mean_clv > 0:
                return EdgeValidationStatus.PROMISING
            return EdgeValidationStatus.INSUFFICIENT_DATA
        
        if is_significant and mean_clv > 0:
            # Check for degradation
            prev_stats = self._last_statistics.get(strategy_name)
            if prev_stats and prev_stats.is_significant:
                if mean_clv < prev_stats.mean_clv - 0.02:
                    return EdgeValidationStatus.DEGRADING
            return EdgeValidationStatus.VALIDATED
        
        if mean_clv <= 0:
            # Check if previously validated
            prev_stats = self._last_statistics.get(strategy_name)
            if prev_stats and prev_stats.validation_status == EdgeValidationStatus.VALIDATED:
                return EdgeValidationStatus.LOST_EDGE
            return EdgeValidationStatus.NO_EDGE
        
        return EdgeValidationStatus.PROMISING
    
    def _check_edge_degradation(self, strategy_name: str) -> None:
        """Check for edge degradation and generate alerts."""
        records = self._records_by_strategy.get(strategy_name, [])
        if len(records) < 20:
            return
        
        # Compare last 10 bets to previous 10
        sorted_records = sorted(records, key=lambda x: x.timestamp)
        recent_10 = [r.clv for r in sorted_records[-10:]]
        previous_10 = [r.clv for r in sorted_records[-20:-10]]
        
        recent_avg = statistics.mean(recent_10)
        previous_avg = statistics.mean(previous_10)
        change = recent_avg - previous_avg
        
        if change < self.DEGRADATION_THRESHOLD:
            alert = EdgeAlert(
                strategy_name=strategy_name,
                alert_type="degradation",
                severity="warning" if change > -0.05 else "critical",
                message=f"CLV degradation detected: {previous_avg:.2%} -> {recent_avg:.2%}",
                current_clv=recent_avg,
                previous_clv=previous_avg,
            )
            self._alerts.append(alert)
            
            logger.warning(
                "edge_degradation_alert",
                strategy=strategy_name,
                previous_clv=f"{previous_avg:.2%}",
                current_clv=f"{recent_avg:.2%}",
                change=f"{change:.2%}",
            )
    
    def _approximate_t_pvalue(self, t_stat: float, df: int) -> float:
        """Approximate one-tailed p-value for t-distribution.
        
        Uses normal approximation for large df, which is sufficient
        for our use case (n >= 30).
        """
        # For one-tailed test (testing if mean > 0)
        # p-value = P(T > t_stat) where T ~ t(df)
        
        # Normal approximation for large df
        from math import erf, sqrt
        
        # Standard normal CDF approximation
        def norm_cdf(x):
            return (1.0 + erf(x / sqrt(2.0))) / 2.0
        
        # For positive t_stat, one-tailed p-value
        return 1.0 - norm_cdf(t_stat)
    
    def prune_old_records(self) -> int:
        """Remove records older than max_history_days.
        
        Returns:
            Number of records removed.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.max_history_days)
        original_count = len(self._records)
        
        # Filter main list
        self._records = [r for r in self._records if r.timestamp >= cutoff]
        
        # Filter by-strategy lists
        for strategy_name in self._records_by_strategy:
            self._records_by_strategy[strategy_name] = [
                r for r in self._records_by_strategy[strategy_name]
                if r.timestamp >= cutoff
            ]
        
        removed = original_count - len(self._records)
        if removed > 0:
            logger.info("clv_records_pruned", count=removed)
        
        return removed


# Global service instance
_service: Optional[CLVService] = None


def get_clv_service() -> CLVService:
    """Get global CLV service instance."""
    global _service
    if _service is None:
        _service = CLVService()
    return _service
