"""
Sparse Data Adapter for Agent 01.

Handles cases where full data coverage isn't available yet.
Gracefully degrades functionality while still enabling learning.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository

logger = get_logger(__name__)


class SparseDataAdapter:
    """Adapter for handling sparse/limited data scenarios."""

    def __init__(self, database: Optional[Database] = None):
        """Initialize sparse data adapter.
        
        Args:
            database: Database instance. If None, uses get_database().
        """
        self.database = database or get_database()
    
    def check_data_availability(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """Check data availability for a date range.
        
        Args:
            start_date: Start date.
            end_date: End date.
            
        Returns:
            Dictionary with data availability metrics.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            
            # Query markets in date range
            from sqlalchemy import and_
            from polytrader.data.storage.models import MarketModel
            
            # Count total markets in range (created between start and end)
            total_markets_query = session.query(MarketModel).filter(
                and_(
                    MarketModel.created_at >= start_date,
                    MarketModel.created_at <= end_date,
                )
            )
            total_markets = total_markets_query.count()
            
            # Count resolved markets
            resolved_markets_query = total_markets_query.filter(
                MarketModel.status == "resolved"
            )
            resolved_markets = resolved_markets_query.count()
            
            # Count markets with OHLCV data
            # (This would require OHLCV repository - simplified for now)
            markets_with_ohlcv = None  # TODO: Implement if needed
            
            availability_pct = (resolved_markets / total_markets * 100) if total_markets > 0 else 0
            
            return {
                "total_markets": total_markets,
                "resolved_markets": resolved_markets,
                "markets_with_ohlcv": markets_with_ohlcv,
                "availability_pct": availability_pct,
                "data_quality": self._assess_data_quality(resolved_markets, total_markets),
                "warnings": self._generate_warnings(resolved_markets, total_markets),
            }
    
    def _assess_data_quality(
        self,
        resolved_count: int,
        total_count: int,
    ) -> str:
        """Assess overall data quality.
        
        Args:
            resolved_count: Number of resolved markets.
            total_count: Total number of markets.
            
        Returns:
            Quality assessment ("excellent", "good", "fair", "poor", "insufficient").
        """
        if total_count == 0:
            return "insufficient"
        
        resolution_rate = resolved_count / total_count
        
        if resolution_rate >= 0.8 and resolved_count >= 1000:
            return "excellent"
        elif resolution_rate >= 0.6 and resolved_count >= 500:
            return "good"
        elif resolution_rate >= 0.4 and resolved_count >= 200:
            return "fair"
        elif resolution_rate >= 0.2 and resolved_count >= 100:
            return "poor"
        else:
            return "insufficient"
    
    def _generate_warnings(
        self,
        resolved_count: int,
        total_count: int,
    ) -> list[str]:
        """Generate warnings about data limitations.
        
        Args:
            resolved_count: Number of resolved markets.
            total_count: Total number of markets.
            
        Returns:
            List of warning messages.
        """
        warnings = []
        
        if total_count == 0:
            warnings.append("No markets found in date range")
            return warnings
        
        if resolved_count < 50:
            warnings.append(f"Very few resolved markets ({resolved_count}), results may not be statistically significant")
        
        if resolved_count < 200:
            warnings.append(f"Limited resolved markets ({resolved_count}), bootstrap CIs may be wide")
        
        resolution_rate = resolved_count / total_count if total_count > 0 else 0
        if resolution_rate < 0.3:
            warnings.append(f"Low resolution rate ({resolution_rate:.1%}), many markets may still be open")
        
        return warnings
    
    def flag_preliminary_results(
        self,
        results: dict[str, Any],
        min_sample_size: int = 200,
    ) -> dict[str, Any]:
        """Flag results as preliminary if data is limited.
        
        Args:
            results: Results dictionary to flag.
            min_sample_size: Minimum sample size for non-preliminary results.
            
        Returns:
            Results dictionary with preliminary flag and warnings.
        """
        sample_size = results.get("num_trades", 0) or results.get("resolved_markets_count", 0)
        
        is_preliminary = sample_size < min_sample_size
        
        flagged_results = results.copy()
        flagged_results["is_preliminary"] = is_preliminary
        flagged_results["sample_size"] = sample_size
        flagged_results["min_sample_size"] = min_sample_size
        
        if is_preliminary:
            flagged_results["preliminary_warning"] = (
                f"Results based on {sample_size} samples (minimum {min_sample_size} recommended). "
                "These are preliminary findings and should be validated with more data."
            )
            logger.warning(
                "preliminary_results",
                sample_size=sample_size,
                min_sample_size=min_sample_size,
            )
        
        return flagged_results
    
    def adjust_confidence_for_sample_size(
        self,
        confidence: float,
        sample_size: int,
        min_sample_size: int = 200,
    ) -> float:
        """Adjust confidence score based on sample size.
        
        Args:
            confidence: Original confidence score.
            sample_size: Actual sample size.
            min_sample_size: Minimum sample size for full confidence.
            
        Returns:
            Adjusted confidence score.
        """
        if sample_size >= min_sample_size:
            return confidence
        
        # Reduce confidence proportionally
        sample_ratio = sample_size / min_sample_size
        adjusted = confidence * sample_ratio
        
        # Minimum confidence floor
        return max(0.1, adjusted)
    
    def estimate_metrics_with_uncertainty(
        self,
        metrics: dict[str, float],
        sample_size: int,
        min_sample_size: int = 200,
    ) -> dict[str, Any]:
        """Add uncertainty estimates to metrics based on sample size.
        
        Args:
            metrics: Dictionary of metric values.
            sample_size: Actual sample size.
            min_sample_size: Minimum sample size for reliable estimates.
            
        Returns:
            Metrics dictionary with uncertainty flags.
        """
        uncertainty_factor = min_sample_size / max(sample_size, 1)
        
        adjusted_metrics = {}
        for key, value in metrics.items():
            adjusted_metrics[key] = {
                "value": value,
                "uncertainty_factor": uncertainty_factor,
                "is_reliable": sample_size >= min_sample_size,
            }
        
        return adjusted_metrics
