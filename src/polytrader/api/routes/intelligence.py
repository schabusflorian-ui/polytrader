"""
Market Intelligence API endpoints for Data Exploration Agent and Intelligence Service.

Provides real-time market intelligence, structural analysis, and strategic insights.
"""

import asyncio
from typing import Optional, TYPE_CHECKING

from fastapi import APIRouter, HTTPException, Query, Depends

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe

# Lazy imports for heavy ML libraries (numpy, pandas, scipy)
# DataExplorationAgent -> numpy, pandas, scipy
# Deferred to reduce API startup memory

if TYPE_CHECKING:
    from polytrader.data.exploration import DataExplorationAgent
    from polytrader.data.intelligence import IntelligenceAPI

logger = get_logger(__name__)
router = APIRouter()

# Global exploration agent instance (legacy)
_exploration_agent: Optional["DataExplorationAgent"] = None

# Global intelligence API instance (new continuous service)
_intelligence_api: Optional["IntelligenceAPI"] = None


def get_exploration_agent() -> "DataExplorationAgent":
    """Get or create exploration agent instance."""
    global _exploration_agent
    if _exploration_agent is None:
        # Lazy import to reduce startup memory
        from polytrader.data.exploration import DataExplorationAgent

        _exploration_agent = DataExplorationAgent()
    return _exploration_agent


def get_intelligence_api() -> "IntelligenceAPI":
    """Get or create intelligence API instance."""
    global _intelligence_api
    if _intelligence_api is None:
        from polytrader.data.intelligence.api import IntelligenceAPI
        from polytrader.data.storage import get_database
        
        database = get_database()
        _intelligence_api = IntelligenceAPI(database=database)
    return _intelligence_api


@router.get("/intelligence/structure")
async def get_market_structure():
    """Get market structure analysis.
    
    Returns:
        Market structure analysis including liquidity distribution,
        market type breakdown, volume analysis, etc.
    """
    try:
        agent = get_exploration_agent()
        structure = agent.analyze_market_structure()
        return structure
    except Exception as e:
        logger.error("market_structure_analysis_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to analyze market structure: {str(e)}"
        )


@router.get("/intelligence/statistics")
async def get_market_statistics(
    correlation: bool = Query(True, description="Include correlation analysis"),
    covariance: bool = Query(False, description="Include covariance analysis"),
    distributions: bool = Query(False, description="Include distribution analysis"),
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=1, le=365, description="Days to look back"),
):
    """Get statistical analysis of markets.
    
    Args:
        correlation: Include correlation analysis
        covariance: Include covariance analysis
        distributions: Include distribution analysis
        timeframe: Timeframe for analysis
        days_back: Number of days to look back
        
    Returns:
        Statistical analysis results
    """
    try:
        # Parse timeframe
        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)
        
        agent = get_exploration_agent()
        statistics = agent.analyze_statistics(
            correlation=correlation,
            covariance=covariance,
            distributions=distributions,
            timeframe=tf,
            days_back=days_back,
        )
        return statistics
    except Exception as e:
        logger.error("statistical_analysis_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to analyze statistics: {str(e)}"
        )


@router.get("/intelligence/patterns")
async def get_market_patterns(
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=1, le=365, description="Days to look back"),
):
    """Detect patterns in market data.
    
    Args:
        timeframe: Timeframe for analysis
        days_back: Number of days to look back
        
    Returns:
        Pattern detection results
    """
    try:
        # Parse timeframe
        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)
        
        agent = get_exploration_agent()
        patterns = agent.detect_patterns(timeframe=tf, days_back=days_back)
        return patterns
    except Exception as e:
        logger.error("pattern_detection_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to detect patterns: {str(e)}"
        )


@router.get("/intelligence/insights")
async def get_strategy_insights():
    """Generate strategic insights from market data.
    
    Returns:
        Strategic insights and recommendations
    """
    try:
        agent = get_exploration_agent()
        insights = agent.generate_insights()
        return insights
    except Exception as e:
        logger.error("insight_generation_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to generate insights: {str(e)}"
        )


