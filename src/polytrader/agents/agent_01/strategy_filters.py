"""
Strategy Readiness Filters for Agent 01.

Provides functions to filter markets based on data completeness requirements
for specific strategies. Based on data quality audit findings.

Usage:
    from polytrader.agents.agent_01.strategy_filters import (
        get_timedecay_ready_markets,
        get_clearwin_ready_markets,
        get_strategy_ready_markets,
    )
    
    with database.session() as session:
        timedecay_markets = get_timedecay_ready_markets(session)
        clearwin_markets = get_clearwin_ready_markets(session)
        all_ready = get_strategy_ready_markets(session)
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def get_timedecay_ready_markets(
    session: Session,
    min_time_to_close_hours: float = 1.0,
    max_time_to_close_hours: float = 720.0,  # 30 days default (expanded from 24h)
    use_fallback: bool = True,
    fallback_max_age_days: int = 30,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Get markets ready for TimeDecayValueStrategy.
    
    Requirements:
    - end_date in valid range (min_time_to_close to max_time_to_close hours from now)
    - OR (if use_fallback): created_at within fallback_max_age_days
    - At least 1 outcome with valid price (0 < price < 1)
    
    Args:
        session: Database session.
        min_time_to_close_hours: Minimum hours until close (default 1).
        max_time_to_close_hours: Maximum hours until close (default 720 = 30 days).
        use_fallback: Whether to include markets using created_at fallback.
        fallback_max_age_days: Max age for created_at fallback.
        limit: Optional limit on results.
        
    Returns:
        List of market dicts with id, question, end_date, liquidity, category.
    """
    limit_clause = "LIMIT :limit" if limit else ""
    fallback_condition = "OR" if use_fallback else "AND FALSE"

    query = text(f"""
        SELECT DISTINCT
            m.id,
            m.question,
            m.end_date,
            m.created_at,
            m.liquidity,
            m.category,
            CASE
                WHEN m.end_date IS NOT NULL THEN 'end_date'
                ELSE 'created_at_fallback'
            END as time_source
        FROM markets m
        JOIN outcomes o ON o.market_id = m.id
        WHERE m.status = 'open'
          AND o.price > 0 AND o.price < 1
          AND (
              -- Has end_date in valid range
              (m.end_date IS NOT NULL
               AND m.end_date > NOW() + MAKE_INTERVAL(hours => :min_hours)
               AND m.end_date < NOW() + MAKE_INTERVAL(hours => :max_hours))
              {fallback_condition}
              -- Or has created_at for fallback
              (m.end_date IS NULL
               AND m.created_at IS NOT NULL
               AND m.created_at > NOW() - MAKE_INTERVAL(days => :fallback_days))
          )
        ORDER BY m.liquidity DESC NULLS LAST
        {limit_clause}
    """)

    params = {
        "min_hours": int(min_time_to_close_hours),
        "max_hours": int(max_time_to_close_hours),
        "fallback_days": int(fallback_max_age_days),
    }
    if limit:
        params["limit"] = int(limit)

    results = session.execute(query, params).fetchall()
    
    markets = [
        {
            "id": row[0],
            "question": row[1],
            "end_date": row[2],
            "created_at": row[3],
            "liquidity": float(row[4]) if row[4] else 0,
            "category": row[5],
            "time_source": row[6],
        }
        for row in results
    ]
    
    logger.info(
        "timedecay_ready_markets",
        count=len(markets),
        min_hours=min_time_to_close_hours,
        max_hours=max_time_to_close_hours,
        use_fallback=use_fallback,
    )
    
    return markets


