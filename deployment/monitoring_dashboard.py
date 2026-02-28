"""
Monitoring Dashboard for HRP Deployment.

Real-time metrics collection and visualization helpers.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Deque, Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class MetricSnapshot:
    """Snapshot of metrics at a point in time."""
    
    timestamp: datetime
    
    # Portfolio metrics
    total_equity: Optional[Decimal] = None
    n_positions: int = 0
    portfolio_variance: Optional[float] = None
    
    # Category exposure
    category_exposure: dict[str, float] = None
    
    # HRP metrics
    hrp_optimization_duration_ms: Optional[float] = None
    hrp_max_weight: Optional[float] = None
    hrp_min_weight: Optional[float] = None
    
    # Performance
    daily_return: Optional[float] = None
    cumulative_return: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    max_drawdown: Optional[float] = None
    
    # Activity
    n_trades_today: int = 0
    n_rebalances_today: int = 0
    
    def __post_init__(self):
        """Initialize nested dicts."""
        if self.category_exposure is None:
            self.category_exposure = {}


class MonitoringDashboard:
    """
    Real-time monitoring dashboard for HRP deployment.
    
    Collects metrics and provides insights.
    """
    
    def __init__(
        self,
        max_history_days: int = 30,
        output_file: str = "deployment/metrics.jsonl",
    ):
        """Initialize monitoring dashboard.
        
        Args:
            max_history_days: Days of history to keep in memory.
            output_file: File to persist metrics.
        """
        self.max_history_days = max_history_days
        self.output_file = output_file
        
        # Metrics history (in memory)
        self.snapshots: Deque[MetricSnapshot] = deque(maxlen=max_history_days * 24)
        
        # Real-time counters
        self.trades_today = 0
        self.rebalances_today = 0
        self.last_reset = datetime.now(timezone.utc).date()
        
        # Alerts
        self.alerts: list[dict] = []
    
    def record_snapshot(
        self,
        equity: Optional[Decimal] = None,
        positions: Optional[list] = None,
        allocation = None,
    ):
        """Record a metric snapshot.
        
        Args:
            equity: Current account equity.
            positions: Current positions.
            allocation: Current portfolio allocation.
        """
        # Reset daily counters if new day
        current_date = datetime.now(timezone.utc).date()
        if current_date > self.last_reset:
            self.trades_today = 0
            self.rebalances_today = 0
            self.last_reset = current_date
        
        # Build snapshot
        snapshot = MetricSnapshot(
            timestamp=datetime.now(timezone.utc),
            total_equity=equity,
            n_positions=len(positions) if positions else 0,
            n_trades_today=self.trades_today,
            n_rebalances_today=self.rebalances_today,
        )
        
        # Extract from allocation
        if allocation:
            snapshot.portfolio_variance = allocation.portfolio_variance
            
            # Category exposure
            category_sizes = defaultdict(float)
            total_size = 0.0
            
            for pos in allocation.positions:
                cat = getattr(pos, 'category', 'unknown')
                size = float(pos.size)
                category_sizes[cat] += size
                total_size += size
            
            if total_size > 0:
                snapshot.category_exposure = {
                    cat: size / total_size
                    for cat, size in category_sizes.items()
                }
            
            # HRP weights
            weights = [float(p.hrp_weight) for p in allocation.positions if hasattr(p, 'hrp_weight')]
            if weights:
                snapshot.hrp_max_weight = max(weights)
                snapshot.hrp_min_weight = min(weights)
        
        # Store snapshot
        self.snapshots.append(snapshot)
        
        # Persist to file
        self._save_snapshot(snapshot)
        
        # Check alerts
        self._check_alerts(snapshot)
        
        logger.info(
            "monitoring_snapshot",
            equity=float(equity) if equity else None,
            n_positions=snapshot.n_positions,
            variance=snapshot.portfolio_variance,
        )
    
    def record_trade(self):
        """Record a trade execution."""
        self.trades_today += 1
    
    def record_rebalance(self):
        """Record a portfolio rebalance."""
        self.rebalances_today += 1
    
    def _save_snapshot(self, snapshot: MetricSnapshot):
        """Persist snapshot to file."""
        # Convert to dict
        data = asdict(snapshot)
        data['timestamp'] = snapshot.timestamp.isoformat()
        
        # Convert Decimals
        if data['total_equity']:
            data['total_equity'] = float(data['total_equity'])
        
        # Append to file
        with open(self.output_file, 'a') as f:
            f.write(json.dumps(data) + '\n')
    
    def _check_alerts(self, snapshot: MetricSnapshot):
        """Check for alert conditions."""
        alerts = []
        
        # Category exposure violations
        for cat, exposure in snapshot.category_exposure.items():
            # Hardcoded limits (should come from config)
            limits = {
                'politics': 0.40,
                'crypto': 0.35,
                'sports': 0.30,
            }
            
            limit = limits.get(cat, 1.0)
            if exposure > limit:
                alerts.append({
                    'timestamp': snapshot.timestamp.isoformat(),
                    'severity': 'HIGH',
                    'type': 'category_violation',
                    'category': cat,
                    'exposure': exposure,
                    'limit': limit,
                    'message': f"Category {cat} exposure {exposure:.1%} exceeds limit {limit:.1%}",
                })
        
        # High max weight
        if snapshot.hrp_max_weight and snapshot.hrp_max_weight > 0.35:
            alerts.append({
                'timestamp': snapshot.timestamp.isoformat(),
                'severity': 'MEDIUM',
                'type': 'high_concentration',
                'max_weight': snapshot.hrp_max_weight,
                'message': f"Max position weight {snapshot.hrp_max_weight:.1%} exceeds 35%",
            })
        
        # Excessive rebalancing
        if snapshot.n_rebalances_today > 2:
            alerts.append({
                'timestamp': snapshot.timestamp.isoformat(),
                'severity': 'LOW',
                'type': 'excessive_rebalancing',
                'n_rebalances': snapshot.n_rebalances_today,
                'message': f"Rebalanced {snapshot.n_rebalances_today} times today (> 2)",
            })
        
        # Log and store alerts
        for alert in alerts:
            logger.warning("monitoring_alert", **alert)
            self.alerts.append(alert)
    
    def get_current_metrics(self) -> dict:
        """Get current metrics snapshot.
        
        Returns:
            Dictionary of current metrics.
        """
        if not self.snapshots:
            return {}
        
        latest = self.snapshots[-1]
        
        return {
            'timestamp': latest.timestamp.isoformat(),
            'equity': float(latest.total_equity) if latest.total_equity else None,
            'n_positions': latest.n_positions,
            'portfolio_variance': latest.portfolio_variance,
            'category_exposure': latest.category_exposure,
            'max_weight': latest.hrp_max_weight,
            'trades_today': latest.n_trades_today,
            'rebalances_today': latest.n_rebalances_today,
        }
    
    def get_historical_metrics(self, hours: int = 24) -> dict:
        """Get historical metrics over time window.
        
        Args:
            hours: Hours of history to return.
        
        Returns:
            Dictionary of time series data.
        """
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        recent = [s for s in self.snapshots if s.timestamp > cutoff]
        
        if not recent:
            return {}
        
        # Extract time series
        timestamps = [s.timestamp.isoformat() for s in recent]
        equities = [float(s.total_equity) if s.total_equity else None for s in recent]
        variances = [s.portfolio_variance for s in recent]
        max_weights = [s.hrp_max_weight for s in recent]
        
        # Category exposure over time
        categories = set()
        for s in recent:
            categories.update(s.category_exposure.keys())
        
        category_series = {
            cat: [s.category_exposure.get(cat, 0.0) for s in recent]
            for cat in categories
        }
        
        return {
            'timestamps': timestamps,
            'equity': equities,
            'portfolio_variance': variances,
            'max_weight': max_weights,
            'category_exposure': category_series,
        }
    
    def get_alerts(self, hours: Optional[int] = None) -> list[dict]:
        """Get recent alerts.
        
        Args:
            hours: Hours of history (None for all).
        
        Returns:
            List of alerts.
        """
        if hours is None:
            return self.alerts
        
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        return [
            alert for alert in self.alerts
            if datetime.fromisoformat(alert['timestamp']) > cutoff
        ]
    
    def print_dashboard(self):
        """Print dashboard to console."""
        current = self.get_current_metrics()
        recent_alerts = self.get_alerts(hours=24)
        
        print("\n" + "="*70)
        print("HRP MONITORING DASHBOARD")
        print("="*70)
        
        print(f"\n📊 Current Status")
        print(f"  Time:       {current.get('timestamp', 'N/A')}")
        if current.get('equity'):
            print(f"  Equity:     ${current['equity']:,.2f}")
        print(f"  Positions:  {current.get('n_positions', 0)}")
        if current.get('portfolio_variance'):
            print(f"  Variance:   {current['portfolio_variance']:.4f}")
        
        print(f"\n🏷️  Category Exposure")
        for cat, exp in sorted(current.get('category_exposure', {}).items()):
            print(f"  {cat:15s}  {exp:.1%}")
        
        print(f"\n📈 Activity Today")
        print(f"  Trades:      {current.get('trades_today', 0)}")
        print(f"  Rebalances:  {current.get('rebalances_today', 0)}")
        
        if recent_alerts:
            print(f"\n⚠️  Alerts (Last 24h): {len(recent_alerts)}")
            for alert in recent_alerts[-5:]:  # Show last 5
                print(f"  [{alert['severity']}] {alert['message']}")
        else:
            print(f"\n✅ No alerts in last 24h")
        
        print("="*70 + "\n")


# Global instance
dashboard = MonitoringDashboard()


# Example usage
def example_monitoring():
    """Example monitoring usage."""
    from decimal import Decimal
    
    # Initialize dashboard
    dash = MonitoringDashboard()
    
    # Simulate recording metrics
    for i in range(5):
        # Simulate some positions
        class MockPosition:
            def __init__(self, size, category):
                self.size = Decimal(str(size))
                self.category = category
                self.hrp_weight = size / 1000.0
        
        positions = [
            MockPosition(300, 'politics'),
            MockPosition(200, 'crypto'),
            MockPosition(150, 'sports'),
        ]
        
        class MockAllocation:
            def __init__(self, positions):
                self.positions = positions
                self.portfolio_variance = 0.04
        
        allocation = MockAllocation(positions)
        
        # Record snapshot
        dash.record_snapshot(
            equity=Decimal("10500"),
            positions=positions,
            allocation=allocation,
        )
        
        # Record some activity
        if i == 2:
            dash.record_trade()
            dash.record_rebalance()
    
    # Print dashboard
    dash.print_dashboard()


if __name__ == "__main__":
    example_monitoring()
