"""
Signal validator for unified signals system.

Validates signal sources using historical performance (leverages ICCalculator).
"""

from __future__ import annotations

from typing import Dict, Optional

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from polytrader.signals.polymarket.unified_signals import SignalSourceMetrics
from polytrader.data.storage import Database

# Type checking imports
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.analytics.ic_calculator import ICCalculator

logger = get_logger(__name__)


class SignalValidator:
    """Validate signal sources using historical performance.
    
    DESIGN PRINCIPLES:
    - Leverages existing ICCalculator (no duplication)
    - Requires 30+ days of data before trusting results
    - Conservative: marks sources as "unvalidated" initially
    """
    
    def __init__(
        self,
        ic_calculator: "ICCalculator",
        database: Database,
    ):
        """Initialize signal validator.
        
        Args:
            ic_calculator: Existing ICCalculator instance.
            database: Database instance.
        """
        self.ic_calculator = ic_calculator
        self.database = database
        self.logger = get_logger(__name__)
    
    async def validate_signal_sources(
        self,
        lookback_days: int = 90,
    ) -> Dict[str, SignalSourceMetrics]:
        """Calculate historical performance of each signal source.
        
        Uses existing ICCalculator to measure signal source performance.
        
        Args:
            lookback_days: Lookback period in days.
            
        Returns:
            Dictionary of source_id → SignalSourceMetrics.
        """
        self.logger.info(
            "validating_signal_sources",
            lookback_days=lookback_days,
        )
        
        metrics = {}
        
        for source_id in SignalRegistry.list_all_sources():
            try:
                # Treat each signal source as a "strategy" for IC calculation
                # This is a simplified approach - in production, would track
                # signal outcomes separately
                ic_result = self.ic_calculator.calculate_ic_for_strategy(
                    strategy_name=source_id,
                    lookback_days=lookback_days,
                )
                
                if ic_result:
                    metrics[source_id] = SignalSourceMetrics(
                        source_id=source_id,
                        ic_score=ic_result.get("ic_score", 0.0),
                        win_rate=ic_result.get("win_rate", 0.0),
                        sharpe_ratio=ic_result.get("sharpe_ratio", 0.0),
                        sample_size=ic_result.get("sample_size", 0),
                        is_validated=ic_result.get("sample_size", 0) >= 30,
                    )
                else:
                    # Mark as unvalidated
                    metrics[source_id] = SignalSourceMetrics(
                        source_id=source_id,
                        is_validated=False,
                    )
            
            except Exception as e:
                self.logger.warning(
                    "signal_source_validation_failed",
                    source=source_id,
                    error=str(e),
                )
                # Mark as unvalidated on error
                metrics[source_id] = SignalSourceMetrics(
                    source_id=source_id,
                    is_validated=False,
                )
        
        # Update registry reliability scores
        for source_id, metric in metrics.items():
            if metric.is_validated and metric.ic_score > 0:
                # Update reliability based on IC score
                # IC of 0.1 = 0.6 reliability, IC of 0.2 = 0.8 reliability
                reliability = min(1.0, 0.5 + metric.ic_score * 2.0)
                SignalRegistry.update_reliability(source_id, reliability)
        
        self.logger.info(
            "signal_sources_validated",
            total=len(metrics),
            validated=sum(1 for m in metrics.values() if m.is_validated),
        )
        
        return metrics
