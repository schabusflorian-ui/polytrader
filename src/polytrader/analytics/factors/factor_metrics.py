"""
Factor Analysis Metrics Collection

Provides observability for factor calculations:
- Calculation duration tracking
- Error rate monitoring
- Data freshness metrics
- Factor availability rates

Integrates with existing logging infrastructure for production monitoring.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class FactorMetrics:
    """Tracks metrics for factor calculations."""
    
    def __init__(self):
        """Initialize metrics tracker."""
        self.calculations_total = 0
        self.calculations_success = 0
        self.calculations_failed = 0
        self.total_duration_seconds = 0.0
        self.factor_none_counts = {
            "basic": 0,
            "phase2": 0,
            "phase3": 0,
            "microstructure": 0,
        }
        self.factor_success_counts = {
            "basic": 0,
            "phase2": 0,
            "phase3": 0,
            "microstructure": 0,
        }
    
    def record_calculation(
        self,
        duration_seconds: float,
        success: bool,
        factors_calculated: dict[str, bool]
    ):
        """Record a factor calculation attempt.
        
        Args:
            duration_seconds: How long the calculation took
            success: Whether calculation succeeded
            factors_calculated: Dict of factor_type -> was_calculated
        """
        self.calculations_total += 1
        self.total_duration_seconds += duration_seconds
        
        if success:
            self.calculations_success += 1
        else:
            self.calculations_failed += 1
        
        # Track factor availability
        for factor_type, calculated in factors_calculated.items():
            if calculated:
                self.factor_success_counts[factor_type] += 1
            else:
                self.factor_none_counts[factor_type] += 1
        
        # Log metrics
        logger.info(
            "factor_calculation_metrics",
            duration_seconds=duration_seconds,
            success=success,
            factors_calculated=factors_calculated,
            total_calculations=self.calculations_total,
            success_rate=self.get_success_rate()
        )
    
    def get_success_rate(self) -> float:
        """Get overall success rate."""
        if self.calculations_total == 0:
            return 0.0
        return self.calculations_success / self.calculations_total
    
    def get_avg_duration(self) -> float:
        """Get average calculation duration."""
        if self.calculations_total == 0:
            return 0.0
        return self.total_duration_seconds / self.calculations_total
    
    def get_factor_availability_rate(self, factor_type: str) -> float:
        """Get availability rate for a factor type."""
        total = self.factor_success_counts.get(factor_type, 0) + self.factor_none_counts.get(factor_type, 0)
        if total == 0:
            return 0.0
        return self.factor_success_counts.get(factor_type, 0) / total
    
    def get_summary(self) -> dict:
        """Get metrics summary."""
        return {
            "calculations_total": self.calculations_total,
            "calculations_success": self.calculations_success,
            "calculations_failed": self.calculations_failed,
            "success_rate": self.get_success_rate(),
            "avg_duration_seconds": self.get_avg_duration(),
            "factor_availability": {
                "basic": self.get_factor_availability_rate("basic"),
                "phase2": self.get_factor_availability_rate("phase2"),
                "phase3": self.get_factor_availability_rate("phase3"),
                "microstructure": self.get_factor_availability_rate("microstructure"),
            }
        }
    
    def log_summary(self):
        """Log metrics summary."""
        summary = self.get_summary()
        logger.info("factor_metrics_summary", **summary)
        return summary


# Global metrics instance
_metrics = FactorMetrics()


def get_factor_metrics() -> FactorMetrics:
    """Get the global factor metrics instance."""
    return _metrics


def record_factor_calculation(
    start_time: float,
    success: bool,
    has_basic_factors: bool = True,
    has_phase2_factors: bool = False,
    has_phase3_factors: bool = False,
    has_microstructure: bool = False
):
    """Convenience function to record a calculation.
    
    Args:
        start_time: time.time() when calculation started
        success: Whether calculation succeeded
        has_basic_factors: Whether basic factors were calculated
        has_phase2_factors: Whether Phase 2 factors were calculated
        has_phase3_factors: Whether Phase 3 factors were calculated
        has_microstructure: Whether microstructure factors were calculated
    """
    duration = time.time() - start_time
    
    factors_calculated = {
        "basic": has_basic_factors,
        "phase2": has_phase2_factors,
        "phase3": has_phase3_factors,
        "microstructure": has_microstructure,
    }
    
    _metrics.record_calculation(duration, success, factors_calculated)
