"""
IC Monitoring Service - Track factor IC performance over time.

Monitors factor Information Coefficients and triggers alerts when they degrade.
Includes auto-retirement logic for factors that consistently underperform.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from pathlib import Path
import json

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OutcomeModel

logger = get_logger(__name__)

# Optional import for backtest integration
try:
    from polytrader.backtest.factor_ic_analyzer import FactorICAnalyzer
    BACKTEST_AVAILABLE = True
except ImportError:
    BACKTEST_AVAILABLE = False
    FactorICAnalyzer = None


@dataclass
class FactorRetirementStatus:
    """Tracks a factor's retirement status and history."""
    factor_name: str
    consecutive_low_ic_weeks: int = 0
    last_checked: Optional[datetime] = None
    ic_history: List[float] = field(default_factory=list)
    retired: bool = False
    retirement_date: Optional[datetime] = None
    retirement_reason: Optional[str] = None
    original_weight: float = 0.0  # Weight before retirement


class ICMonitor:
    """
    Monitor factor IC performance and trigger weight adjustments.
    
    Includes auto-retirement logic:
    - Tracks consecutive weeks with IC < retirement_threshold
    - After retirement_weeks consecutive low IC weeks, factor is retired
    - Retired factors have weight set to 0
    - Retirement decisions are logged and can be reversed
    """
    
    # Auto-retirement configuration
    RETIREMENT_IC_THRESHOLD = 0.05  # IC below this is considered "dead"
    RETIREMENT_WEEKS = 3  # Consecutive weeks before retirement
    IC_HISTORY_LIMIT = 12  # Keep 12 weeks of IC history
    RETIREMENT_STATE_FILE = "logs/factor_retirement_state.json"
    
    def __init__(
        self,
        session: AsyncSession,
        alert_threshold: float = 0.20,
        use_backtest_tools: bool = True,
        enable_auto_retirement: bool = True,
        retirement_ic_threshold: float = 0.05,
        retirement_weeks: int = 3
    ):
        """
        Initialize IC Monitor.
        
        Args:
            session: Database session
            alert_threshold: Alert if IC drops by this fraction (0.20 = 20%)
            use_backtest_tools: If True, use FactorICAnalyzer for accurate IC calculation
            enable_auto_retirement: If True, automatically retire factors with low IC
            retirement_ic_threshold: IC threshold below which factor is considered dead
            retirement_weeks: Consecutive weeks of low IC before retirement
        """
        self.session = session
        self.alert_threshold = alert_threshold
        self.use_backtest_tools = use_backtest_tools and BACKTEST_AVAILABLE
        self.enable_auto_retirement = enable_auto_retirement
        self.retirement_ic_threshold = retirement_ic_threshold
        self.retirement_weeks = retirement_weeks
        
        # Initialize backtest analyzer if available
        if self.use_backtest_tools:
            self.ic_analyzer = FactorICAnalyzer(session)
            logger.info("ic_monitor_using_backtest_tools")
        else:
            self.ic_analyzer = None
            if use_backtest_tools:
                logger.warning("backtest_tools_not_available_falling_back_to_simple")
        
        # Baseline ICs from 910-market validation (Jan 2026)
        # smart_money and whale_activity re-enabled with conservative weights;
        # baseline IC set to 0.0 (unknown) so any positive signal is tracked
        self.baseline_ics = {
            'momentum_factor': 0.491,
            'liquidity_factor': -0.170,
            'volume_factor': 0.113,
            'smart_money_factor': 0.0,
            'whale_activity_factor': 0.0,
            'time_to_close_factor': 0.0,
            'market_age_factor': 0.0,
        }
        
        # Retirement tracking
        self.retirement_status: Dict[str, FactorRetirementStatus] = {}
        self._load_retirement_state()
        
        logger.info(
            "ic_monitor_initialized",
            alert_threshold=alert_threshold,
            use_backtest_tools=self.use_backtest_tools,
            enable_auto_retirement=enable_auto_retirement,
            retirement_ic_threshold=retirement_ic_threshold,
            retirement_weeks=retirement_weeks,
            baseline_ics=self.baseline_ics
        )
    
    def _load_retirement_state(self) -> None:
        """Load retirement state from file."""
        state_file = Path(self.RETIREMENT_STATE_FILE)
        if state_file.exists():
            try:
                with open(state_file, "r") as f:
                    state = json.load(f)
                
                for factor_name, data in state.items():
                    self.retirement_status[factor_name] = FactorRetirementStatus(
                        factor_name=factor_name,
                        consecutive_low_ic_weeks=data.get("consecutive_low_ic_weeks", 0),
                        last_checked=datetime.fromisoformat(data["last_checked"]) if data.get("last_checked") else None,
                        ic_history=data.get("ic_history", []),
                        retired=data.get("retired", False),
                        retirement_date=datetime.fromisoformat(data["retirement_date"]) if data.get("retirement_date") else None,
                        retirement_reason=data.get("retirement_reason"),
                        original_weight=data.get("original_weight", 0.0),
                    )
                
                logger.info("retirement_state_loaded", factors=len(self.retirement_status))
            except Exception as e:
                logger.warning("retirement_state_load_failed", error=str(e))
    
    def _save_retirement_state(self) -> None:
        """Save retirement state to file."""
        state_file = Path(self.RETIREMENT_STATE_FILE)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        
        try:
            state = {}
            for factor_name, status in self.retirement_status.items():
                state[factor_name] = {
                    "consecutive_low_ic_weeks": status.consecutive_low_ic_weeks,
                    "last_checked": status.last_checked.isoformat() if status.last_checked else None,
                    "ic_history": status.ic_history[-self.IC_HISTORY_LIMIT:],
                    "retired": status.retired,
                    "retirement_date": status.retirement_date.isoformat() if status.retirement_date else None,
                    "retirement_reason": status.retirement_reason,
                    "original_weight": status.original_weight,
                }
            
            with open(state_file, "w") as f:
                json.dump(state, f, indent=2)
            
            logger.debug("retirement_state_saved")
        except Exception as e:
            logger.error("retirement_state_save_failed", error=str(e))
    
    async def check_auto_retirement(
        self,
        factor_name: str,
        current_ic: float,
        current_weight: float = 0.0
    ) -> Optional[FactorRetirementStatus]:
        """
        Check if a factor should be auto-retired based on IC history.
        
        Args:
            factor_name: Name of the factor
            current_ic: Current IC value
            current_weight: Current weight in the factor model
        
        Returns:
            FactorRetirementStatus if factor should be retired, None otherwise
        """
        if not self.enable_auto_retirement:
            return None
        
        # Get or create retirement status
        if factor_name not in self.retirement_status:
            self.retirement_status[factor_name] = FactorRetirementStatus(
                factor_name=factor_name,
                original_weight=current_weight
            )
        
        status = self.retirement_status[factor_name]
        
        # Skip if already retired
        if status.retired:
            logger.debug("factor_already_retired", factor=factor_name)
            return status
        
        # Update IC history
        status.ic_history.append(current_ic)
        status.ic_history = status.ic_history[-self.IC_HISTORY_LIMIT:]
        status.last_checked = datetime.now(timezone.utc)
        
        # Check if IC is below threshold (use absolute value for factors that can be negative)
        is_low_ic = abs(current_ic) < self.retirement_ic_threshold
        
        if is_low_ic:
            status.consecutive_low_ic_weeks += 1
            logger.warning(
                "factor_low_ic_detected",
                factor=factor_name,
                ic=current_ic,
                consecutive_weeks=status.consecutive_low_ic_weeks,
                threshold=self.retirement_ic_threshold,
                weeks_to_retirement=max(0, self.retirement_weeks - status.consecutive_low_ic_weeks)
            )
            
            # Check if factor should be retired
            if status.consecutive_low_ic_weeks >= self.retirement_weeks:
                status.retired = True
                status.retirement_date = datetime.now(timezone.utc)
                status.retirement_reason = (
                    f"IC ({current_ic:.4f}) below threshold ({self.retirement_ic_threshold}) "
                    f"for {status.consecutive_low_ic_weeks} consecutive weeks"
                )
                status.original_weight = current_weight
                
                logger.warning(
                    "factor_auto_retired",
                    factor=factor_name,
                    ic=current_ic,
                    reason=status.retirement_reason,
                    ic_history=status.ic_history[-6:],
                    original_weight=current_weight
                )
                
                self._save_retirement_state()
                return status
        else:
            # Reset consecutive counter if IC recovers
            if status.consecutive_low_ic_weeks > 0:
                logger.info(
                    "factor_ic_recovered",
                    factor=factor_name,
                    ic=current_ic,
                    previous_consecutive_weeks=status.consecutive_low_ic_weeks
                )
            status.consecutive_low_ic_weeks = 0
        
        self._save_retirement_state()
        return None
    
    def reinstate_factor(self, factor_name: str) -> bool:
        """
        Reinstate a retired factor.
        
        Args:
            factor_name: Name of the factor to reinstate
        
        Returns:
            True if factor was reinstated, False otherwise
        """
        if factor_name not in self.retirement_status:
            logger.warning("factor_not_found_for_reinstatement", factor=factor_name)
            return False
        
        status = self.retirement_status[factor_name]
        
        if not status.retired:
            logger.info("factor_not_retired", factor=factor_name)
            return False
        
        status.retired = False
        status.retirement_date = None
        status.retirement_reason = None
        status.consecutive_low_ic_weeks = 0
        
        logger.info(
            "factor_reinstated",
            factor=factor_name,
            original_weight=status.original_weight,
            ic_history=status.ic_history[-6:]
        )
        
        self._save_retirement_state()
        return True
    
    def get_retired_factors(self) -> List[str]:
        """Get list of all retired factors."""
        return [
            name for name, status in self.retirement_status.items()
            if status.retired
        ]
    
    def get_retirement_report(self) -> Dict:
        """
        Generate a report of all factor retirement statuses.
        
        Returns:
            Dictionary with retirement report data
        """
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_factors_tracked": len(self.retirement_status),
            "retired_factors": [],
            "at_risk_factors": [],  # Factors with consecutive low IC weeks
            "healthy_factors": [],
        }
        
        for name, status in self.retirement_status.items():
            factor_data = {
                "factor": name,
                "consecutive_low_ic_weeks": status.consecutive_low_ic_weeks,
                "last_checked": status.last_checked.isoformat() if status.last_checked else None,
                "recent_ic_history": status.ic_history[-6:],
            }
            
            if status.retired:
                factor_data["retirement_date"] = status.retirement_date.isoformat() if status.retirement_date else None
                factor_data["retirement_reason"] = status.retirement_reason
                factor_data["original_weight"] = status.original_weight
                report["retired_factors"].append(factor_data)
            elif status.consecutive_low_ic_weeks > 0:
                factor_data["weeks_to_retirement"] = self.retirement_weeks - status.consecutive_low_ic_weeks
                report["at_risk_factors"].append(factor_data)
            else:
                report["healthy_factors"].append(factor_data)
        
        return report
    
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
        # Use backtest tools if available for accurate IC calculation
        if self.use_backtest_tools and self.ic_analyzer:
            return await self._calculate_recent_ics_with_backtest_tools(lookback_days)
        
        # Fallback to simplified calculation
        from sqlalchemy import select
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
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
        factor_values = {'momentum_factor': [], 'liquidity_factor': [], 'volume_factor': []}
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
            factor_values['momentum_factor'].append(float(market.volume_24h or 0))
            factor_values['liquidity_factor'].append(float(market.liquidity or 0))
            factor_values['volume_factor'].append(float(market.volume_total or 0))
        
        if len(outcomes) < 20:
            return {}
        
        # Calculate Spearman correlation (simplified IC)
        ics = {}
        for factor_name, values in factor_values.items():
            ic = self._calculate_spearman(values, outcomes)
            ics[factor_name] = ic
        
        logger.info("recent_ics_calculated", ics=ics, sample_size=len(outcomes))
        
        return ics
    
    async def _calculate_recent_ics_with_backtest_tools(self, lookback_days: int) -> Dict[str, float]:
        """
        Calculate ICs using FactorICAnalyzer for accurate results.
        
        Args:
            lookback_days: Number of days to look back
        
        Returns:
            Dictionary of factor ICs
        """
        logger.info("calculating_ics_with_backtest_tools", lookback_days=lookback_days)
        
        # Calculate IC for key factors (including newly re-enabled factors)
        factors_to_check = [
            'momentum_factor', 'liquidity_factor', 'volume_factor',
            'smart_money_factor', 'whale_activity_factor', 'time_to_close_factor',
            'market_age_factor',
        ]
        ics = {}
        
        try:
            # Use FactorICAnalyzer to calculate ICs
            ic_report = await self.ic_analyzer.calculate_factor_ic(
                factors=factors_to_check,
                lookforward_period="to_resolution",
                min_markets=20,
                reference_date=datetime.now(timezone.utc) - timedelta(days=lookback_days)
            )
            
            # Extract ICs from report
            for result in ic_report.factor_rankings:
                ics[result.factor] = result.ic
            
            logger.info("ics_calculated_with_backtest_tools", ics=ics, sample_size=ic_report.total_markets)
        except Exception as e:
            logger.error("backtest_ic_calculation_failed", error=str(e), exc_info=True)
            # Rollback to clear invalid transaction state so the session remains usable
            try:
                await self.session.rollback()
            except Exception:
                pass
            # Fallback to empty dict
            ics = {}
        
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
