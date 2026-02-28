"""
Analytics API routes for factor analysis.

Provides endpoints for:
- Market factor scores
- Portfolio factor exposures
- Daily factor returns
- Factor regression results
"""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.data.storage import get_database

# Lazy imports for heavy ML libraries (numpy, scipy)
# These are deferred to reduce API startup memory
# FactorCalculator -> numpy, pandas
# FactorRegressionEngine -> numpy, scipy

router = APIRouter(prefix="/analytics", tags=["analytics"])


async def get_session() -> AsyncSession:
    """Get database session for analytics routes."""
    db = get_database()
    async with db.async_session() as session:
        yield session


@router.get("/factors/market/{market_id}")
async def get_market_factors(
    market_id: str,
    date: Optional[str] = Query(None, description="Date in YYYY-MM-DD format"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get factor scores for a specific market.
    
    Returns the most recent factor scores if date is not specified.
    """
    if date:
        try:
            query_date = datetime.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        
        query = text("""
            SELECT *
            FROM market_factor_scores
            WHERE market_id = :market_id AND score_date <= :date
            ORDER BY score_date DESC
            LIMIT 1
        """)
        
        result = await session.execute(query, {"market_id": market_id, "date": query_date})
    else:
        query = text("""
            SELECT *
            FROM market_factor_scores
            WHERE market_id = :market_id
            ORDER BY score_date DESC
            LIMIT 1
        """)
        
        result = await session.execute(query, {"market_id": market_id})
    
    row = result.fetchone()
    
    if row is None:
        raise HTTPException(status_code=404, detail="No factor scores found for this market")
    
    # Convert row to dict
    return {
        "market_id": row.market_id,
        "score_date": row.score_date.isoformat(),
        "factors": {
            "liquidity": row.liquidity_factor,
            "volume": row.volume_factor,
            "time_to_close": row.time_to_close_factor,
            "momentum": row.momentum_factor,
            "volatility": row.volatility_factor,
        },
        "categories": {
            "politics": row.category_politics,
            "crypto": row.category_crypto,
            "sports": row.category_sports,
        },
        "percentiles": {
            "liquidity": row.liquidity_percentile,
            "volume": row.volume_percentile,
            "momentum": row.momentum_percentile,
            "volatility": row.volatility_percentile,
        },
        "composite_score": row.composite_score,
        "universe_size": row.universe_size,
    }


@router.get("/factors/markets/top")
async def get_top_markets_by_factor(
    factor: str = Query(..., description="Factor name (liquidity, volume, momentum, volatility, composite)"),
    limit: int = Query(20, ge=1, le=100),
    date: Optional[str] = Query(None, description="Date in YYYY-MM-DD format"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get top markets ranked by a specific factor.
    """
    valid_factors = ["liquidity", "volume", "momentum", "volatility", "composite"]
    if factor not in valid_factors:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid factor. Must be one of: {', '.join(valid_factors)}"
        )
    
    # Map factor names to column names
    column_map = {
        "liquidity": "liquidity_percentile",
        "volume": "volume_percentile",
        "momentum": "momentum_percentile",
        "volatility": "volatility_percentile",
        "composite": "composite_score",
    }
    
    column_name = column_map[factor]
    # SAFETY: column_name is always from the whitelist above (validated at line 111-116)
    assert column_name in column_map.values(), f"Invalid column: {column_name}"
    
    if date:
        try:
            query_date = datetime.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        
        query = text(f"""
            SELECT market_id, {column_name} as score, score_date
            FROM market_factor_scores
            WHERE score_date = (
                SELECT MAX(score_date)
                FROM market_factor_scores
                WHERE score_date <= :date
            )
            AND {column_name} IS NOT NULL
            ORDER BY {column_name} DESC
            LIMIT :limit
        """)
        
        result = await session.execute(query, {"date": query_date, "limit": limit})
    else:
        query = text(f"""
            SELECT market_id, {column_name} as score, score_date
            FROM market_factor_scores
            WHERE score_date = (SELECT MAX(score_date) FROM market_factor_scores)
            AND {column_name} IS NOT NULL
            ORDER BY {column_name} DESC
            LIMIT :limit
        """)
        
        result = await session.execute(query, {"limit": limit})
    
    rows = result.fetchall()
    
    return {
        "factor": factor,
        "markets": [
            {
                "market_id": row.market_id,
                "score": float(row.score),
                "score_date": row.score_date.isoformat(),
            }
            for row in rows
        ],
    }


@router.get("/factors/daily-returns")
async def get_daily_factor_returns(
    start_date: str = Query(..., description="Start date in YYYY-MM-DD format"),
    end_date: str = Query(..., description="End date in YYYY-MM-DD format"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get daily factor returns for a date range.
    """
    try:
        start = datetime.fromisoformat(start_date)
        end = datetime.fromisoformat(end_date)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
    
    query = text("""
        SELECT return_date, mkt_rf, liq, vol_factor, mom, ttc, politics, crypto, sports
        FROM daily_factor_returns
        WHERE return_date >= :start_date AND return_date <= :end_date
        ORDER BY return_date ASC
    """)
    
    result = await session.execute(query, {"start_date": start.date(), "end_date": end.date()})
    rows = result.fetchall()
    
    if len(rows) == 0:
        raise HTTPException(status_code=404, detail="No factor returns found for this date range")
    
    return {
        "start_date": start_date,
        "end_date": end_date,
        "count": len(rows),
        "returns": [
            {
                "date": row.return_date.isoformat(),
                "mkt_rf": float(row.mkt_rf) if row.mkt_rf is not None else None,
                "liquidity": float(row.liq) if row.liq is not None else None,
                "volume": float(row.vol_factor) if row.vol_factor is not None else None,
                "momentum": float(row.mom) if row.mom is not None else None,
                "time_to_close": float(row.ttc) if row.ttc is not None else None,
                "politics": float(row.politics) if row.politics is not None else None,
                "crypto": float(row.crypto) if row.crypto is not None else None,
                "sports": float(row.sports) if row.sports is not None else None,
            }
            for row in rows
        ],
    }


@router.get("/factors/exposure/market/{market_id}")
async def get_market_factor_exposure(
    market_id: str,
    lookback_days: int = Query(30, ge=7, le=365),
    date: Optional[str] = Query(None, description="Analysis date in YYYY-MM-DD format"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get factor regression results (exposures) for a market.
    """
    if date:
        try:
            query_date = datetime.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        
        query = text("""
            SELECT *
            FROM market_factor_exposures
            WHERE market_id = :market_id
            AND lookback_days = :lookback_days
            AND analysis_date <= :date
            ORDER BY analysis_date DESC
            LIMIT 1
        """)
        
        result = await session.execute(
            query,
            {"market_id": market_id, "lookback_days": lookback_days, "date": query_date},
        )
    else:
        query = text("""
            SELECT *
            FROM market_factor_exposures
            WHERE market_id = :market_id
            AND lookback_days = :lookback_days
            ORDER BY analysis_date DESC
            LIMIT 1
        """)
        
        result = await session.execute(
            query,
            {"market_id": market_id, "lookback_days": lookback_days},
        )
    
    row = result.fetchone()
    
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="No factor exposure found for this market",
        )
    
    return {
        "market_id": row.market_id,
        "analysis_date": row.analysis_date.isoformat(),
        "lookback_days": row.lookback_days,
        "factor_betas": {
            "market": float(row.beta_mkt) if row.beta_mkt is not None else None,
            "liquidity": float(row.beta_liq) if row.beta_liq is not None else None,
            "volume": float(row.beta_vol) if row.beta_vol is not None else None,
            "momentum": float(row.beta_mom) if row.beta_mom is not None else None,
            "time_to_close": float(row.beta_ttc) if row.beta_ttc is not None else None,
        },
        "statistics": {
            "alpha": float(row.alpha) if row.alpha is not None else None,
            "r_squared": float(row.r_squared) if row.r_squared is not None else None,
            "residual_vol": float(row.residual_vol) if row.residual_vol is not None else None,
            "information_ratio": float(row.information_ratio) if row.information_ratio is not None else None,
            "observations": row.observations,
        },
    }


@router.post("/factors/calculate")
async def calculate_factors(
    min_liquidity: float = Query(100.0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    """
    Calculate factors for all active markets.

    This is a background task that can take several seconds.
    """
    # Lazy import to reduce startup memory
    from polytrader.analytics.factors.factor_calculator import FactorCalculator

    calculator = FactorCalculator(session)
    
    reference_date = datetime.now(timezone.utc)
    
    try:
        factors_dict = await calculator.calculate_all_factors(
            reference_date=reference_date,
            min_liquidity=min_liquidity,
        )
        
        # Store in database
        count = await calculator.store_factors(factors_dict, reference_date)
        
        return {
            "status": "success",
            "markets_processed": len(factors_dict),
            "records_stored": count,
            "reference_date": reference_date.isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Factor calculation failed: {str(e)}")


@router.get("/factors/summary")
async def get_factor_summary(
    date: Optional[str] = Query(None, description="Date in YYYY-MM-DD format"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get summary statistics for factor scores across all markets.
    """
    if date:
        try:
            query_date = datetime.fromisoformat(date)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

        query = text("""
            SELECT
                COUNT(*) as market_count,
                AVG(composite_score) as avg_composite,
                STDDEV(composite_score) as std_composite,
                AVG(liquidity_percentile) as avg_liquidity,
                AVG(volume_percentile) as avg_volume,
                AVG(momentum_percentile) as avg_momentum,
                AVG(volatility_percentile) as avg_volatility,
                MAX(score_date) as latest_date
            FROM market_factor_scores
            WHERE score_date = (
                SELECT MAX(score_date)
                FROM market_factor_scores
                WHERE score_date <= :date
            )
        """)
        result = await session.execute(query, {"date": query_date})
    else:
        query = text("""
            SELECT
                COUNT(*) as market_count,
                AVG(composite_score) as avg_composite,
                STDDEV(composite_score) as std_composite,
                AVG(liquidity_percentile) as avg_liquidity,
                AVG(volume_percentile) as avg_volume,
                AVG(momentum_percentile) as avg_momentum,
                AVG(volatility_percentile) as avg_volatility,
                MAX(score_date) as latest_date
            FROM market_factor_scores
            WHERE score_date = (SELECT MAX(score_date) FROM market_factor_scores)
        """)
        result = await session.execute(query)
    row = result.fetchone()
    
    if row is None or row.market_count == 0:
        raise HTTPException(status_code=404, detail="No factor data available")
    
    return {
        "market_count": row.market_count,
        "latest_date": row.latest_date.isoformat() if row.latest_date else None,
        "averages": {
            "composite": float(row.avg_composite) if row.avg_composite is not None else None,
            "liquidity": float(row.avg_liquidity) if row.avg_liquidity is not None else None,
            "volume": float(row.avg_volume) if row.avg_volume is not None else None,
            "momentum": float(row.avg_momentum) if row.avg_momentum is not None else None,
            "volatility": float(row.avg_volatility) if row.avg_volatility is not None else None,
        },
        "std_composite": float(row.std_composite) if row.std_composite is not None else None,
    }
