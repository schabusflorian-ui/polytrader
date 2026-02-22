"""
IC Computation Service for Agent 12.

Runs periodic IC (Information Coefficient) calculations for all strategies,
enabling dynamic strategy selection and capital allocation.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Optional

from polytrader.analytics.ic_calculator import ICCalculator, SignalOutcomePair
from polytrader.core.logging import get_logger
from polytrader.data.storage import Database
from polytrader.data.storage.outcome_store import OutcomeStore
from polytrader.data.storage.repositories import SignalRepository

logger = get_logger(__name__)


class ICComputationService:
    """Service to compute IC metrics for all strategies."""
    
    def __init__(
        self,
        database: Database,
        ic_calculator: ICCalculator,
        outcome_store: OutcomeStore,
        signal_repository: Optional[SignalRepository] = None,
    ):
        """Initialize IC computation service.
        
        Args:
            database: Database connection.
            ic_calculator: IC calculator instance.
            outcome_store: Outcome store for retrieving trade outcomes.
            signal_repository: Signal repository for retrieving signals.
        """
        self.database = database
        self.ic_calc = ic_calculator
        self.outcome_store = outcome_store
        self.signal_repo = signal_repository or SignalRepository(database)
        self._last_run: Optional[datetime] = None
        self._computation_count = 0
    
    async def compute_all_strategy_ic(
        self,
        lookback_days: int = 90,
        min_samples: int = 80,
    ) -> dict[str, any]:
        """Run IC computation for all active strategies.
        
        This is the main entry point, typically called daily by scheduler.
        
        Args:
            lookback_days: Days of history to use.
            min_samples: Minimum signal-outcome pairs required.
        
        Returns:
            Dict with computation results and statistics.
        """
        logger.info(
            "ic_computation_started",
            lookback_days=lookback_days,
            min_samples=min_samples,
        )
        
        start_time = datetime.utcnow()
        strategies_computed = 0
        strategies_skipped = 0
        errors = 0
        
        try:
            # Get strategies with sufficient outcomes
            strategies = self.outcome_store.get_strategy_names(
                days=lookback_days,
                min_outcomes=min_samples,
            )
            
            if not strategies:
                logger.warning(
                    "no_strategies_with_sufficient_data",
                    min_samples=min_samples,
                    lookback_days=lookback_days,
                )
                return {
                    "status": "no_data",
                    "strategies_computed": 0,
                    "strategies_skipped": 0,
                }
            
            logger.info(
                "ic_computation_strategies_found",
                strategy_count=len(strategies),
            )
            
            # Compute IC for each strategy
            for strategy_name in strategies:
                try:
                    ic_analysis = await self._compute_strategy_ic(
                        strategy_name=strategy_name,
                        lookback_days=lookback_days,
                    )
                    
                    if ic_analysis is not None:
                        # Store IC metrics in database
                        await self._store_ic_metrics(strategy_name, ic_analysis)
                        strategies_computed += 1
                        
                        # Log warning if IC is low
                        if ic_analysis.ic < self.ic_calc.weak_ic_threshold:
                            logger.warning(
                                "low_ic_detected",
                                strategy=strategy_name,
                                ic=f"{ic_analysis.ic:.4f}",
                                p_value=f"{ic_analysis.ic_pvalue:.4f}",
                                sample_size=ic_analysis.n_samples,
                            )
                    else:
                        strategies_skipped += 1
                
                except Exception as e:
                    logger.error(
                        "strategy_ic_computation_failed",
                        strategy=strategy_name,
                        error=str(e),
                    )
                    errors += 1
            
            # Update last run time
            self._last_run = datetime.utcnow()
            self._computation_count += 1
            
            duration = (datetime.utcnow() - start_time).total_seconds()
            
            logger.info(
                "ic_computation_completed",
                strategies_computed=strategies_computed,
                strategies_skipped=strategies_skipped,
                errors=errors,
                duration_seconds=f"{duration:.1f}",
            )
            
            return {
                "status": "success",
                "strategies_computed": strategies_computed,
                "strategies_skipped": strategies_skipped,
                "errors": errors,
                "duration_seconds": duration,
                "timestamp": self._last_run,
            }
        
        except Exception as e:
            logger.error(
                "ic_computation_service_failed",
                error=str(e),
            )
            return {
                "status": "error",
                "error": str(e),
            }
    
    async def _compute_strategy_ic(
        self,
        strategy_name: str,
        lookback_days: int = 90,
    ) -> Optional[any]:
        """Compute IC for a single strategy.
        
        Args:
            strategy_name: Strategy name.
            lookback_days: Lookback days.
        
        Returns:
            ICAnalysis object or None if insufficient data.
        """
        try:
            # Get outcomes for strategy
            outcomes = self.outcome_store.get_by_strategy(
                strategy_name=strategy_name,
                days=lookback_days,
            )
            
            if not outcomes:
                logger.debug(
                    "no_outcomes_for_strategy",
                    strategy=strategy_name,
                )
                return None
            
            # Get corresponding signals
            # Note: This is a simplified version - you may need to implement
            # signal-outcome matching logic based on your signal storage
            signals = await self._get_signals_for_outcomes(outcomes)
            
            if len(signals) < self.ic_calc.min_samples:
                logger.debug(
                    "insufficient_signals",
                    strategy=strategy_name,
                    signal_count=len(signals),
                    min_required=self.ic_calc.min_samples,
                )
                return None
            
            # Calculate IC (ic_calc.calculate_ic internally matches signals to outcomes)
            ic_analysis = self.ic_calc.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=lookback_days,
            )
            
            logger.debug(
                "ic_calculated",
                strategy=strategy_name,
                ic=f"{ic_analysis.ic:.4f}",
                p_value=f"{ic_analysis.ic_pvalue:.4f}",
                samples=ic_analysis.n_samples,
            )
            
            return ic_analysis
        
        except Exception as e:
            logger.error(
                "strategy_ic_calculation_failed",
                strategy=strategy_name,
                error=str(e),
            )
            return None
    
    async def _get_signals_for_outcomes(self, outcomes: list) -> list:
        """Get signals corresponding to outcomes.
        
        Retrieves signals from SignalRepository matching each outcome's
        market_id and signal_timestamp.
        
        Args:
            outcomes: List of TradeOutcome objects.
        
        Returns:
            List of Signal objects matching the outcomes.
        """
        from datetime import timedelta
        from polytrader.core.models import Signal
        from polytrader.core.types import SignalDirection
        from polytrader.data.storage.repositories.signal_repository import SignalRepository
        
        signals = []
        
        # Group outcomes by market_id to reduce database queries
        outcomes_by_market: dict[str, list] = {}
        for outcome in outcomes:
            if outcome.market_id not in outcomes_by_market:
                outcomes_by_market[outcome.market_id] = []
            outcomes_by_market[outcome.market_id].append(outcome)
        
        try:
            with self.database.session() as session:
                signal_repo = SignalRepository(session)

                # Query per-outcome to enable signal cache (requires market_id + outcome_id)
                for market_id, market_outcomes in outcomes_by_market.items():
                    for outcome in market_outcomes:
                        if not outcome.signal_timestamp:
                            continue

                        # Calculate time range for this specific outcome
                        min_time = outcome.signal_timestamp - timedelta(hours=1)  # Buffer for matching

                        # Fetch signals for this specific outcome (enables cache)
                        # Cache requires market_id + outcome_id, so querying per-outcome
                        signal_models = signal_repo.get_recent(
                            market_id=outcome.market_id,
                            outcome_id=outcome.id,  # ✅ Now includes outcome_id for cache
                            since=min_time,
                            limit=100,  # Reduced limit since querying per-outcome
                        )

                        if not signal_models:
                            continue

                        # Find best matching signal by timestamp
                        sig_model = None

                        # Try exact match first (rounded to minute)
                        exact_match_time = outcome.signal_timestamp.replace(second=0, microsecond=0)
                        for sig in signal_models:
                            if sig.timestamp.replace(second=0, microsecond=0) == exact_match_time:
                                sig_model = sig
                                break

                        # If no exact match, find closest signal
                        if sig_model is None:
                            closest_sig = None
                            closest_diff = timedelta(hours=1)  # Max tolerance

                            for sig in signal_models:
                                diff = abs(sig.timestamp - outcome.signal_timestamp)
                                if diff < closest_diff:
                                    closest_diff = diff
                                    closest_sig = sig

                            sig_model = closest_sig

                        if sig_model:
                            # Convert to Signal object
                            try:
                                signal = Signal(
                                    market_id=sig_model.market_id,
                                    outcome_id=sig_model.outcome_id,
                                    direction=SignalDirection(sig_model.direction) if sig_model.direction else SignalDirection.LONG,
                                    strength=float(sig_model.strength) if sig_model.strength else 0.5,
                                    timestamp=sig_model.timestamp,
                                    source=sig_model.source or "unknown",
                                )
                                signals.append(signal)
                            except Exception as e:
                                logger.debug(
                                    "signal_conversion_failed",
                                    market_id=outcome.market_id,
                                    outcome_id=outcome.id,
                                    error=str(e),
                                )
            
            logger.info(
                "signals_retrieved_for_ic",
                outcome_count=len(outcomes),
                signal_count=len(signals),
                match_rate=f"{len(signals)/max(len(outcomes), 1)*100:.1f}%",
            )
            
        except Exception as e:
            logger.error(
                "signal_retrieval_failed",
                error=str(e),
                outcome_count=len(outcomes),
            )
        
        return signals
    
    def _pair_signals_outcomes(self, signals: list, outcomes: list) -> list[SignalOutcomePair]:
        """Pair signals with their corresponding outcomes.
        
        Args:
            signals: List of Signal objects.
            outcomes: List of TradeOutcome objects.
        
        Returns:
            List of SignalOutcomePair objects.
        """
        pairs = []
        
        # Create outcome lookup by (market_id, timestamp)
        outcome_map = {
            (o.market_id, o.signal_timestamp): o
            for o in outcomes
        }
        
        # Match signals to outcomes
        for signal in signals:
            key = (signal.market_id, signal.timestamp)
            if key in outcome_map:
                outcome = outcome_map[key]
                pairs.append(
                    SignalOutcomePair(
                        signal=signal,
                        outcome=outcome,
                    )
                )
        
        return pairs
    
    async def _store_ic_metrics(self, strategy_name: str, ic_analysis) -> None:
        """Store IC metrics in database.
        
        Args:
            strategy_name: Strategy name.
            ic_analysis: ICAnalysis object.
        """
        try:
            # Use timestamp from ICAnalysis or current time
            analysis_timestamp = getattr(ic_analysis, 'timestamp', None) or datetime.utcnow()

            query = """
                INSERT INTO strategy_ic_metrics (
                    strategy_name,
                    analysis_timestamp,
                    lookback_days,
                    ic,
                    ic_pvalue,
                    ic_pvalue_adjusted,
                    is_significant,
                    is_significant_adjusted,
                    mutual_info,
                    combined_score,
                    ic_std,
                    icir,
                    num_signals,
                    mean_return,
                    win_rate,
                    sharpe_ratio,
                    status
                ) VALUES (
                    %(strategy_name)s,
                    %(analysis_timestamp)s,
                    %(lookback_days)s,
                    %(ic)s,
                    %(ic_pvalue)s,
                    %(ic_pvalue_adjusted)s,
                    %(is_significant)s,
                    %(is_significant_adjusted)s,
                    %(mutual_info)s,
                    %(combined_score)s,
                    %(ic_std)s,
                    %(icir)s,
                    %(num_signals)s,
                    %(mean_return)s,
                    %(win_rate)s,
                    %(sharpe_ratio)s,
                    %(status)s
                )
                ON CONFLICT (strategy_name, analysis_timestamp, lookback_days)
                DO UPDATE SET
                    ic = EXCLUDED.ic,
                    ic_pvalue = EXCLUDED.ic_pvalue,
                    ic_pvalue_adjusted = EXCLUDED.ic_pvalue_adjusted,
                    is_significant = EXCLUDED.is_significant,
                    is_significant_adjusted = EXCLUDED.is_significant_adjusted,
                    mutual_info = EXCLUDED.mutual_info,
                    combined_score = EXCLUDED.combined_score,
                    ic_std = EXCLUDED.ic_std,
                    icir = EXCLUDED.icir,
                    num_signals = EXCLUDED.num_signals,
                    mean_return = EXCLUDED.mean_return,
                    win_rate = EXCLUDED.win_rate,
                    sharpe_ratio = EXCLUDED.sharpe_ratio,
                    status = EXCLUDED.status
            """

            params = {
                "strategy_name": strategy_name,
                "analysis_timestamp": analysis_timestamp,
                "lookback_days": getattr(ic_analysis, 'time_period_days', 90),
                "ic": ic_analysis.ic,
                "ic_pvalue": ic_analysis.ic_pvalue,
                "ic_pvalue_adjusted": getattr(ic_analysis, 'ic_pvalue_adjusted', None),
                "is_significant": ic_analysis.is_significant(),
                "is_significant_adjusted": getattr(ic_analysis, 'is_significant_adjusted', None),
                "mutual_info": getattr(ic_analysis, 'mutual_info', 0.0),
                "combined_score": getattr(ic_analysis, 'combined_score', 0.0),
                "ic_std": getattr(ic_analysis, 'ic_std', 0.0),
                "icir": getattr(ic_analysis, 'icir', 0.0),
                "num_signals": ic_analysis.num_signals,
                "mean_return": ic_analysis.mean_return,
                "win_rate": ic_analysis.win_rate,
                "sharpe_ratio": ic_analysis.sharpe_ratio,
                "status": ic_analysis.status,
            }
            
            self.database.execute(query, params)
            
            logger.debug(
                "ic_metrics_stored",
                strategy=strategy_name,
                ic=f"{ic_analysis.ic:.4f}",
            )
        
        except Exception as e:
            logger.error(
                "ic_metrics_store_failed",
                strategy=strategy_name,
                error=str(e),
            )
    
    def get_stats(self) -> dict:
        """Get service statistics.
        
        Returns:
            Dict with service stats.
        """
        return {
            "last_run": self._last_run,
            "computation_count": self._computation_count,
            "service_active": True,
        }


# Global instance
_ic_service: Optional[ICComputationService] = None


def initialize_ic_service(
    database: Database,
    ic_calculator: ICCalculator,
    outcome_store: OutcomeStore,
) -> ICComputationService:
    """Initialize global IC computation service.
    
    Args:
        database: Database connection.
        ic_calculator: IC calculator.
        outcome_store: Outcome store.
    
    Returns:
        Initialized IC service.
    """
    global _ic_service
    _ic_service = ICComputationService(
        database=database,
        ic_calculator=ic_calculator,
        outcome_store=outcome_store,
    )
    logger.info("ic_computation_service_initialized")
    return _ic_service


def get_ic_service() -> Optional[ICComputationService]:
    """Get global IC computation service.
    
    Returns:
        IC service or None if not initialized.
    """
    return _ic_service
