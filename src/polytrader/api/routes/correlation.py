"""
Correlation Analysis API endpoints.

Provides market correlation analysis including:
- Correlation matrix calculation
- Highly correlated market pairs
- Correlation clusters
- Category-based correlation
- Portfolio correlation risk
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database

# Lazy imports for heavy ML libraries (numpy, pandas, scipy)
# These are deferred to reduce API startup memory:
# StatisticalAnalyzer -> numpy, pandas, scipy
# CorrelationEstimator -> numpy, scipy
# KellyConfig -> numpy

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/correlation", tags=["correlation"])


@router.get("/matrix")
async def get_correlation_matrix(
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=7, le=90, description="Days to look back"),
    min_bars: int = Query(20, ge=10, le=100, description="Minimum bars required"),
):
    """
    Get correlation matrix for all active markets.
    
    Returns correlation coefficients between all market pairs based on price movements.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer

        # Parse timeframe
        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)

        database = get_database()
        analyzer = StatisticalAnalyzer(database=database)

        correlation_data = analyzer.analyze_correlation(
            timeframe=tf,
            days_back=days_back,
            min_bars=min_bars,
        )
        
        return correlation_data
        
    except Exception as e:
        logger.error("correlation_matrix_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate correlation matrix: {str(e)}"
        )


@router.get("/pairs/highly-correlated")
async def get_highly_correlated_pairs(
    threshold: float = Query(0.7, ge=0.0, le=1.0, description="Correlation threshold"),
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=7, le=90, description="Days to look back"),
):
    """
    Get pairs of markets that are highly correlated.
    
    Useful for identifying portfolio concentration risk and diversification opportunities.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer

        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)

        database = get_database()
        analyzer = StatisticalAnalyzer(database=database)

        correlation_data = analyzer.analyze_correlation(
            timeframe=tf,
            days_back=days_back,
            min_bars=20,
        )

        # Filter to highly correlated pairs
        highly_correlated = [
            pair for pair in correlation_data.get("highly_correlated_pairs", [])
            if pair.get("correlation", 0) >= threshold
        ]
        
        return {
            "threshold": threshold,
            "pairs": highly_correlated,
            "count": len(highly_correlated),
        }
        
    except Exception as e:
        logger.error("highly_correlated_pairs_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get highly correlated pairs: {str(e)}"
        )


@router.get("/clusters")
async def get_correlation_clusters(
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=7, le=90, description="Days to look back"),
):
    """
    Get correlation clusters (groups of markets that move together).
    
    Uses hierarchical clustering to identify market groups for diversification analysis.
    """
    try:
        # Lazy import to reduce startup memory
        from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer

        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)

        database = get_database()
        analyzer = StatisticalAnalyzer(database=database)

        correlation_data = analyzer.analyze_correlation(
            timeframe=tf,
            days_back=days_back,
            min_bars=20,
        )

        return {
            "clusters": correlation_data.get("correlation_clusters", []),
            "count": len(correlation_data.get("correlation_clusters", [])),
        }
        
    except Exception as e:
        logger.error("correlation_clusters_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get correlation clusters: {str(e)}"
        )


@router.get("/portfolio-risk")
async def get_portfolio_correlation_risk(
    market_ids: str = Query(..., description="Comma-separated market IDs"),
):
    """
    Calculate correlation risk for a portfolio of markets.
    
    Returns aggregate portfolio correlation and risk concentration metrics.
    """
    try:
        # Lazy imports to reduce startup memory
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator

        market_id_list = [mid.strip() for mid in market_ids.split(',') if mid.strip()]

        if len(market_id_list) < 2:
            raise HTTPException(
                status_code=400,
                detail="At least 2 markets required for portfolio correlation"
            )

        database = get_database()
        config = KellyConfig()
        estimator = CorrelationEstimator(config=config, database=database)
        
        # Get correlation matrix for portfolio
        correlation_matrix = estimator.estimate_correlations(market_id_list)
        
        if not correlation_matrix or not correlation_matrix.matrix_data:
            raise HTTPException(
                status_code=404,
                detail="Insufficient data to calculate correlations"
            )
        
        # Calculate aggregate metrics
        import numpy as np
        corr_values = []
        for market_a in market_id_list:
            for market_b in market_id_list:
                if market_a < market_b:  # Avoid duplicates
                    corr = correlation_matrix.get_correlation(market_a, market_b)
                    if corr is not None:
                        corr_values.append(corr)
        
        avg_correlation = float(np.mean(corr_values)) if corr_values else 0.0
        max_correlation = float(np.max(corr_values)) if corr_values else 0.0
        min_correlation = float(np.min(corr_values)) if corr_values else 0.0
        
        # Count highly correlated pairs
        high_corr_count = sum(1 for corr in corr_values if corr > 0.7)
        
        return {
            "market_count": len(market_id_list),
            "correlation_metrics": {
                "average": round(avg_correlation, 4),
                "max": round(max_correlation, 4),
                "min": round(min_correlation, 4),
            },
            "risk_assessment": {
                "highly_correlated_pairs": high_corr_count,
                "concentration_risk": "HIGH" if avg_correlation > 0.5 else "MEDIUM" if avg_correlation > 0.3 else "LOW",
                "diversification_quality": "POOR" if avg_correlation > 0.5 else "MODERATE" if avg_correlation > 0.3 else "GOOD",
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("portfolio_correlation_risk_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate portfolio correlation risk: {str(e)}"
        )
