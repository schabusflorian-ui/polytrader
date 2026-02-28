"""
Market Regime Detection API endpoints.

Provides real-time and historical market regime classification for adaptive strategy selection.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional, Any

from fastapi import APIRouter, HTTPException, Query

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database

# Lazy imports for heavy ML libraries (numpy, pandas, scipy)
# These are deferred to reduce API startup memory:
# StatisticalAnalyzer -> numpy, pandas, scipy
# RegimeDetector -> numpy

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/regime", tags=["regime"])


@router.get("/current")
async def get_current_regime():
    """
    Get current market regime classification.
    
    Analyzes recent volatility and market conditions to classify the regime as:
    - normal: Standard market conditions
    - volatile: Elevated volatility
    - stress: High volatility with correlation spikes
    - crisis: Extreme conditions
    """
    try:
        # Lazy imports to reduce startup memory
        from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer
        from polytrader.risk.polymarket.dynamic_limits import RegimeDetector

        database = get_database()
        analyzer = StatisticalAnalyzer(database=database)

        # Get recent volatility data
        volatility_data = analyzer.analyze_distributions(
            timeframe=Timeframe.HOUR_1,
            days_back=7,
            min_bars=20,
        )

        current_vol = volatility_data.get("volatility_stats", {}).get("mean", 0.2)
        historical_vol = volatility_data.get("volatility_stats", {}).get("history", [])

        # Detect regime (using risk regime method for volatility-based detection)
        detector = RegimeDetector()
        regime_metrics = detector.get_risk_regime(
            current_volatility=current_vol,
            historical_volatility=historical_vol if historical_vol else None,
        )
        
        # Get correlation data for additional context
        correlation_data = analyzer.analyze_correlation(
            timeframe=Timeframe.HOUR_1,
            days_back=7,
            min_bars=20,
        )
        
        return {
            "regime": regime_metrics.regime.value,
            "volatility": round(regime_metrics.volatility, 4),
            "stress_score": round(regime_metrics.stress_score, 4),
            "confidence": round(regime_metrics.confidence, 4),
            "average_correlation": correlation_data.get("average_correlation", 0.0),
            "description": _get_regime_description(regime_metrics.regime),
            "recommendations": _get_regime_recommendations(regime_metrics.regime),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        
    except Exception as e:
        logger.error("get_current_regime_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get current regime: {str(e)}"
        )


@router.get("/historical")
async def get_regime_history(
    days_back: int = Query(30, ge=1, le=90, description="Days to look back"),
    window_size: int = Query(24, ge=1, le=168, description="Window size in hours"),
):
    """
    Get historical regime classifications over time.
    
    Returns a time series of regime changes for understanding market dynamics.
    """
    try:
        # Lazy imports to reduce startup memory
        from polytrader.data.exploration.statistical_analyzer import StatisticalAnalyzer
        from polytrader.risk.polymarket.dynamic_limits import RegimeDetector

        database = get_database()
        analyzer = StatisticalAnalyzer(database=database)

        # Calculate regime for rolling windows
        regime_history = []
        detector = RegimeDetector()
        
        # Sample at daily intervals
        for day_offset in range(days_back):
            analysis_date = datetime.now(timezone.utc) - timedelta(days=day_offset)
            
            # Get volatility for this period
            try:
                vol_data = analyzer.analyze_distributions(
                    timeframe=Timeframe.HOUR_1,
                    days_back=min(7, days_back - day_offset),
                    min_bars=20,
                )
                
                current_vol = vol_data.get("volatility_stats", {}).get("mean", 0.2)
                
                # Detect regime (using risk regime method for volatility-based detection)
                regime_metrics = detector.get_risk_regime(current_volatility=current_vol)
                
                regime_history.append({
                    "date": analysis_date.date().isoformat(),
                    "regime": regime_metrics.regime.value,
                    "volatility": round(regime_metrics.volatility, 4),
                    "stress_score": round(regime_metrics.stress_score, 4),
                })
                
            except Exception as e:
                logger.warning(f"Failed to analyze regime for {analysis_date.date()}: {e}")
                continue
        
        # Reverse to get chronological order
        regime_history.reverse()
        
        # Calculate regime statistics
        regime_counts = {}
        for entry in regime_history:
            regime = entry["regime"]
            regime_counts[regime] = regime_counts.get(regime, 0) + 1
        
        return {
            "history": regime_history,
            "statistics": {
                "total_days": len(regime_history),
                "regime_distribution": regime_counts,
                "dominant_regime": max(regime_counts.items(), key=lambda x: x[1])[0] if regime_counts else "unknown",
            }
        }
        
    except Exception as e:
        logger.error("get_regime_history_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get regime history: {str(e)}"
        )


@router.get("/transitions")
async def get_regime_transitions(
    days_back: int = Query(30, ge=1, le=90, description="Days to look back"),
):
    """
    Analyze regime transitions and their frequency.
    
    Identifies when regimes changed and how long each regime persisted.
    """
    try:
        # Get historical regime data
        history_response = await get_regime_history(days_back=days_back, window_size=24)
        history = history_response["history"]
        
        if not history:
            return {"transitions": [], "transition_count": 0}
        
        # Detect transitions
        transitions = []
        for i in range(1, len(history)):
            prev_regime = history[i-1]["regime"]
            curr_regime = history[i]["regime"]
            
            if prev_regime != curr_regime:
                transitions.append({
                    "date": history[i]["date"],
                    "from_regime": prev_regime,
                    "to_regime": curr_regime,
                    "volatility_change": round(
                        history[i]["volatility"] - history[i-1]["volatility"], 4
                    ),
                })
        
        # Calculate average regime duration
        regime_durations = {}
        current_regime = history[0]["regime"]
        current_duration = 1
        
        for i in range(1, len(history)):
            if history[i]["regime"] == current_regime:
                current_duration += 1
            else:
                if current_regime not in regime_durations:
                    regime_durations[current_regime] = []
                regime_durations[current_regime].append(current_duration)
                current_regime = history[i]["regime"]
                current_duration = 1
        
        # Add last duration
        if current_regime not in regime_durations:
            regime_durations[current_regime] = []
        regime_durations[current_regime].append(current_duration)
        
        # Calculate averages
        avg_durations = {
            regime: round(sum(durations) / len(durations), 1)
            for regime, durations in regime_durations.items()
        }
        
        return {
            "transitions": transitions,
            "transition_count": len(transitions),
            "average_regime_duration_days": avg_durations,
            "analysis_period_days": days_back,
        }
        
    except Exception as e:
        logger.error("get_regime_transitions_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to analyze regime transitions: {str(e)}"
        )


def _get_regime_description(regime) -> str:
    """Get human-readable description for regime."""
    descriptions = {
        "normal": "Normal market conditions with typical volatility patterns",
        "volatile": "Elevated volatility with increased price swings",
        "stress": "High volatility with correlation spikes - exercise caution",
        "crisis": "Extreme market conditions - reduce exposure significantly",
    }
    return descriptions.get(regime.value if hasattr(regime, 'value') else regime, "Unknown regime")


def _get_regime_recommendations(regime) -> list[str]:
    """Get trading recommendations for regime."""
    recommendations = {
        "normal": [
            "Standard position sizing is appropriate",
            "All strategies can operate normally",
            "Monitor for regime changes"
        ],
        "volatile": [
            "Reduce position sizes by 25-50%",
            "Tighten stop losses",
            "Favor lower-risk strategies",
            "Increase monitoring frequency"
        ],
        "stress": [
            "Reduce position sizes by 50-75%",
            "Close speculative positions",
            "Focus on high-conviction trades only",
            "Prepare for potential crisis transition"
        ],
        "crisis": [
            "Reduce exposure to minimum levels",
            "Close all non-essential positions",
            "Preserve capital",
            "Wait for regime stabilization"
        ],
    }
    regime_key = regime.value if hasattr(regime, 'value') else regime
    return recommendations.get(regime_key, ["Monitor market conditions closely"])
