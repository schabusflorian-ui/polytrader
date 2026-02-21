"""
Testing API endpoints for strategy and signal testing.
"""

import asyncio
import time
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, HTTPException

from polytrader.core.logging import get_logger
from polytrader.api.models import (
    OrderResponse,
    SignalResponse,
    StrategyResultResponse,
    TestSignalGenerationRequest,
    TestSignalGenerationResponse,
    TestStrategyRequest,
    TestStrategyResponse,
    TestTradePlanningRequest,
    TestTradePlanningResponse,
)
from polytrader.core.types import SignalDirection
from polytrader.data.storage import MarketRepository, get_database
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits, StrategyContext
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.trade_planner import TradePlanner

logger = get_logger(__name__)
router = APIRouter()


def _get_db():
    """Get database instance (deferred to avoid import-time initialization)."""
    return get_database()

# Create a global registry instance (use default registry so all strategies are available)
_registry: Optional[StrategyRegistry] = None


def get_registry() -> StrategyRegistry:
    """Get strategy registry with all strategies (paper trading set)."""
    global _registry
    if _registry is None:
        from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
        _registry = get_default_registry()
    return _registry


def _test_strategy_sync(request: TestStrategyRequest) -> TestStrategyResponse:
    """Synchronous helper for testing strategy (runs in thread pool)."""
    start_time = time.time()

    registry = get_registry()
    metadata = registry.get_metadata(request.strategy_name)

    if not metadata:
        raise HTTPException(
            status_code=404, detail=f"Strategy '{request.strategy_name}' not found"
        )

    database = _get_db()
    # Get market
    with database.session() as session:
        market_repo = MarketRepository(session)
        market = market_repo.get(request.market_id)

        if not market:
            raise HTTPException(
                status_code=404, detail=f"Market '{request.market_id}' not found"
            )

        # Convert to Market model
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        market_model = Market(
            id=market.id,
            slug=market.slug,
            question=market.question,
            description=market.description,
            category=market.category,
            status=MarketStatus(market.status),
            market_type=MarketType(market.market_type) if market.market_type else None,
            start_date=market.start_date,
            end_date=market.end_date,
            resolution_date=market.resolution_date,
            resolved_outcome_id=market.resolved_outcome_id,
            volume_total=market.volume_total,
            volume_24h=market.volume_24h,
            liquidity=market.liquidity,
        )

    # Create strategy instance
    try:
        strategy = registry.create_instance(
            request.strategy_name, config=request.config
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Cannot create strategy instance: {str(e)}"
        )

    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_exposure=Decimal("5000"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )

    # Generate signals
    engine = SignalEngine(database=database, enable_caching=False)
    try:
        results = engine.generate_signals_sync(
            markets=[market_model], strategies=[strategy], context=context
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Signal generation failed: {str(e)}"
        )

    execution_time_ms = (time.time() - start_time) * 1000

    # Convert results
    signals = []
    result_data = {}
    if results:
        result = results[0]
        result_data = {
            "strategy_name": result.strategy_name,
            "confidence": result.confidence,
            "signals_count": len(result.signals),
            "market_conditions": result.market_conditions,
            "metadata": result.metadata,
        }

        for signal in result.signals:
            signals.append(
                SignalResponse(
                    id=None,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    direction=signal.direction.value,
                    strength=signal.strength,
                    source=signal.source,
                    timestamp=signal.timestamp,
                    metadata=signal.metadata,
                )
            )

    return TestStrategyResponse(
        strategy_name=request.strategy_name,
        market_id=request.market_id,
        result=result_data,
        signals=signals,
        execution_time_ms=execution_time_ms,
    )


@router.post("/strategy", response_model=TestStrategyResponse)
async def test_strategy(request: TestStrategyRequest):
    """Test a strategy on a specific market."""
    return await asyncio.to_thread(_test_strategy_sync, request)