def get_clearwin_ready_markets(
    session: Session,
    min_outcomes: int = 2,
    include_ohlcv_fallback: bool = True,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Get markets ready for ClearWinDetection.
    
    Requirements:
    - 2+ outcomes with valid prices (0 < price < 1)
    - OR (if include_ohlcv_fallback): binary market (2 outcomes) with OHLCV data
    
    Args:
        session: Database session.
        min_outcomes: Minimum number of priced outcomes required (default 2).
        include_ohlcv_fallback: Include binary markets with OHLCV for price synthesis.
        limit: Optional limit on results.
        
    Returns:
        List of market dicts with id, question, outcome_count, priced_count, liquidity.
    """
    limit_clause = "LIMIT :limit" if limit else ""

    # Main query for markets with priced outcomes (parameterized)
    base_query = """
        SELECT
            m.id,
            m.question,
            m.liquidity,
            m.category,
            COUNT(o.id) as outcome_count,
            SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) as priced_count,
            'priced_outcomes' as data_source
        FROM markets m
        JOIN outcomes o ON o.market_id = m.id
        WHERE m.status = 'open'
        GROUP BY m.id, m.question, m.liquidity, m.category
        HAVING SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) >= :min_outcomes
    """
    
    if include_ohlcv_fallback:
        # Add binary markets with OHLCV (can synthesize prices)
        query = text(f"""
            WITH priced_markets AS (
                {base_query}
            ),
            ohlcv_binary_markets AS (
                SELECT 
                    m.id,
                    m.question,
                    m.liquidity,
                    m.category,
                    COUNT(DISTINCT o.id) as outcome_count,
                    0 as priced_count,
                    'ohlcv_fallback' as data_source
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                  AND m.id NOT IN (SELECT id FROM priced_markets)
                  AND EXISTS (SELECT 1 FROM ohlcv_bars b WHERE b.market_id = m.id LIMIT 1)
                GROUP BY m.id, m.question, m.liquidity, m.category
                HAVING COUNT(DISTINCT o.id) = 2
            )
            SELECT * FROM priced_markets
            UNION ALL
            SELECT * FROM ohlcv_binary_markets
            ORDER BY liquidity DESC NULLS LAST
            {limit_clause}
        """)
    else:
        query = text(f"""
            {base_query}
            ORDER BY m.liquidity DESC NULLS LAST
            {limit_clause}
        """)
    
    params = {"min_outcomes": int(min_outcomes)}
    if limit:
        params["limit"] = int(limit)

    results = session.execute(query, params).fetchall()

    markets = [
        {
            "id": row[0],
            "question": row[1],
            "liquidity": float(row[2]) if row[2] else 0,
            "category": row[3],
            "outcome_count": row[4],
            "priced_count": row[5],
            "data_source": row[6],
        }
        for row in results
    ]
    
    logger.info(
        "clearwin_ready_markets",
        count=len(markets),
        min_outcomes=min_outcomes,
        include_ohlcv_fallback=include_ohlcv_fallback,
    )
    
    return markets


def get_strategy_ready_markets(
    session: Session,
    strategies: Optional[list[str]] = None,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Get markets ready for all specified strategies.
    
    Args:
        session: Database session.
        strategies: List of strategy names to check. Default: both TimeDecay and ClearWin.
        limit: Optional limit on results.
        
    Returns:
        List of market dicts ready for all specified strategies.
    """
    if strategies is None:
        strategies = ["TimeDecayValueStrategy", "ClearWinDetection"]
    
    limit_clause = f"LIMIT {limit}" if limit else ""
    
    # Markets ready for BOTH strategies
    query = text(f"""
        WITH market_readiness AS (
            SELECT 
                m.id,
                m.question,
                m.end_date,
                m.created_at,
                m.liquidity,
                m.category,
                COUNT(o.id) as outcome_count,
                SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) as priced_count,
                -- TimeDecay readiness
                CASE WHEN 
                    (m.end_date IS NOT NULL AND m.end_date > NOW() + INTERVAL '1 hour' AND m.end_date < NOW() + INTERVAL '720 hours')
                    OR (m.end_date IS NULL AND m.created_at > NOW() - INTERVAL '30 days')
                THEN true ELSE false END as timedecay_ready,
                -- ClearWin readiness (checked in HAVING)
                true as clearwin_ready
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
            GROUP BY m.id, m.question, m.end_date, m.created_at, m.liquidity, m.category
            HAVING SUM(CASE WHEN o.price > 0 AND o.price < 1 THEN 1 ELSE 0 END) >= 2
        )
        SELECT 
            id, question, end_date, created_at, liquidity, category,
            outcome_count, priced_count, timedecay_ready
        FROM market_readiness
        WHERE timedecay_ready = true
        ORDER BY liquidity DESC NULLS LAST
        {limit_clause}
    """)
    
    results = session.execute(query).fetchall()
    
    markets = [
        {
            "id": row[0],
            "question": row[1],
            "end_date": row[2],
            "created_at": row[3],
            "liquidity": float(row[4]) if row[4] else 0,
            "category": row[5],
            "outcome_count": row[6],
            "priced_count": row[7],
            "timedecay_ready": row[8],
            "clearwin_ready": True,  # Filtered by HAVING clause
        }
        for row in results
    ]
    
    logger.info(
        "strategy_ready_markets",
        count=len(markets),
        strategies=strategies,
    )
    
    return markets


def get_strategy_readiness_summary(session: Session) -> dict[str, Any]:
    """Get summary statistics on strategy readiness.
    
    Args:
        session: Database session.
        
    Returns:
        Dict with readiness counts and percentages.
    """
    # Total open markets
    total_query = text("SELECT COUNT(*) FROM markets WHERE status = 'open'")
    total_open = session.execute(total_query).scalar() or 0
    
    # TimeDecay ready (expanded window)
    timedecay_query = text("""
        SELECT COUNT(DISTINCT m.id)
        FROM markets m
        JOIN outcomes o ON o.market_id = m.id
        WHERE m.status = 'open'
          AND o.price > 0 AND o.price < 1
          AND (
              (m.end_date IS NOT NULL AND m.end_date > NOW() + INTERVAL '1 hour' AND m.end_date < NOW() + INTERVAL '720 hours')
              OR (m.end_date IS NULL AND m.created_at > NOW() - INTERVAL '30 days')
          )
    """)
    timedecay_ready = session.execute(timedecay_query).scalar() or 0
    
    # ClearWin ready
    clearwin_query = text("""
        SELECT COUNT(*)
        FROM (
            SELECT m.id
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
              AND o.price > 0 AND o.price < 1
            GROUP BY m.id
            HAVING COUNT(o.id) >= 2
        ) sub
    """)
    clearwin_ready = session.execute(clearwin_query).scalar() or 0
    
    # Both ready
    both_query = text("""
        SELECT COUNT(*)
        FROM (
            SELECT m.id
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id
            WHERE m.status = 'open'
              AND o.price > 0 AND o.price < 1
              AND (
                  (m.end_date IS NOT NULL AND m.end_date > NOW() + INTERVAL '1 hour' AND m.end_date < NOW() + INTERVAL '720 hours')
                  OR (m.end_date IS NULL AND m.created_at > NOW() - INTERVAL '30 days')
              )
            GROUP BY m.id
            HAVING COUNT(o.id) >= 2
        ) sub
    """)
    both_ready = session.execute(both_query).scalar() or 0
    
    return {
        "total_open_markets": total_open,
        "timedecay_ready": {
            "count": timedecay_ready,
            "percent": round(timedecay_ready / max(total_open, 1) * 100, 2),
        },
        "clearwin_ready": {
            "count": clearwin_ready,
            "percent": round(clearwin_ready / max(total_open, 1) * 100, 2),
        },
        "both_ready": {
            "count": both_ready,
            "percent": round(both_ready / max(total_open, 1) * 100, 2),
        },
    }
