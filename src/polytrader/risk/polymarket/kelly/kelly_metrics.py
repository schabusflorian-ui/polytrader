"""
Metrics and observability for Kelly bet sizing engine.

Provides structured metrics export, performance attribution,
and calibration accuracy tracking.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class KellyMetrics:
    """Comprehensive metrics for Kelly engine."""
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Timestamp of metrics snapshot."""
    
    # Position sizing metrics
    kelly_fraction: float = 0.0
    """Kelly fraction calculated."""
    
    kelly_fraction_used: float = 0.0
    """Kelly fraction actually used (after constraints)."""
    
    position_size: Decimal = Decimal("0")
    """Position size recommended."""
    
    # Edge and probability metrics
    edge_before_fees: float = 0.0
    """Edge before transaction costs."""
    
    edge_after_fees: float = 0.0
    """Edge after transaction costs."""
    
    calibrated_probability: float = 0.0
    """Calibrated probability."""
    
    probability_uncertainty: float = 0.0
    """Uncertainty in probability estimate."""
    
    calibration_accuracy: Optional[float] = None
    """Calibration accuracy (realized vs predicted)."""
    
    # Execution metrics
    slippage: Decimal = Decimal("0")
    """Slippage incurred."""
    
    market_impact: Decimal = Decimal("0")
    """Market impact."""
    
    effective_price: Decimal = Decimal("0")
    """Effective execution price."""
    
    # Risk metrics
    var_95: Optional[float] = None
    """Value at Risk at 95%."""
    
    cvar_95: Optional[float] = None
    """Conditional VaR at 95%."""
    
    tail_index: Optional[float] = None
    """Tail index (fat-tail measure)."""
    
    risk_of_ruin: Optional[float] = None
    """Risk of ruin estimate."""
    
    # Portfolio metrics
    total_kelly_fraction: float = 0.0
    """Total Kelly fraction across all active bets."""
    
    num_active_bets: int = 0
    """Number of active bets."""
    
    # Performance metrics
    expected_return: float = 0.0
    """Expected return."""
    
    sharpe_estimate: Optional[float] = None
    """Estimated Sharpe ratio."""
    
    # Additional context
    bet_id: Optional[str] = None
    """Bet identifier."""
    
    strategy_name: Optional[str] = None
    """Strategy name."""
    
    market_id: Optional[str] = None
    """Market identifier."""
    
    warnings: list[str] = field(default_factory=list)
    """Warnings generated."""
    
    def to_dict(self) -> dict[str, Any]:
        """Convert metrics to dictionary for export.
        
        Returns:
            Dictionary representation.
        """
        return {
            "timestamp": self.timestamp.isoformat(),
            "kelly_fraction": self.kelly_fraction,
            "kelly_fraction_used": self.kelly_fraction_used,
            "position_size": str(self.position_size),
            "edge_before_fees": self.edge_before_fees,
            "edge_after_fees": self.edge_after_fees,
            "calibrated_probability": self.calibrated_probability,
            "probability_uncertainty": self.probability_uncertainty,
            "calibration_accuracy": self.calibration_accuracy,
            "slippage": str(self.slippage),
            "market_impact": str(self.market_impact),
            "effective_price": str(self.effective_price),
            "var_95": self.var_95,
            "cvar_95": self.cvar_95,
            "tail_index": self.tail_index,
            "risk_of_ruin": self.risk_of_ruin,
            "total_kelly_fraction": self.total_kelly_fraction,
            "num_active_bets": self.num_active_bets,
            "expected_return": self.expected_return,
            "sharpe_estimate": self.sharpe_estimate,
            "bet_id": self.bet_id,
            "strategy_name": self.strategy_name,
            "market_id": self.market_id,
            "warnings": self.warnings,
        }
    
    def to_prometheus_format(self) -> list[str]:
        """Convert to Prometheus metrics format.
        
        Returns:
            List of Prometheus metric lines.
        """
        labels = []
        if self.bet_id:
            labels.append(f'bet_id="{self.bet_id}"')
        if self.strategy_name:
            labels.append(f'strategy="{self.strategy_name}"')
        if self.market_id:
            labels.append(f'market_id="{self.market_id}"')
        
        label_str = "{" + ",".join(labels) + "}" if labels else ""
        
        metrics = [
            f'kelly_fraction{label_str} {self.kelly_fraction}',
            f'kelly_fraction_used{label_str} {self.kelly_fraction_used}',
            f'edge_before_fees{label_str} {self.edge_before_fees}',
            f'edge_after_fees{label_str} {self.edge_after_fees}',
            f'calibrated_probability{label_str} {self.calibrated_probability}',
            f'probability_uncertainty{label_str} {self.probability_uncertainty}',
            f'total_kelly_fraction{label_str} {self.total_kelly_fraction}',
            f'num_active_bets{label_str} {self.num_active_bets}',
            f'expected_return{label_str} {self.expected_return}',
        ]
        
        if self.var_95 is not None:
            metrics.append(f'var_95{label_str} {self.var_95}')
        if self.cvar_95 is not None:
            metrics.append(f'cvar_95{label_str} {self.cvar_95}')
        if self.tail_index is not None:
            metrics.append(f'tail_index{label_str} {self.tail_index}')
        if self.risk_of_ruin is not None:
            metrics.append(f'risk_of_ruin{label_str} {self.risk_of_ruin}')
        if self.sharpe_estimate is not None:
            metrics.append(f'sharpe_estimate{label_str} {self.sharpe_estimate}')
        
        return metrics


