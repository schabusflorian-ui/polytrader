"""
Factor Dashboard Data Generator.

Generates JSON data for factor monitoring dashboards, including:
- Factor IC status (current, historical, trend)
- Factor health indicators
- Retirement status
- Alerts and recommendations
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
import json

from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FactorStatus:
    """Status of a single factor."""
    name: str
    ic: float
    ic_7d: Optional[float] = None  # Rolling 7-day IC
    ic_30d: Optional[float] = None  # Rolling 30-day IC
    ic_trend: str = "stable"  # "improving", "degrading", "stable"
    status: str = "healthy"  # "healthy", "warning", "critical", "retired"
    last_updated: Optional[str] = None
    sample_size: int = 0
    p_value: Optional[float] = None
    significant: bool = False
    
    # Retirement tracking
    retired: bool = False
    consecutive_low_weeks: int = 0
    weeks_to_retirement: Optional[int] = None


@dataclass
class FactorAlert:
    """Alert for factor issues."""
    factor: str
    level: str  # "info", "warning", "critical"
    message: str
    timestamp: str
    action_required: bool = False


@dataclass
class DashboardData:
    """Complete dashboard data structure."""
    generated_at: str
    total_factors: int
    healthy_factors: int
    warning_factors: int
    critical_factors: int
    retired_factors: int
    factors: List[FactorStatus]
    alerts: List[FactorAlert]
    recommendations: List[str]
    data_quality: Dict[str, any]


class FactorDashboard:
    """
    Generate factor monitoring dashboard data.
    
    Provides real-time factor health status for dashboards and monitoring systems.
    """
    
    # Status thresholds
    IC_WARNING_THRESHOLD = 0.05  # IC below this = warning
    IC_CRITICAL_THRESHOLD = 0.02  # IC below this = critical
    TREND_THRESHOLD = 0.1  # 10% change = trend
    
    def __init__(
        self,
        session: AsyncSession,
        output_dir: Optional[Path] = None
    ):
        """
        Initialize Factor Dashboard.
        
        Args:
            session: Database session
            output_dir: Directory for dashboard JSON output
        """
        self.session = session
        self.output_dir = output_dir or Path("reports/dashboard")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        # Try to import IC analyzer for live data
        try:
            from polytrader.backtest.factor_ic_analyzer import FactorICAnalyzer
            self.ic_analyzer = FactorICAnalyzer(session)
            self.ic_analyzer_available = True
        except ImportError:
            self.ic_analyzer = None
            self.ic_analyzer_available = False
            logger.warning("ic_analyzer_not_available_using_cached_data")
        
        # Try to import IC monitor for retirement data
        try:
            from polytrader.analytics.factors.ic_monitor import ICMonitor
            self.ic_monitor = ICMonitor(session, enable_auto_retirement=False)
            self.ic_monitor_available = True
        except ImportError:
            self.ic_monitor = None
            self.ic_monitor_available = False
        
        logger.info(
            "factor_dashboard_initialized",
            output_dir=str(self.output_dir),
            ic_analyzer_available=self.ic_analyzer_available
        )
    
    async def generate_dashboard_data(
        self,
        factors: Optional[List[str]] = None,
        lookback_days: int = 30,
        include_historical: bool = True
    ) -> DashboardData:
        """
        Generate complete dashboard data.
        
        Args:
            factors: List of factors to include (default: all)
            lookback_days: Days for recent IC calculation
            include_historical: Include 7d/30d rolling ICs
        
        Returns:
            DashboardData with all factor statuses
        """
        logger.info(
            "generating_dashboard_data",
            lookback_days=lookback_days,
            include_historical=include_historical
        )
        
        now = datetime.now(timezone.utc)
        
        # Get factor ICs
        factor_statuses = []
        alerts = []
        recommendations = []
        
        if self.ic_analyzer_available:
            try:
                # Calculate current ICs
                ic_report = await self.ic_analyzer.calculate_factor_ic(
                    factors=factors,
                    lookforward_period="to_resolution",
                    min_markets=20,
                    reference_date=now
                )
                
                # Process each factor
                for result in ic_report.factor_rankings:
                    status = self._create_factor_status(result, now)
                    factor_statuses.append(status)
                    
                    # Check for alerts
                    factor_alerts = self._check_factor_alerts(status)
                    alerts.extend(factor_alerts)
                
                # Add retirement info if available
                if self.ic_monitor_available:
                    self._add_retirement_info(factor_statuses)
                
                # Generate recommendations
                recommendations = self._generate_recommendations(factor_statuses, alerts)
                
            except Exception as e:
                logger.error("dashboard_data_generation_failed", error=str(e))
                alerts.append(FactorAlert(
                    factor="system",
                    level="critical",
                    message=f"Failed to calculate factor ICs: {str(e)}",
                    timestamp=now.isoformat(),
                    action_required=True
                ))
        else:
            # Use cached/baseline data
            factor_statuses = self._get_baseline_statuses(now)
            alerts.append(FactorAlert(
                factor="system",
                level="warning",
                message="Using baseline IC data - live calculation unavailable",
                timestamp=now.isoformat(),
                action_required=False
            ))
        
        # Count factor statuses
        healthy = sum(1 for f in factor_statuses if f.status == "healthy")
        warning = sum(1 for f in factor_statuses if f.status == "warning")
        critical = sum(1 for f in factor_statuses if f.status == "critical")
        retired = sum(1 for f in factor_statuses if f.status == "retired")
        
        # Data quality info
        data_quality = {
            "live_calculation": self.ic_analyzer_available,
            "retirement_tracking": self.ic_monitor_available,
            "lookback_days": lookback_days,
            "sample_sizes": {f.name: f.sample_size for f in factor_statuses if f.sample_size > 0}
        }
        
        return DashboardData(
            generated_at=now.isoformat(),
            total_factors=len(factor_statuses),
            healthy_factors=healthy,
            warning_factors=warning,
            critical_factors=critical,
            retired_factors=retired,
            factors=factor_statuses,
            alerts=alerts,
            recommendations=recommendations,
            data_quality=data_quality
        )
    
    def _create_factor_status(self, result, now: datetime) -> FactorStatus:
        """Create FactorStatus from IC result."""
        # Determine status based on IC
        abs_ic = abs(result.ic)
        if abs_ic >= self.IC_WARNING_THRESHOLD:
            status = "healthy"
        elif abs_ic >= self.IC_CRITICAL_THRESHOLD:
            status = "warning"
        else:
            status = "critical"
        
        return FactorStatus(
            name=result.factor,
            ic=result.ic,
            status=status,
            last_updated=now.isoformat(),
            sample_size=result.sample_size,
            p_value=result.p_value,
            significant=result.significant,
            ic_trend="stable",  # Would need historical data to calculate
        )
    
    def _check_factor_alerts(self, status: FactorStatus) -> List[FactorAlert]:
        """Check for alerts based on factor status."""
        alerts = []
        now = datetime.now(timezone.utc).isoformat()
        
        if status.status == "critical":
            alerts.append(FactorAlert(
                factor=status.name,
                level="critical",
                message=f"Factor {status.name} has critical IC ({status.ic:.4f})",
                timestamp=now,
                action_required=True
            ))
        elif status.status == "warning":
            alerts.append(FactorAlert(
                factor=status.name,
                level="warning",
                message=f"Factor {status.name} has low IC ({status.ic:.4f})",
                timestamp=now,
                action_required=False
            ))
        
        if status.consecutive_low_weeks >= 2:
            alerts.append(FactorAlert(
                factor=status.name,
                level="warning",
                message=f"Factor {status.name} has {status.consecutive_low_weeks} consecutive weeks of low IC",
                timestamp=now,
                action_required=status.consecutive_low_weeks >= 3
            ))
        
        return alerts
    
    def _add_retirement_info(self, factor_statuses: List[FactorStatus]) -> None:
        """Add retirement info from IC monitor."""
        if not self.ic_monitor:
            return
        
        retired_factors = self.ic_monitor.get_retired_factors()
        retirement_report = self.ic_monitor.get_retirement_report()
        
        for status in factor_statuses:
            if status.name in retired_factors:
                status.retired = True
                status.status = "retired"
            
            # Check at-risk factors
            for at_risk in retirement_report.get("at_risk_factors", []):
                if at_risk["factor"] == status.name:
                    status.consecutive_low_weeks = at_risk["consecutive_low_ic_weeks"]
                    status.weeks_to_retirement = at_risk.get("weeks_to_retirement")
    
    def _generate_recommendations(
        self,
        factor_statuses: List[FactorStatus],
        alerts: List[FactorAlert]
    ) -> List[str]:
        """Generate actionable recommendations."""
        recommendations = []
        
        # Check for critical factors
        critical_factors = [f for f in factor_statuses if f.status == "critical"]
        if critical_factors:
            recommendations.append(
                f"URGENT: {len(critical_factors)} factors have critical IC. "
                f"Consider reducing weights or retiring: {', '.join(f.name for f in critical_factors)}"
            )
        
        # Check for factors at risk of retirement
        at_risk = [f for f in factor_statuses if f.consecutive_low_weeks >= 2 and not f.retired]
        if at_risk:
            recommendations.append(
                f"WATCH: {len(at_risk)} factors at risk of auto-retirement: "
                f"{', '.join(f'{f.name} ({f.weeks_to_retirement}w remaining)' for f in at_risk)}"
            )
        
        # Check for retired factors
        retired = [f for f in factor_statuses if f.retired]
        if retired:
            recommendations.append(
                f"INFO: {len(retired)} factors are retired. "
                f"Review periodically for potential reinstatement."
            )
        
        # Check data quality
        low_sample = [f for f in factor_statuses if 0 < f.sample_size < 50]
        if low_sample:
            recommendations.append(
                f"DATA: {len(low_sample)} factors have small sample sizes (<50 markets). "
                f"Consider collecting more data for robust IC estimates."
            )
        
        # Top performers
        top_factors = sorted(
            [f for f in factor_statuses if f.status == "healthy"],
            key=lambda x: abs(x.ic),
            reverse=True
        )[:3]
        if top_factors:
            recommendations.append(
                f"TOP PERFORMERS: {', '.join(f'{f.name} (IC={f.ic:.3f})' for f in top_factors)}"
            )
        
        return recommendations
    
    def _get_baseline_statuses(self, now: datetime) -> List[FactorStatus]:
        """Get baseline factor statuses when live calculation unavailable."""
        # Use baseline ICs from configuration
        baselines = {
            'momentum_factor': 0.491,
            'liquidity_factor': -0.170,
            'volume_factor': 0.113,
            'smart_money_factor': 0.0,
            'whale_activity_factor': 0.0,
            'time_to_close_factor': 0.0,
        }
        
        return [
            FactorStatus(
                name=name,
                ic=ic,
                status="healthy" if abs(ic) >= self.IC_WARNING_THRESHOLD else "warning",
                last_updated=now.isoformat(),
                sample_size=0,  # Unknown
            )
            for name, ic in baselines.items()
        ]
    
    async def save_dashboard_json(
        self,
        filename: str = "factor_dashboard.json"
    ) -> Path:
        """
        Generate and save dashboard data to JSON file.
        
        Args:
            filename: Output filename
        
        Returns:
            Path to saved file
        """
        data = await self.generate_dashboard_data()
        
        # Convert to dict (handle dataclasses)
        output = {
            "generated_at": data.generated_at,
            "total_factors": data.total_factors,
            "healthy_factors": data.healthy_factors,
            "warning_factors": data.warning_factors,
            "critical_factors": data.critical_factors,
            "retired_factors": data.retired_factors,
            "factors": [asdict(f) for f in data.factors],
            "alerts": [asdict(a) for a in data.alerts],
            "recommendations": data.recommendations,
            "data_quality": data.data_quality,
        }
        
        output_path = self.output_dir / filename
        with open(output_path, "w") as f:
            json.dump(output, f, indent=2)
        
        logger.info("dashboard_json_saved", path=str(output_path))
        
        return output_path
    
    async def get_factor_summary(self) -> Dict:
        """
        Get a quick summary of factor health.
        
        Returns:
            Dictionary with factor summary
        """
        data = await self.generate_dashboard_data()
        
        return {
            "status": "healthy" if data.critical_factors == 0 else "degraded",
            "total": data.total_factors,
            "healthy": data.healthy_factors,
            "warning": data.warning_factors,
            "critical": data.critical_factors,
            "retired": data.retired_factors,
            "alerts_count": len([a for a in data.alerts if a.action_required]),
            "generated_at": data.generated_at,
        }


async def generate_dashboard_json(output_path: Optional[Path] = None) -> Path:
    """
    Convenience function to generate dashboard JSON.
    
    Args:
        output_path: Optional output path
    
    Returns:
        Path to generated file
    """
    from polytrader.data.storage import get_database
    
    db = get_database()
    async with db.async_session() as session:
        dashboard = FactorDashboard(session, output_dir=output_path.parent if output_path else None)
        return await dashboard.save_dashboard_json(
            filename=output_path.name if output_path else "factor_dashboard.json"
        )
