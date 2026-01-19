"""
IC Monitoring Service - Track factor IC performance over time.

Monitors factor Information Coefficients and triggers alerts when they degrade.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OutcomeModel

logger = get_logger(__name__)


class ICMonitor:
    """
    Monitor factor IC performance and trigger weight adjustments.
    """
    
    def __init__(self, session: AsyncSession, alert_threshold: float = 0.20):
        """
        Initialize IC Monitor.
        
        Args:
            session: Database session
            alert_threshold: Alert if IC drops by this fraction (0.20 = 20%)
        """
        self.session = session
        self.alert_threshold = alert_threshold
        
        # Baseline ICs from 910-market validation (Jan 2026)
        self.baseline_ics = {
            'momentum': 0.491,
            'liquidity': -0.170,
            'volume': 0.113
        }
        
        logger.info(
            "ic_monitor_initialized",
            alert_threshold=alert_threshold,
            baseline_ics=self.baseline_ics
        )
    
    async def check_ic_drift(self, lookback_days: int = 30) -> Dict[str, float]:
        """
        Calculate recent ICs and compare to baseline.
        
        Args:
            lookback_days: Number of days to look back for IC calculation
        
        Returns:
            Dictionary of IC changes (negative = degradation)
        """
        logger.info("ic_drift_check_started", lookback_days=lookback_days)
        
        # Calculate ICs on markets resolved in last N days
        recent_ics = await self._calculate_recent_ics(lookback_days)
        
        if not recent_ics:
            logger.warning("no_recent_resolutions", lookback_days=lookback_days)
            return {}
        
        drift = {}
        for factor, recent_ic in recent_ics.items():
            baseline = self.baseline_ics.get(factor, 0)
            
            if baseline != 0:
                pct_change = (recent_ic - baseline) / abs(baseline)
                drift[factor] = pct_change
                
                if abs(pct_change) > self.alert_threshold:
                    logger.warning(
                        "factor_ic_drift_detected",
                        factor=factor,
                        baseline=f"{baseline:.4f}",
                        recent=f"{recent_ic:.4f}",
                        drift_pct=f"{pct_change*100:.1f}%",
                        alert="DEGRADATION" if pct_change < 0 else "IMPROVEMENT"
                    )
                else:
                    logger.info(
                        "factor_ic_stable",
                        factor=factor,
                        baseline=f"{baseline:.4f}",
                        recent=f"{recent_ic:.4f}",
                        drift_pct=f"{pct_change*100:.1f}%"
                    )
        
        return drift
    
    async def _calculate_recent_ics(self, lookback_days: int) -> Dict[str, float]:
        """
        Calculate ICs on recently resolved markets.
        
        Args:
            lookback_days: Number of days to look back
        
        Returns:
            Dictionary of factor ICs
        """
        from sqlalchemy import select
        
        cutoff_date = datetime.utcnow() - timedelta(days=lookback_days)
        
        # Get recently resolved markets
        result = await self.session.execute(
            select(MarketModel).where(
                MarketModel.resolved_outcome_id.isnot(None),
                MarketModel.resolution_date >= cutoff_date
            )
        )
        recent_markets = result.scalars().all()
        
        logger.info(
            "recent_markets_fetched",
            count=len(recent_markets),
            lookback_days=lookback_days
        )
        
        if len(recent_markets) < 20:
            logger.warning(
                "insufficient_data_for_ic",
                count=len(recent_markets),
                required=20
            )
            return {}
        
        # Calculate ICs (simplified - use basic correlation)
        # In production, use the full IC calculation from calculate_factor_ic_comprehensive.py
        
        factor_values = {'momentum': [], 'liquidity': [], 'volume': []}
        outcomes = []
        
        for market in recent_markets:
            # Get winning outcome
            outcome_result = await self.session.execute(
                select(OutcomeModel).where(
                    OutcomeModel.id == market.resolved_outcome_id
                )
            )
            winning_outcome = outcome_result.scalar_one_or_none()
            
            if not winning_outcome:
                continue
            
            # Simplified outcome value (1 for Yes, 0 for No)
            outcome_value = 1.0 if 'yes' in winning_outcome.name.lower() else 0.0
            outcomes.append(outcome_value)
            
            # Use market attributes as proxy factors
            # (Real implementation would use FactorCalculator)
            factor_values['momentum'].append(float(market.volume_24h or 0))
            factor_values['liquidity'].append(float(market.liquidity or 0))
            factor_values['volume'].append(float(market.volume_total or 0))
        
        if len(outcomes) < 20:
            return {}
        
        # Calculate Spearman correlation (simplified IC)
        ics = {}
        for factor_name, values in factor_values.items():
            ic = self._calculate_spearman(values, outcomes)
            ics[factor_name] = ic
        
        logger.info("recent_ics_calculated", ics=ics, sample_size=len(outcomes))
        
        return ics
    
    def _calculate_spearman(self, x: list[float], y: list[float]) -> float:
        """
        Calculate Spearman rank correlation (simplified IC).
        
        Args:
            x: Factor values
            y: Outcome values
        
        Returns:
            Spearman correlation coefficient
        """
        if len(x) != len(y) or len(x) < 3:
            return 0.0
        
        n = len(x)
        
        # Rank the data
        def rank(data):
            sorted_data = sorted(enumerate(data), key=lambda item: item[1])
            ranks = [0] * len(data)
            for rank_val, (original_idx, _) in enumerate(sorted_data, 1):
                ranks[original_idx] = rank_val
            return ranks
        
        ranks_x = rank(x)
        ranks_y = rank(y)
        
        # Calculate Spearman correlation
        d_squared = sum((rx - ry) ** 2 for rx, ry in zip(ranks_x, ranks_y))
        
        rho = 1 - (6 * d_squared) / (n * (n**2 - 1))
        
        return rho
    
    def get_alert_status(self, drift: Dict[str, float]) -> Dict[str, str]:
        """
        Get alert status for each factor.
        
        Args:
            drift: Dictionary of factor drift percentages
        
        Returns:
            Dictionary of factor alert statuses
        """
        alerts = {}
        
        for factor, drift_pct in drift.items():
            if abs(drift_pct) > self.alert_threshold:
                if drift_pct < 0:
                    alerts[factor] = "DEGRADED"
                else:
                    alerts[factor] = "IMPROVED"
            else:
                alerts[factor] = "STABLE"
        
        return alerts
