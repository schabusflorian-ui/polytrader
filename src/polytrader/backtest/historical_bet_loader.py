"""
Historical bet loader for Kelly optimization.

Loads historical bets, signals, and trades from database for backtesting
and optimization analysis.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, list

from polytrader.analytics.ic_calculator import TradeOutcome
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database, get_database
from polytrader.data.storage.outcome_store import OutcomeStore

logger = get_logger(__name__)


@dataclass
class HistoricalBet:
    """Historical bet with signal and outcome data."""

    market_id: str
    """Market identifier."""
    
    strategy_name: str
    """Strategy that generated the signal."""
    
    signal_timestamp: datetime
    """When the signal was generated."""
    
    entry_price: float
    """Entry price."""
    
    exit_price: float
    """Exit price (resolution price)."""
    
    return_pct: float
    """Realized return percentage."""
    
    pnl: float
    """Profit/loss in dollars."""
    
    exit_timestamp: datetime
    """When the trade was closed/resolved."""
    
    # Signal metadata
    estimated_probability: Optional[float] = None
    """Estimated probability from strategy."""
    
    estimated_edge: Optional[float] = None
    """Estimated edge at time of signal."""
    
    market_price: Optional[float] = None
    """Market price at time of signal."""
    
    confidence: Optional[float] = None
    """Strategy confidence score."""
    
    # Market metadata
    category: Optional[str] = None
    """Market category."""
    
    liquidity_tier: Optional[str] = None
    """Liquidity tier (high/medium/low)."""
    
    time_to_resolution_hours: Optional[float] = None
    """Hours from signal to resolution."""
    
    kelly_fraction: Optional[float] = None
    """Kelly fraction used for this bet."""


class HistoricalBetLoader:
    """Load historical bets from database."""

    def __init__(self, database: Optional[Database] = None):
        """Initialize historical bet loader.
        
        Args:
            database: Database instance (uses global if None).
        """
        self.database = database or get_database()
        self.outcome_store = OutcomeStore(self.database)

    def load_bets(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        strategy_names: Optional[list[str]] = None,
        min_outcomes: int = 10,
    ) -> list[HistoricalBet]:
        """Load historical bets from database.
        
        Args:
            start_date: Optional start date filter.
            end_date: Optional end date filter.
            strategy_names: Optional list of strategy names to filter.
            min_outcomes: Minimum outcomes per strategy (returns empty if less).
        
        Returns:
            List of HistoricalBet objects.
        """
        logger.info(
            "loading_historical_bets",
            start_date=start_date.isoformat() if start_date else None,
            end_date=end_date.isoformat() if end_date else None,
            strategy_names=strategy_names,
        )
        
        # Load trade outcomes
        if strategy_names:
            all_outcomes = []
            for strategy in strategy_names:
                outcomes = self.outcome_store.get_by_strategy(
                    strategy_name=strategy,
                    days=365,  # 1 year lookback
                    min_outcomes=min_outcomes,
                )
                all_outcomes.extend(outcomes)
        else:
            # Load all recent outcomes
            all_outcomes = self.outcome_store.get_all_recent(days=365)
        
        # Filter by date if provided
        if start_date or end_date:
            filtered_outcomes = []
            for outcome in all_outcomes:
                if start_date and outcome.exit_timestamp < start_date:
                    continue
                if end_date and outcome.exit_timestamp > end_date:
                    continue
                filtered_outcomes.append(outcome)
            all_outcomes = filtered_outcomes
        
        # Convert to HistoricalBet objects
        historical_bets = []
        for outcome in all_outcomes:
            bet = self._outcome_to_historical_bet(outcome)
            if bet:
                historical_bets.append(bet)
        
        logger.info(
            "historical_bets_loaded",
            count=len(historical_bets),
            strategies=len(set(b.strategy_name for b in historical_bets)),
        )
        
        return historical_bets

    def load_bets_by_strategy(
        self,
        strategy_name: str,
        days: int = 90,
        min_outcomes: int = 10,
    ) -> list[HistoricalBet]:
        """Load historical bets for a specific strategy.
        
        Args:
            strategy_name: Strategy name.
            days: Lookback days.
            min_outcomes: Minimum outcomes required.
        
        Returns:
            List of HistoricalBet objects.
        """
        outcomes = self.outcome_store.get_by_strategy(
            strategy_name=strategy_name,
            days=days,
            min_outcomes=min_outcomes,
        )
        
        return [self._outcome_to_historical_bet(o) for o in outcomes if self._outcome_to_historical_bet(o)]

    def _outcome_to_historical_bet(self, outcome: TradeOutcome) -> Optional[HistoricalBet]:
        """Convert TradeOutcome to HistoricalBet.
        
        Args:
            outcome: TradeOutcome from database.
        
        Returns:
            HistoricalBet object or None if conversion fails.
        """
        try:
            # Calculate time to resolution
            time_to_resolution = None
            if outcome.signal_timestamp and outcome.exit_timestamp:
                delta = outcome.exit_timestamp - outcome.signal_timestamp
                time_to_resolution = delta.total_seconds() / 3600.0  # Convert to hours
            
            # Try to get signal metadata from database
            estimated_prob = getattr(outcome, 'predicted_probability', None)
            estimated_edge = getattr(outcome, 'estimated_edge', None)
            market_price = None
            confidence = getattr(outcome, 'signal_strength', None)
            category = None
            liquidity_tier = None
            kelly_fraction = getattr(outcome, 'kelly_fraction', None)
            
            # Query signals table for metadata
            try:
                query = """
                    SELECT 
                        metadata,
                        market_id
                    FROM signals
                    WHERE market_id = %(market_id)s
                      AND source LIKE %(strategy_pattern)s
                      AND timestamp BETWEEN %(signal_start)s AND %(signal_end)s
                    ORDER BY timestamp DESC
                    LIMIT 1
                """
                
                signal_start = outcome.signal_timestamp - timedelta(minutes=5)
                signal_end = outcome.signal_timestamp + timedelta(minutes=5)
                
                rows = self.database.fetch_all(
                    query,
                    {
                        "market_id": outcome.market_id,
                        "strategy_pattern": f"%{outcome.strategy_name}%",
                        "signal_start": signal_start,
                        "signal_end": signal_end,
                    }
                )
                
                if rows:
                    metadata = rows[0].get("metadata", {})
                    if isinstance(metadata, dict):
                        estimated_prob = metadata.get("estimated_prob")
                        estimated_edge = metadata.get("edge")
                        market_price = metadata.get("market_price")
                        confidence = metadata.get("confidence")
                        kelly_fraction = metadata.get("kelly_fraction")
            except Exception as e:
                logger.debug(
                    "failed_to_load_signal_metadata",
                    error=str(e),
                    market_id=outcome.market_id,
                )
            
            # Try to get market metadata
            try:
                query = """
                    SELECT category, liquidity_tier
                    FROM markets
                    WHERE id = %(market_id)s
                """
                rows = self.database.fetch_all(query, {"market_id": outcome.market_id})
                if rows:
                    category = rows[0].get("category")
                    liquidity_tier = rows[0].get("liquidity_tier")
            except Exception as e:
                logger.debug(
                    "failed_to_load_market_metadata",
                    error=str(e),
                    market_id=outcome.market_id,
                )
            
            return HistoricalBet(
                market_id=outcome.market_id,
                strategy_name=outcome.strategy_name,
                signal_timestamp=outcome.signal_timestamp,
                entry_price=outcome.entry_price,
                exit_price=outcome.exit_price,
                return_pct=outcome.return_pct,
                pnl=outcome.pnl,
                exit_timestamp=outcome.exit_timestamp,
                estimated_probability=estimated_prob,
                estimated_edge=estimated_edge,
                market_price=market_price,
                confidence=confidence,
                category=category,
                liquidity_tier=liquidity_tier,
                time_to_resolution_hours=time_to_resolution,
                kelly_fraction=kelly_fraction,
            )
        except Exception as e:
            logger.warning(
                "failed_to_convert_outcome",
                error=str(e),
                market_id=outcome.market_id,
            )
            return None

    def get_resolved_markets_count(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> int:
        """Get count of resolved markets in date range.
        
        Args:
            start_date: Optional start date.
            end_date: Optional end date.
        
        Returns:
            Count of resolved markets.
        """
        try:
            query = """
                SELECT COUNT(DISTINCT market_id) as count
                FROM trade_outcomes
                WHERE exit_timestamp IS NOT NULL
            """
            params = {}
            
            if start_date:
                query += " AND exit_timestamp >= %(start_date)s"
                params["start_date"] = start_date
            if end_date:
                query += " AND exit_timestamp <= %(end_date)s"
                params["end_date"] = end_date
            
            rows = self.database.fetch_all(query, params)
            return rows[0].get("count", 0) if rows else 0
        except Exception as e:
            logger.warning("failed_to_count_resolved_markets", error=str(e))
            return 0

    def get_total_trades_count(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> int:
        """Get total count of trades in date range.
        
        Args:
            start_date: Optional start date.
            end_date: Optional end date.
        
        Returns:
            Count of trades.
        """
        try:
            query = """
                SELECT COUNT(*) as count
                FROM trade_outcomes
                WHERE exit_timestamp IS NOT NULL
            """
            params = {}
            
            if start_date:
                query += " AND exit_timestamp >= %(start_date)s"
                params["start_date"] = start_date
            if end_date:
                query += " AND exit_timestamp <= %(end_date)s"
                params["end_date"] = end_date
            
            rows = self.database.fetch_all(query, params)
            return rows[0].get("count", 0) if rows else 0
        except Exception as e:
            logger.warning("failed_to_count_trades", error=str(e))
            return 0
