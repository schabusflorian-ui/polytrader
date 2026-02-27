"""
Market Resolution Handler for Factor Validation.

Automatically validates factor predictions when markets resolve.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_validator import FactorOutcomeValidator
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ResolutionHandler:
    """
    Handles market resolutions for factor validation.
    
    Professional Practice:
    - Close the loop: Validate what you predicted
    - Update IC metrics when new data available
    - Learn from outcomes to improve factors
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the resolution handler.
        
        Args:
            session: Database session
        """
        self.session = session
        self.validator = FactorOutcomeValidator(session)
        self.logger = logger
    
    async def on_market_resolved(
        self,
        market_id: str,
        resolved_outcome_id: str,
        resolution_date: Optional[datetime] = None,
        actual_pnl: Optional[Decimal] = None
    ) -> dict:
        """
        Called when a market resolves.
        
        This is the integration point - call this from your market sync service
        whenever a market's status changes to 'resolved'.
        
        Args:
            market_id: Market that resolved
            resolved_outcome_id: Which outcome won
            resolution_date: When it resolved (default: now)
            actual_pnl: P&L if we traded this (optional)
            
        Returns:
            Summary of validation results
        """
        if resolution_date is None:
            resolution_date = datetime.now(timezone.utc)
        
        try:
            # Update all predictions for this market
            updated_count = await self.validator.validate_on_resolution(
                market_id=market_id,
                resolved_outcome_id=resolved_outcome_id,
                resolution_date=resolution_date,
                actual_pnl=actual_pnl
            )
            
            self.logger.info(
                "market_resolution_processed",
                market_id=market_id,
                resolved_outcome=resolved_outcome_id,
                predictions_updated=updated_count
            )
            
            return {
                'market_id': market_id,
                'resolved_outcome_id': resolved_outcome_id,
                'predictions_updated': updated_count,
                'resolution_date': resolution_date,
                'status': 'success'
            }
            
        except Exception as e:
            self.logger.error(
                "market_resolution_processing_failed",
                market_id=market_id,
                error=str(e)
            )
            return {
                'market_id': market_id,
                'status': 'error',
                'error': str(e)
            }
    
    async def process_recent_resolutions(
        self,
        lookback_hours: int = 24
    ) -> dict:
        """
        Process all markets that resolved in last N hours.
        
        Useful for batch processing or catching up after downtime.
        
        Args:
            lookback_hours: Hours to look back
            
        Returns:
            Summary of batch processing
        """
        from sqlalchemy import text
        from datetime import timedelta
        
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
            
            # Find recently resolved markets
            query = text("""
                SELECT 
                    id as market_id,
                    resolved_outcome_id,
                    resolution_date
                FROM markets
                WHERE resolution_date >= :cutoff
                  AND resolved_outcome_id IS NOT NULL
                  AND status = 'resolved'
                ORDER BY resolution_date DESC
            """)
            
            result = await self.session.execute(query, {"cutoff": cutoff})
            markets = result.fetchall()
            
            processed = []
            for market in markets:
                result = await self.on_market_resolved(
                    market_id=market.market_id,
                    resolved_outcome_id=market.resolved_outcome_id,
                    resolution_date=market.resolution_date
                )
                processed.append(result)
            
            self.logger.info(
                "batch_resolution_processing_complete",
                markets_processed=len(processed),
                lookback_hours=lookback_hours
            )
            
            return {
                'markets_processed': len(processed),
                'lookback_hours': lookback_hours,
                'results': processed
            }
            
        except Exception as e:
            self.logger.error(
                "batch_resolution_processing_failed",
                error=str(e)
            )
            return {
                'status': 'error',
                'error': str(e)
            }


# Convenience function for easy integration
async def handle_market_resolution(
    session: AsyncSession,
    market_id: str,
    resolved_outcome_id: str,
    resolution_date: Optional[datetime] = None
) -> dict:
    """
    Convenience function to handle a market resolution.
    
    Usage:
        from polytrader.analytics.factors.resolution_handler import handle_market_resolution
        
        result = await handle_market_resolution(
            session=session,
            market_id="market123",
            resolved_outcome_id="outcome456"
        )
    """
    handler = ResolutionHandler(session)
    return await handler.on_market_resolved(
        market_id=market_id,
        resolved_outcome_id=resolved_outcome_id,
        resolution_date=resolution_date
    )