def _test_signal_generation_sync(request: TestSignalGenerationRequest) -> TestSignalGenerationResponse:
    """Synchronous helper for testing signal generation (runs in thread pool)."""
    start_time = time.time()

    registry = get_registry()
    database = _get_db()

    # Get markets
    markets = []
    with database.session() as session:
        market_repo = MarketRepository(session)
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType

        for market_id in request.market_ids:
            market = market_repo.get(market_id)
            if market:
                markets.append(
                    Market(
                        id=market.id,
                        slug=market.slug,
                        question=market.question,
                        description=market.description,
                        category=market.category,
                        status=MarketStatus(market.status),
                        market_type=MarketType(market.market_type)
                        if market.market_type
                        else None,
                        start_date=market.start_date,
                        end_date=market.end_date,
                        resolution_date=market.resolution_date,
                        resolved_outcome_id=market.resolved_outcome_id,
                        volume_total=market.volume_total,
                        volume_24h=market.volume_24h,
                        liquidity=market.liquidity,
                    )
                )

    if not markets:
        raise HTTPException(status_code=404, detail="No markets found")

    # Create strategies
    strategies = []
    for strategy_name in request.strategy_names:
        metadata = registry.get_metadata(strategy_name)
        if not metadata:
            continue
        try:
            strategy = registry.create_instance(
                strategy_name, config=request.config
            )
            strategies.append(strategy)
        except (ValueError, TypeError, KeyError) as e:
            logger.debug("strategy_instance_creation_failed", strategy_name=strategy_name, error=str(e))
            continue

    if not strategies:
        raise HTTPException(status_code=404, detail="No valid strategies found")

    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_exposure=Decimal("5000"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )

    # Generate signals
    engine = SignalEngine(database=database, enable_caching=False)
    try:
        results = engine.generate_signals_sync(
            markets=markets, strategies=strategies, context=context
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Signal generation failed: {str(e)}"
        )

    execution_time_ms = (time.time() - start_time) * 1000

    # Convert results
    response_results = []
    for result in results:
        response_results.append(
            StrategyResultResponse(
                id=0,  # Not persisted in test
                strategy_name=result.strategy_name,
                market_id=result.signals[0].market_id if result.signals else None,
                outcome_id=result.signals[0].outcome_id if result.signals else None,
                signals_generated=len(result.signals),
                confidence=result.confidence,
                market_conditions=result.market_conditions,
                metadata=result.metadata,
                execution_latency_ms=result.execution_latency_ms,
                timestamp=result.timestamp,
            )
        )

    return TestSignalGenerationResponse(
        results=response_results, execution_time_ms=execution_time_ms
    )


@router.post("/signal-generation", response_model=TestSignalGenerationResponse)
async def test_signal_generation(request: TestSignalGenerationRequest):
    """Test signal generation for multiple markets and strategies."""
    return await asyncio.to_thread(_test_signal_generation_sync, request)


@router.post("/trade-planning", response_model=TestTradePlanningResponse)
async def test_trade_planning(request: TestTradePlanningRequest):
    """Test trade planning workflow."""
    start_time = time.time()

    database = await asyncio.to_thread(_get_db)
    planner = TradePlanner(database=database, use_new_framework=True)

    # Plan trades
    try:
        orders = await planner.plan_trades(
            account_equity=request.account_equity,
            max_trades=request.max_trades,
            min_signal_strength=request.min_signal_strength,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Trade planning failed: {str(e)}"
        )

    execution_time_ms = (time.time() - start_time) * 1000

    # Convert orders
    order_responses = []
    for order in orders:
        order_responses.append(
            OrderResponse(
                id=order.id,
                market_id=order.market_id,
                outcome_id=order.outcome_id,
                side=order.side.name,
                order_type=order.order_type.value,
                quantity=order.quantity,
                price=order.price,
                status=order.status.value,
                filled_quantity=order.filled_quantity or Decimal("0"),
                timestamp=order.created_at,
                filled_at=None,
            )
        )

    return TestTradePlanningResponse(
        orders=order_responses, execution_time_ms=execution_time_ms
    )
