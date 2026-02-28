"""
Kelly Criterion Position Sizing API endpoints.

Provides access to Kelly-based bet sizing calculations and portfolio optimization.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Body
from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal, Position
from polytrader.core.models_polymarket import Market
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.bet_sizing_interface import BetSizingRequest
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
from polytrader.signals.polymarket.strategy_performance import StrategyPerformanceTracker
from polytrader.data.storage import get_database

logger = get_logger(__name__)
router = APIRouter(prefix="/analytics/kelly", tags=["kelly"])

# Pydantic models for API requests/responses
class KellySizingRequest(BaseModel):
    """Request for Kelly position sizing calculation."""
    market_id: str
    entry_price: float
    win_probability: float
    strategy_confidence: float = 0.7
    account_equity: float = 10000.0
    signal_strength: float = 0.5
    signal_direction: str = "BUY"


class KellySizingResponse(BaseModel):
    """Response containing Kelly position sizing recommendation."""
    recommended_size: float
    kelly_fraction: float
    fractional_kelly: float
    full_kelly_size: float
    max_size_allowed: float
    warnings: list[str]
    metadata: dict[str, Any]


class PortfolioOptimizationRequest(BaseModel):
    """Request for portfolio-wide Kelly optimization."""
    positions: list[dict[str, Any]]
    account_equity: float
    new_signal: Optional[dict[str, Any]] = None


class PortfolioOptimizationResponse(BaseModel):
    """Response containing optimized portfolio allocations."""
    allocations: dict[str, float]
    total_exposure: float
    portfolio_variance: float
    portfolio_correlation: float
    rebalance_recommendations: list[dict[str, Any]]
    risk_metrics: dict[str, Any]


@router.post("/calculate-position", response_model=KellySizingResponse)
async def calculate_kelly_position(request: KellySizingRequest):
    """
    Calculate optimal position size using Kelly criterion.
    
    Returns recommended position size considering:
    - Win probability and expected payoff
    - Portfolio constraints
    - Correlation with existing positions
    - Risk limits
    """
    try:
        database = get_database()
        
        # Initialize Kelly engine
        config = KellyConfig()
        risk_manager = PolymarketRiskManager(database=database)
        performance_tracker = StrategyPerformanceTracker()
        kelly_engine = KellyBetSizingEngine(
            config=config,
            risk_manager=risk_manager,
            performance_tracker=performance_tracker,
            database=database,
        )
        
        # Create mock signal and market for calculation
        from polytrader.core.types import OrderSide
        signal = Signal(
            id=f"kelly_calc_{datetime.now(timezone.utc).isoformat()}",
            market_id=request.market_id,
            outcome_id="",
            direction=OrderSide.BUY if request.signal_direction.upper() == "BUY" else OrderSide.SELL,
            strength=request.signal_strength,
            source="api_request",
            timestamp=datetime.now(timezone.utc),
        )
        
        # Create mock market (minimal required fields)
        market = Market(
            id=request.market_id,
            question="API Market",
            description="",
            outcomes=[],
            market_slug="api-market",
            end_date_iso=None,
            game_start_time=None,
            question_id="",
            market_type="binary",
            active=True,
            closed=False,
            archived=False,
            category="Unknown",
            liquidity=Decimal("1000"),
            volume=Decimal("1000"),
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )
        
        # Build bet sizing request
        bet_request = BetSizingRequest(
            signal=signal,
            strategy_confidence=request.strategy_confidence,
            account_equity=Decimal(str(request.account_equity)),
            market=market,
            current_positions={},
            entry_price=Decimal(str(request.entry_price)),
            win_probability=request.win_probability,
        )
        
        # Calculate position size
        result = kelly_engine.calculate_position_size(bet_request)
        
        # Extract key metrics
        metadata = result.metadata or {}
        
        return KellySizingResponse(
            recommended_size=float(result.recommended_size),
            kelly_fraction=metadata.get("fractional_kelly_multiplier", 0.25),
            fractional_kelly=metadata.get("fractional_kelly_multiplier", 0.25),
            full_kelly_size=float(result.recommended_size) / max(metadata.get("fractional_kelly_multiplier", 0.25), 0.01),
            max_size_allowed=float(result.max_size_allowed),
            warnings=result.warnings or [],
            metadata={
                "edge": metadata.get("edge", 0.0),
                "calibrated_probability": metadata.get("calibrated_probability", request.win_probability),
                "regime": metadata.get("regime", "unknown"),
                "portfolio_correlation": metadata.get("portfolio_correlation", 0.0),
            }
        )
        
    except Exception as e:
        logger.error("kelly_position_calculation_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to calculate Kelly position: {str(e)}"
        )


@router.post("/optimize-portfolio", response_model=PortfolioOptimizationResponse)
async def optimize_portfolio(request: PortfolioOptimizationRequest):
    """
    Optimize portfolio allocations using Kelly criterion.
    
    Considers correlations between positions and rebalances for optimal risk-adjusted returns.
    """
    try:
        database = get_database()
        
        # Initialize Kelly engine
        config = KellyConfig()
        risk_manager = PolymarketRiskManager(database=database)
        kelly_engine = KellyBetSizingEngine(
            config=config,
            risk_manager=risk_manager,
            database=database,
        )
        
        # Convert positions to ActiveBet objects
        from polytrader.risk.polymarket.kelly.models import ActiveBet
        active_bets = []
        for pos in request.positions:
            bet = ActiveBet(
                bet_id=pos.get("id", ""),
                market_id=pos.get("market_id", ""),
                outcome_id=pos.get("outcome_id", ""),
                entry_price=Decimal(str(pos.get("entry_price", 0.5))),
                current_price=Decimal(str(pos.get("current_price", 0.5))),
                size=Decimal(str(pos.get("size", 100))),
                win_probability=pos.get("win_probability", 0.5),
                strategy_name=pos.get("strategy", "unknown"),
                timestamp=datetime.now(timezone.utc),
            )
            active_bets.append(bet)
        
        # Get correlation matrix
        correlation_matrix = kelly_engine.correlation_estimator.estimate_correlation_matrix(
            active_bets, kelly_engine._markets
        )
        
        # Calculate portfolio variance
        portfolio_variance = kelly_engine.portfolio_variance_calculator.calculate_portfolio_variance(
            active_bets, correlation_matrix
        )
        
        # Get rebalance recommendations
        rebalance_recs = kelly_engine.rebalancer.recommend_rebalancing(
            active_bets,
            correlation_matrix,
            Decimal(str(request.account_equity)),
        )
        
        # Build response
        allocations = {bet.market_id: float(bet.size) for bet in active_bets}
        total_exposure = sum(float(bet.size) for bet in active_bets)
        
        # Calculate average correlation
        import numpy as np
        if correlation_matrix and correlation_matrix.matrix_data:
            corr_values = []
            n = len(correlation_matrix.bet_ids)
            for i in range(n):
                for j in range(i+1, n):
                    corr_values.append(correlation_matrix.matrix_data[i][j])
            avg_correlation = float(np.mean(corr_values)) if corr_values else 0.0
        else:
            avg_correlation = 0.0
        
        return PortfolioOptimizationResponse(
            allocations=allocations,
            total_exposure=total_exposure,
            portfolio_variance=float(portfolio_variance),
            portfolio_correlation=avg_correlation,
            rebalance_recommendations=[
                {
                    "action": rec.action,
                    "bet_id": rec.bet_id,
                    "current_size": float(rec.current_size),
                    "recommended_size": float(rec.recommended_size),
                    "reason": rec.reason,
                }
                for rec in (rebalance_recs.recommendations if rebalance_recs else [])
            ],
            risk_metrics={
                "portfolio_variance": float(portfolio_variance),
                "average_correlation": avg_correlation,
                "position_count": len(active_bets),
            }
        )
        
    except Exception as e:
        logger.error("portfolio_optimization_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to optimize portfolio: {str(e)}"
        )


@router.get("/config")
async def get_kelly_config():
    """
    Get current Kelly criterion configuration.
    
    Returns the active Kelly config parameters.
    """
    try:
        config = KellyConfig()
        return {
            "fractional_kelly": config.fractional_kelly,
            "max_bet_fraction": config.max_bet_fraction,
            "min_edge": config.min_edge,
            "min_probability": config.min_probability,
            "max_probability": config.max_probability,
            "correlation_decay_rate": config.correlation_decay_rate,
            "calibration": {
                "method": config.calibration_method,
                "min_samples": config.min_calibration_samples,
                "lookback_days": config.calibration_lookback_days,
            },
        }
    except Exception as e:
        logger.error("kelly_config_retrieval_failed", error=str(e), exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to get Kelly config: {str(e)}"
        )