class MetricsCollector:
    """Collect and aggregate Kelly metrics."""
    
    def __init__(self):
        """Initialize metrics collector."""
        self._metrics_history: list[KellyMetrics] = []
        self._max_history = 10000  # Keep last 10k metrics
    
    def record_metrics(self, metrics: KellyMetrics) -> None:
        """Record metrics snapshot.
        
        Args:
            metrics: Metrics to record.
        """
        self._metrics_history.append(metrics)
        
        # Trim history
        if len(self._metrics_history) > self._max_history:
            self._metrics_history = self._metrics_history[-self._max_history:]
        
        logger.debug("metrics_recorded", bet_id=metrics.bet_id, kelly_fraction=metrics.kelly_fraction)
    
    def get_recent_metrics(self, limit: int = 100) -> list[KellyMetrics]:
        """Get recent metrics.
        
        Args:
            limit: Maximum number of metrics to return.
        
        Returns:
            List of recent metrics.
        """
        return self._metrics_history[-limit:]
    
    def calculate_performance_attribution(
        self, strategy_name: Optional[str] = None
    ) -> dict[str, Any]:
        """Calculate performance attribution.
        
        Which bets/strategies contributed most to performance.
        
        Args:
            strategy_name: Optional strategy filter.
        
        Returns:
            Performance attribution metrics.
        """
        metrics = self._metrics_history
        if strategy_name:
            metrics = [m for m in metrics if m.strategy_name == strategy_name]
        
        if not metrics:
            return {
                "total_bets": 0,
                "avg_kelly_fraction": 0.0,
                "avg_edge": 0.0,
                "total_expected_return": 0.0,
            }
        
        return {
            "total_bets": len(metrics),
            "avg_kelly_fraction": float(np.mean([m.kelly_fraction for m in metrics])),
            "avg_edge": float(np.mean([m.edge_after_fees for m in metrics])),
            "total_expected_return": float(sum([m.expected_return for m in metrics])),
            "avg_calibration_accuracy": float(np.mean([
                m.calibration_accuracy for m in metrics if m.calibration_accuracy is not None
            ])) if any(m.calibration_accuracy is not None for m in metrics) else None,
        }
    
    def export_all_metrics(self) -> list[dict[str, Any]]:
        """Export all metrics as dictionaries.
        
        Returns:
            List of metric dictionaries.
        """
        return [m.to_dict() for m in self._metrics_history]
    
    def get_all_metrics(self) -> list[KellyMetrics]:
        """Get all recorded metrics.
        
        Returns:
            List of all metrics.
        """
        return self._metrics_history.copy()
    
    def clear_metrics(self) -> None:
        """Clear all recorded metrics."""
        self._metrics_history.clear()
    
    def export_metrics(self, format: str = "prometheus") -> str:
        """Export metrics in specified format.
        
        Args:
            format: Export format ('prometheus' or 'json').
        
        Returns:
            Exported metrics as string.
        """
        if format == "prometheus":
            lines = []
            for metrics in self._metrics_history:
                lines.extend(metrics.to_prometheus_format())
            return "\n".join(lines)
        elif format == "json":
            import json
            return json.dumps(self.export_all_metrics(), indent=2, default=str)
        else:
            return ""
    
    def get_metrics_summary(self) -> dict[str, Any]:
        """Get summary statistics of all metrics.
        
        Returns:
            Summary dictionary.
        """
        if not self._metrics_history:
            return {
                "total_events": 0,
                "avg_kelly_fraction": 0.0,
            }
        
        return {
            "total_events": len(self._metrics_history),
            "avg_kelly_fraction": float(np.mean([m.kelly_fraction for m in self._metrics_history])),
            "avg_kelly_fraction_used": float(np.mean([m.kelly_fraction_used for m in self._metrics_history])),
            "avg_edge_after_fees": float(np.mean([m.edge_after_fees for m in self._metrics_history])),
        }