@router.get("/intelligence/report")
async def get_full_report(
    correlation: bool = Query(True, description="Include correlation analysis"),
    covariance: bool = Query(False, description="Include covariance analysis"),
    distributions: bool = Query(False, description="Include distribution analysis"),
    timeframe: str = Query("1h", description="Timeframe (1h, 4h, 1d)"),
    days_back: int = Query(30, ge=1, le=365, description="Days to look back"),
):
    """Generate full market intelligence report.
    
    Args:
        correlation: Include correlation analysis
        covariance: Include covariance analysis
        distributions: Include distribution analysis
        timeframe: Timeframe for analysis
        days_back: Number of days to look back
        
    Returns:
        Comprehensive market intelligence report
    """
    try:
        # Parse timeframe
        tf_map = {
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf = tf_map.get(timeframe, Timeframe.HOUR_1)
        
        agent = get_exploration_agent()
        report = agent.generate_full_report(
            include_correlation=correlation,
            include_covariance=covariance,
            include_distributions=distributions,
            timeframe=tf,
            days_back=days_back,
        )
        return report
    except Exception as e:
        logger.error("report_generation_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to generate report: {str(e)}"
        )


# ============================================================================
# NEW: Continuous Intelligence Service Endpoints
# ============================================================================

@router.get("/intelligence/continuous/markets")
async def get_tracked_markets(
    min_quality: Optional[float] = Query(None, description="Minimum quality score"),
    limit: int = Query(100, ge=1, le=1000, description="Max markets to return"),
):
    """Get all tracked markets with their intelligence.
    
    Args:
        min_quality: Filter by minimum quality score
        limit: Maximum number of markets to return
        
    Returns:
        List of markets with intelligence data
    """
    try:
        intel_api = get_intelligence_api()
        markets = await intel_api.get_tracked_markets(
            min_quality_score=min_quality,
            limit=limit
        )
        return {"markets": markets, "count": len(markets)}
    except Exception as e:
        logger.error("get_tracked_markets_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get tracked markets: {str(e)}"
        )


@router.get("/intelligence/continuous/market/{market_id}")
async def get_market_intelligence(market_id: str):
    """Get comprehensive intelligence for a specific market.
    
    Args:
        market_id: Market ID
        
    Returns:
        Market intelligence including quality, opportunities, and insights
    """
    try:
        intel_api = get_intelligence_api()
        intelligence = await asyncio.to_thread(
            intel_api.get_market_intelligence, market_id
        )

        if intelligence is None:
            raise HTTPException(
                status_code=404, 
                detail=f"No intelligence found for market {market_id}"
            )
        
        return intelligence
    except HTTPException:
        raise
    except Exception as e:
        logger.error("get_market_intelligence_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get market intelligence: {str(e)}"
        )


@router.get("/intelligence/continuous/opportunities")
async def get_opportunities(
    min_confidence: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum confidence"),
    opportunity_type: Optional[str] = Query(None, description="Filter by type"),
    limit: int = Query(50, ge=1, le=500, description="Max opportunities to return"),
):
    """Get current trading opportunities across all markets.
    
    Args:
        min_confidence: Minimum confidence score
        opportunity_type: Filter by opportunity type
        limit: Maximum number of opportunities to return
        
    Returns:
        List of trading opportunities
    """
    try:
        intel_api = get_intelligence_api()
        opportunities = await intel_api.get_opportunities(
            min_confidence=min_confidence,
            opportunity_type=opportunity_type,
            limit=limit
        )
        return {"opportunities": opportunities, "count": len(opportunities)}
    except Exception as e:
        logger.error("get_opportunities_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get opportunities: {str(e)}"
        )


@router.get("/intelligence/continuous/quality/top")
async def get_top_quality_markets(
    limit: int = Query(20, ge=1, le=100, description="Number of markets to return"),
):
    """Get top quality markets by score.
    
    Args:
        limit: Number of markets to return
        
    Returns:
        List of top quality markets with scores
    """
    try:
        intel_api = get_intelligence_api()
        markets = await intel_api.get_top_quality_markets(limit=limit)
        return {"markets": markets, "count": len(markets)}
    except Exception as e:
        logger.error("get_top_quality_markets_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get top quality markets: {str(e)}"
        )


@router.get("/intelligence/continuous/anomalies")
async def get_recent_anomalies(
    limit: int = Query(50, ge=1, le=200, description="Max anomalies to return"),
):
    """Get recently detected anomalies.
    
    Args:
        limit: Maximum number of anomalies to return
        
    Returns:
        List of recent anomalies
    """
    try:
        intel_api = get_intelligence_api()
        anomalies = await intel_api.get_recent_anomalies(limit=limit)
        return {"anomalies": anomalies, "count": len(anomalies)}
    except Exception as e:
        logger.error("get_recent_anomalies_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get anomalies: {str(e)}"
        )


@router.get("/intelligence/continuous/stats")
async def get_intelligence_stats():
    """Get overall intelligence service statistics.
    
    Returns:
        Service statistics including coverage, quality distribution, etc.
    """
    try:
        intel_api = get_intelligence_api()
        stats = await intel_api.get_service_stats()
        return stats
    except Exception as e:
        logger.error("get_intelligence_stats_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get intelligence stats: {str(e)}"
        )


# ============================================================================
# Whale Activity & Insider Risk Endpoints
# ============================================================================

@router.get("/intelligence/markets/{market_id}/whale-activity")
async def get_market_whale_activity(market_id: str):
    """Get whale activity for a specific market.
    
    Args:
        market_id: Market ID
        
    Returns:
        Whale activity data including whale count, volume, and direction
    """
    try:
        intel_api = get_intelligence_api()
        intelligence = await asyncio.to_thread(
            intel_api.get_market_intelligence, market_id
        )

        if not intelligence or not intelligence.whale_activity:
            return {"whale_activity": None, "message": "No whale activity data available"}
        
        return {
            "whale_activity": {
                "active_whale_count": intelligence.whale_activity.active_whale_count,
                "total_whale_volume": str(intelligence.whale_activity.total_whale_volume),
                "net_whale_flow_24h": str(intelligence.whale_activity.net_whale_flow_24h),
                "whale_direction": intelligence.whale_activity.whale_direction,
                "top_whale_conviction": intelligence.whale_activity.top_whale_conviction,
                "timestamp": intelligence.whale_activity.timestamp.isoformat(),
            }
        }
    except Exception as e:
        logger.error("get_whale_activity_failed", market_id=market_id, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get whale activity: {str(e)}"
        )


@router.get("/intelligence/markets/{market_id}/insider-risk")
async def get_market_insider_risk(market_id: str):
    """Get insider trading risk assessment for a market.
    
    Args:
        market_id: Market ID
        
    Returns:
        Insider risk assessment with risk level and confidence
    """
    try:
        intel_api = get_intelligence_api()
        intelligence = await asyncio.to_thread(
            intel_api.get_market_intelligence, market_id
        )

        if not intelligence or not intelligence.insider_risk:
            return {"insider_risk": None, "message": "No insider risk data available"}
        
        return {
            "insider_risk": {
                "risk_level": intelligence.insider_risk.risk_level,
                "suspicious_trader_count": intelligence.insider_risk.suspicious_trader_count,
                "recent_prenews_positioning": intelligence.insider_risk.recent_prenews_positioning,
                "confidence": intelligence.insider_risk.confidence,
                "details": intelligence.insider_risk.details,
                "timestamp": intelligence.insider_risk.timestamp.isoformat(),
            }
        }
    except Exception as e:
        logger.error("get_insider_risk_failed", market_id=market_id, error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get insider risk: {str(e)}"
        )


@router.get("/intelligence/insider-alerts")
async def get_insider_alerts(limit: int = Query(20, ge=1, le=100, description="Max alerts to return")):
    """Get recent insider trading alerts.
    
    Args:
        limit: Maximum number of alerts to return
        
    Returns:
        List of insider trading alerts
    """
    try:
        from sqlalchemy import text
        from polytrader.data.storage import get_database
        
        database = get_database()
        
        query = text("""
            SELECT 
                ia.trader_id,
                ia.alert_type,
                ia.market_id,
                ia.market_title,
                ia.description,
                ia.score,
                ia.evidence,
                ia.created_at,
                tp.trader_tier,
                tp.win_rate
            FROM insider_alerts ia
            LEFT JOIN trader_profiles tp ON ia.trader_id = tp.trader_id
            ORDER BY ia.created_at DESC
            LIMIT :limit
        """)
        
        async with database.async_session() as session:
            result = await session.execute(query, {"limit": limit})
            rows = result.fetchall()
            
            alerts = []
            for row in rows:
                alerts.append({
                    "trader_id": row.trader_id[:10] if row.trader_id else None,  # Truncate for privacy
                    "alert_type": row.alert_type,
                    "market_id": row.market_id,
                    "market_title": row.market_title,
                    "description": row.description,
                    "score": float(row.score) if row.score else None,
                    "trader_tier": row.trader_tier,
                    "win_rate": float(row.win_rate) if row.win_rate else None,
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                })
            
            return {"alerts": alerts, "count": len(alerts)}
            
    except Exception as e:
        logger.error("get_insider_alerts_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get insider alerts: {str(e)}"
        )


@router.get("/intelligence/whales/top")
async def get_top_whales(limit: int = Query(50, ge=1, le=100, description="Number of whales to return")):
    """Get top whale traders by performance.
    
    Args:
        limit: Number of whales to return
        
    Returns:
        List of top-performing whale traders
    """
    try:
        from sqlalchemy import text
        from polytrader.data.storage import get_database
        
        database = get_database()
        
        query = text("""
            SELECT 
                tp.trader_id,
                tp.total_pnl,
                tp.win_rate,
                tp.total_trades,
                tp.total_volume_traded,
                tp.trader_tier,
                tp.avg_position_size,
                tcs.composite_score
            FROM trader_profiles tp
            LEFT JOIN trader_composite_scores tcs ON tp.trader_id = tcs.trader_id
            WHERE tp.trader_tier IN ('whale', 'profitable')
              AND tp.total_trades >= 10
            ORDER BY tcs.composite_score DESC NULLS LAST, tp.total_pnl DESC
            LIMIT :limit
        """)
        
        async with database.async_session() as session:
            result = await session.execute(query, {"limit": limit})
            rows = result.fetchall()
            
            whales = []
            for row in rows:
                whales.append({
                    "trader_id": row.trader_id[:10] if row.trader_id else None,  # Truncate for privacy
                    "total_pnl": float(row.total_pnl) if row.total_pnl else 0.0,
                    "win_rate": float(row.win_rate) if row.win_rate else 0.0,
                    "total_trades": row.total_trades,
                    "total_volume": float(row.total_volume_traded) if row.total_volume_traded else 0.0,
                    "tier": row.trader_tier,
                    "avg_position_size": float(row.avg_position_size) if row.avg_position_size else 0.0,
                    "composite_score": float(row.composite_score) if row.composite_score else None,
                })
            
            return {"whales": whales, "count": len(whales)}
            
    except Exception as e:
        logger.error("get_top_whales_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to get top whales: {str(e)}"
        )

