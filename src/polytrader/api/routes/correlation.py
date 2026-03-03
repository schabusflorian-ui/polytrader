"""
Correlation Analysis API endpoints.

Provides market correlation analysis including:
- Correlation matrix (from Kelly engine's monitor cache)
- Highly correlated market pairs
- Correlation clusters (hierarchical clustering via StatisticalAnalyzer)
- Portfolio correlation risk
"""

from datetime import datetime, timezone
from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/correlation", tags=["correlation"])


def _get_monitor():
    """Get the shared correlation monitor singleton.

    Reuses the same instance as /api/risk/correlations endpoints so
    analytics and risk views show identical correlation numbers.
    """
    from polytrader.api.routes.risk import get_correlation_monitor

    return get_correlation_monitor()


def _matrix_summary_from_monitor() -> Optional[dict]:
    """Try to build correlation matrix summary from monitor cache.

    Returns None if monitor cache is empty (e.g., monitor hasn't run yet).
    """
    monitor = _get_monitor()
    corr_matrix = monitor.get_cached_correlations()

    if corr_matrix is None or corr_matrix.matrix.size == 0:
        return None

    matrix = corr_matrix.matrix
    n = len(corr_matrix.bet_ids)

    # Extract upper triangle (off-diagonal correlations)
    corr_values = []
    highly_correlated_pairs = []
    for i in range(n):
        for j in range(i + 1, n):
            corr = float(matrix[i, j])
            corr_values.append(corr)
            if abs(corr) >= 0.7:
                highly_correlated_pairs.append({
                    "market_a": corr_matrix.bet_ids[i],
                    "market_b": corr_matrix.bet_ids[j],
                    "correlation": round(corr, 4),
                })

    avg_corr = float(np.mean(corr_values)) if corr_values else 0.0
    median_corr = float(np.median(corr_values)) if corr_values else 0.0

    return {
        "source": "kelly_monitor",
        "average_correlation": round(avg_corr, 4),
        "median_correlation": round(median_corr, 4),
        "highly_correlated_pairs": highly_correlated_pairs,
        "total_pairs": len(corr_values),
        "matrix_shape": [n, n],
        "market_ids": corr_matrix.bet_ids,
        "last_updated": corr_matrix.last_updated.isoformat() if corr_matrix.last_updated else None,
    }


@router.get("/matrix")
async def get_correlation_matrix(
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=7, le=90, description="Days to look back"),
    min_bars: int = Query(20, ge=10, le=100, description="Minimum bars required"),
    source: str = Query(
        "auto",
        description="Data source: 'monitor' (Kelly engine cache), "
                    "'analyzer' (StatisticalAnalyzer), or 'auto' (monitor with analyzer fallback)",
    ),
):
    """
    Get correlation matrix for all active markets.

    By default ('auto'), returns correlations from the Kelly engine's
    monitor cache — the same values used for position sizing. Falls back
    to StatisticalAnalyzer if monitor cache is empty.
    """
    try:
        # Try monitor cache first (unless explicitly requesting analyzer)
        if source in ("auto", "monitor"):
            monitor_data = _matrix_summary_from_monitor()
            if monitor_data is not None:
                return monitor_data
            if source == "monitor":
                raise HTTPException(
                    status_code=404,
                    detail="Monitor cache is empty. The correlation monitor may not have run yet.",
                )

        # Fallback to StatisticalAnalyzer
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
            min_bars=min_bars,
        )
        correlation_data["source"] = "statistical_analyzer"

        return correlation_data

    except HTTPException:
        raise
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
    source: str = Query(
        "auto",
        description="Data source: 'monitor', 'analyzer', or 'auto'",
    ),
):
    """
    Get pairs of markets that are highly correlated.

    Uses the Kelly engine's monitor cache by default for consistency
    with position sizing decisions.
    """
    try:
        # Try monitor cache first
        if source in ("auto", "monitor"):
            monitor_data = _matrix_summary_from_monitor()
            if monitor_data is not None:
                pairs = [
                    p for p in monitor_data["highly_correlated_pairs"]
                    if abs(p["correlation"]) >= threshold
                ]
                return {
                    "source": "kelly_monitor",
                    "threshold": threshold,
                    "pairs": pairs,
                    "count": len(pairs),
                }
            if source == "monitor":
                raise HTTPException(
                    status_code=404,
                    detail="Monitor cache is empty.",
                )

        # Fallback to StatisticalAnalyzer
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

        highly_correlated = [
            pair for pair in correlation_data.get("highly_correlated_pairs", [])
            if pair.get("correlation", 0) >= threshold
        ]

        return {
            "source": "statistical_analyzer",
            "threshold": threshold,
            "pairs": highly_correlated,
            "count": len(highly_correlated),
        }

    except HTTPException:
        raise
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

    Uses StatisticalAnalyzer's hierarchical clustering. This is an
    analytics-only view not used by the Kelly engine.
    """
    try:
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

    Uses the Kelly engine's monitor cache for correlations to ensure
    consistency with position sizing.
    """
    try:
        market_id_list = [mid.strip() for mid in market_ids.split(',') if mid.strip()]

        if len(market_id_list) < 2:
            raise HTTPException(
                status_code=400,
                detail="At least 2 markets required for portfolio correlation"
            )

        # Try monitor cache first
        monitor = _get_monitor()
        corr_matrix = monitor.get_cached_correlations()

        corr_values = []

        if corr_matrix is not None and corr_matrix.matrix.size > 0:
            # Extract correlations for requested markets from monitor cache
            for i, market_a in enumerate(market_id_list):
                for j, market_b in enumerate(market_id_list):
                    if i < j:
                        corr = corr_matrix.get_correlation(market_a, market_b)
                        if corr is not None:
                            corr_values.append(float(corr))

        if not corr_values:
            # Fallback: compute directly via estimator
            from polytrader.risk.polymarket.kelly.config import KellyConfig
            from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator

            database = get_database()
            config = KellyConfig()
            estimator = CorrelationEstimator(config=config, database=database)

            # Use category defaults as last resort (no active bets available here)
            from polytrader.core.models_polymarket import Market
            from polytrader.data.storage import MarketRepository

            with database.session() as session:
                market_repo = MarketRepository(session)
                markets = {}
                for mid in market_id_list:
                    m = market_repo.get_by_id(mid)
                    if m:
                        markets[mid] = m

            for i, market_a in enumerate(market_id_list):
                for j, market_b in enumerate(market_id_list):
                    if i < j:
                        m_a = markets.get(market_a)
                        m_b = markets.get(market_b)
                        if m_a and m_b:
                            corr = estimator.category_defaults.estimate_correlation(m_a, m_b)
                            corr_values.append(float(corr))

        if not corr_values:
            raise HTTPException(
                status_code=404,
                detail="Could not compute correlations for the given markets"
            )

        avg_correlation = float(np.mean(corr_values))
        max_correlation = float(np.max(corr_values))
        min_correlation = float(np.min(corr_values))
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
