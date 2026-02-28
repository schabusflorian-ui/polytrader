"""
Outcome storage for Agent 12 IC Analysis.

Stores trade outcomes (signals + realized returns) for IC computation.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from polytrader.analytics.ic_calculator import TradeOutcome
from polytrader.core.logging import get_logger
from polytrader.data.storage.database import Database

logger = get_logger(__name__)


class OutcomeStore:
    """Store and retrieve trade outcomes for IC analysis."""
    
    def __init__(self, database: Database):
        """Initialize outcome store.
        
        Args:
            database: Database connection.
        """
        self.database = database
        self._outcomes_saved = 0
    
    def save_outcome(self, outcome: TradeOutcome) -> bool:
        """Save trade outcome to database.
        
        Args:
            outcome: TradeOutcome to save.
        
        Returns:
            True if saved successfully, False otherwise.
        """
        try:
            query = """
                INSERT INTO trade_outcomes (
                    market_id,
                    strategy_name,
                    signal_timestamp,
                    entry_price,
                    exit_price,
                    return_pct,
                    pnl,
                    exit_timestamp,
                    position_size,
                    signal_strength
                ) VALUES (
                    %(market_id)s,
                    %(strategy_name)s,
                    %(signal_timestamp)s,
                    %(entry_price)s,
                    %(exit_price)s,
                    %(return_pct)s,
                    %(pnl)s,
                    %(exit_timestamp)s,
                    %(position_size)s,
                    %(signal_strength)s
                )
                ON CONFLICT (strategy_name, exit_timestamp, market_id) 
                DO UPDATE SET
                    return_pct = EXCLUDED.return_pct,
                    pnl = EXCLUDED.pnl,
                    position_size = EXCLUDED.position_size
            """
            
            params = {
                "market_id": outcome.market_id,
                "strategy_name": outcome.strategy_name,
                "signal_timestamp": outcome.signal_timestamp,
                "entry_price": outcome.entry_price,
                "exit_price": outcome.exit_price,
                "return_pct": outcome.return_pct,
                "pnl": outcome.pnl,
                "exit_timestamp": outcome.exit_timestamp,
                "position_size": getattr(outcome, 'position_size', None),
                "signal_strength": getattr(outcome, 'signal_strength', None),
            }
            
            self.database.execute(query, params)
            self._outcomes_saved += 1
            
            logger.debug(
                "outcome_saved",
                strategy=outcome.strategy_name,
                market_id=outcome.market_id,
                return_pct=f"{outcome.return_pct*100:.2f}%",
                total_saved=self._outcomes_saved,
            )
            
            return True
            
        except Exception as e:
            logger.error(
                "outcome_save_failed",
                error=str(e),
                strategy=outcome.strategy_name,
                market_id=outcome.market_id,
            )
            return False
    
    def get_by_strategy(
        self,
        strategy_name: str,
        days: int = 90,
        min_outcomes: int = 10,
    ) -> list[TradeOutcome]:
        """Get outcomes for a strategy.
        
        Args:
            strategy_name: Strategy name.
            days: Lookback days.
            min_outcomes: Minimum outcomes to return (returns empty if less).
        
        Returns:
            List of TradeOutcome objects.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            
            query = """
                SELECT 
                    market_id,
                    strategy_name,
                    signal_timestamp,
                    entry_price,
                    exit_price,
                    return_pct,
                    pnl,
                    exit_timestamp,
                    position_size,
                    signal_strength
                FROM trade_outcomes
                WHERE strategy_name = %(strategy_name)s
                  AND exit_timestamp > %(cutoff)s
                ORDER BY exit_timestamp DESC
            """
            
            rows = self.database.fetch_all(
                query,
                {"strategy_name": strategy_name, "cutoff": cutoff}
            )
            
            if len(rows) < min_outcomes:
                logger.debug(
                    "insufficient_outcomes",
                    strategy=strategy_name,
                    count=len(rows),
                    min_required=min_outcomes,
                )
                return []
            
            outcomes = [self._row_to_outcome(row) for row in rows]
            
            logger.debug(
                "outcomes_retrieved",
                strategy=strategy_name,
                count=len(outcomes),
                days=days,
            )
            
            return outcomes
            
        except Exception as e:
            logger.error(
                "outcome_retrieval_failed",
                error=str(e),
                strategy=strategy_name,
            )
            return []
    
    def get_all_recent(self, days: int = 90) -> list[TradeOutcome]:
        """Get all recent outcomes across all strategies.
        
        Args:
            days: Lookback days.
        
        Returns:
            List of TradeOutcome objects.
        """
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            
            query = """
                SELECT 
                    market_id,
                    strategy_name,
                    signal_timestamp,
                    entry_price,
                    exit_price,
                    return_pct,
                    pnl,
                    exit_timestamp,
                    position_size,
                    signal_strength
                FROM trade_outcomes
                WHERE exit_timestamp > %(cutoff)s
                ORDER BY exit_timestamp DESC
            """
            
            rows = self.database.fetch_all(query, {"cutoff": cutoff})
            outcomes = [self._row_to_outcome(row) for row in rows]
            
            logger.debug(
                "all_outcomes_retrieved",
                count=len(outcomes),
                days=days,
            )
            
            return outcomes
            
        except Exception as e:
            logger.error(
                "all_outcomes_retrieval_failed",
                error=str(e),
            )
            return []
    
    def get_strategy_names(self, days: int = 90, min_outcomes: int = 10) -> list[str]:
        """Get list of strategies with sufficient outcomes.
        
        Args:
            days: Lookback days.
            min_outcomes: Minimum outcomes required.
        
        Returns:
            List of strategy names.
        """
        try:
            from sqlalchemy import text

            cutoff = datetime.now(timezone.utc) - timedelta(days=days)

            query = text("""
                SELECT strategy_name, COUNT(*) as outcome_count
                FROM trade_outcomes
                WHERE exit_timestamp > :cutoff
                GROUP BY strategy_name
                HAVING COUNT(*) >= :min_outcomes
                ORDER BY outcome_count DESC
            """)

            with self.database.session() as session:
                result = session.execute(query, {"cutoff": cutoff, "min_outcomes": min_outcomes})
                rows = result.fetchall()

            strategies = [row[0] for row in rows]  # row[0] is strategy_name
            
            logger.debug(
                "strategies_with_outcomes",
                count=len(strategies),
                min_outcomes=min_outcomes,
            )
            
            return strategies
            
        except Exception as e:
            logger.error(
                "strategy_list_failed",
                error=str(e),
            )
            return []
    
    def _row_to_outcome(self, row: dict) -> TradeOutcome:
        """Convert database row to TradeOutcome object.
        
        Args:
            row: Database row dict.
        
        Returns:
            TradeOutcome object.
        """
        return TradeOutcome(
            market_id=row['market_id'],
            signal_timestamp=row['signal_timestamp'],
            entry_price=float(row['entry_price']),
            exit_price=float(row['exit_price']),
            return_pct=float(row['return_pct']),
            pnl=float(row['pnl']),
            exit_timestamp=row['exit_timestamp'],
            strategy_name=row['strategy_name'],
        )
    
    def get_stats(self) -> dict:
        """Get outcome store statistics.
        
        Returns:
            Dict with statistics.
        """
        try:
            query = """
                SELECT 
                    COUNT(*) as total_outcomes,
                    COUNT(DISTINCT strategy_name) as strategy_count,
                    COUNT(DISTINCT market_id) as market_count,
                    MIN(exit_timestamp) as oldest_outcome,
                    MAX(exit_timestamp) as newest_outcome
                FROM trade_outcomes
            """
            
            row = self.database.fetch_one(query)
            
            return {
                "total_outcomes": row['total_outcomes'],
                "strategy_count": row['strategy_count'],
                "market_count": row['market_count'],
                "oldest_outcome": row['oldest_outcome'],
                "newest_outcome": row['newest_outcome'],
                "outcomes_saved_this_session": self._outcomes_saved,
            }
            
        except Exception as e:
            logger.error("stats_failed", error=str(e))
            return {"error": str(e)}


# Global instance
_outcome_store: Optional[OutcomeStore] = None


def initialize_outcome_store(database: Database) -> OutcomeStore:
    """Initialize global outcome store.
    
    Args:
        database: Database connection.
    
    Returns:
        Initialized outcome store.
    """
    global _outcome_store
    _outcome_store = OutcomeStore(database)
    logger.info("outcome_store_initialized")
    return _outcome_store


def get_outcome_store() -> Optional[OutcomeStore]:
    """Get global outcome store instance.
    
    Returns:
        Outcome store or None if not initialized.
    """
    return _outcome_store
