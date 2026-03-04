"""
Time Decay Mixin for Trading Strategies

This mixin provides timing optimization for any strategy by leveraging Agent 08's
TimeDecayAnalyzer. Strategies can inherit this mixin to automatically:
- Check if timing is optimal for entry
- Adjust signal confidence based on time-to-expiry
- Determine optimal exit windows
- Skip trades that are too early or too late

Usage:
    class MyStrategy(BaseStrategy, TimeDecayMixin):
        def __init__(self, use_timing_optimization: bool = True, **kwargs):
            super().__init__(**kwargs)
            self.use_timing_optimization = use_timing_optimization
            if use_timing_optimization:
                self.initialize_timing_optimizer()
        
        def analyze(self, market_data: MarketData) -> Optional[StrategyResult]:
            # Check timing first
            if self.use_timing_optimization:
                if not self.should_enter_now(market_data):
                    return None  # Wait for better timing
            
            # Calculate your signal
            signal = self._calculate_signal(market_data)
            
            # Adjust confidence by timing quality
            if self.use_timing_optimization:
                signal.confidence = self.adjust_signal_confidence_by_timing(
                    signal.confidence,
                    market_data
                )
            
            return StrategyResult(signals=[signal])

Author: Agent Competition Infrastructure
Date: 2026-01-17
"""

from datetime import datetime, timedelta, timezone
from typing import Optional
import logging

from polytrader.signals.polymarket.time_decay_analyzer import (
    TimeDecayAnalyzer,
    TimingDecision,
)
from polytrader.signals.polymarket.signal_engine import MarketData


logger = logging.getLogger(__name__)


class TimeDecayMixin:
    """
    Mixin that provides timing optimization capabilities to any strategy.
    
    This mixin uses Agent 08's TimeDecayAnalyzer to optimize entry/exit timing
    based on price convergence patterns and time-to-expiry dynamics.
    
    Attributes:
        timing_analyzer: TimeDecayAnalyzer instance for timing analysis
        min_hours_before_expiry: Minimum hours before expiry to enter (default: 1)
        max_hours_before_expiry: Maximum hours before expiry to enter (default: 720/30 days)
        timing_confidence_multiplier: How much timing affects confidence (default: 1.2)
        skip_late_entries: Whether to skip entries in late phase (default: True)
        skip_early_entries: Whether to skip entries in very early phase (default: False)
    """
    
    def initialize_timing_optimizer(
        self,
        min_hours_before_expiry: float = 1.0,
        max_hours_before_expiry: float = 720.0,  # 30 days
        timing_confidence_multiplier: float = 1.2,
        skip_late_entries: bool = True,
        skip_early_entries: bool = False,
    ):
        """
        Initialize the timing optimization components.
        
        Args:
            min_hours_before_expiry: Don't enter if < this many hours to expiry
            max_hours_before_expiry: Don't enter if > this many hours to expiry
            timing_confidence_multiplier: Boost confidence in optimal windows
            skip_late_entries: Skip if TOO_LATE signal
            skip_early_entries: Skip if outside optimal window entirely
        """
        self.timing_analyzer = TimeDecayAnalyzer()
        self.min_hours_before_expiry = min_hours_before_expiry
        self.max_hours_before_expiry = max_hours_before_expiry
        self.timing_confidence_multiplier = timing_confidence_multiplier
        self.skip_late_entries = skip_late_entries
        self.skip_early_entries = skip_early_entries
        
        logger.info(
            f"Initialized timing optimizer: "
            f"window={min_hours_before_expiry}-{max_hours_before_expiry}h, "
            f"multiplier={timing_confidence_multiplier}, "
            f"skip_late={skip_late_entries}, "
            f"skip_early={skip_early_entries}"
        )
    
    def should_enter_now(self, market_data: MarketData) -> bool:
        """
        Determine if now is a good time to enter a position.
        
        This checks:
        1. Is the market within the timing window?
        2. Is it optimal/good timing based on convergence model?
        3. Should we skip based on timing decision?
        
        Args:
            market_data: Market data including time-to-expiry
        
        Returns:
            True if timing is acceptable, False to skip
        """
        try:
            market = market_data.market
            
            # Check if market has expiry date
            if not market.end_date:
                # No expiry, timing not applicable
                return True
            
            # Calculate hours to expiry (use market_data.timestamp for backtest compat)
            now = market_data.timestamp
            time_to_expiry = market.end_date - now
            hours_to_expiry = time_to_expiry.total_seconds() / 3600
            
            # Check timing window
            if hours_to_expiry < self.min_hours_before_expiry:
                logger.debug(
                    f"Market {market.slug}: Too close to expiry "
                    f"({hours_to_expiry:.1f}h < {self.min_hours_before_expiry}h)"
                )
                return False
            
            if hours_to_expiry > self.max_hours_before_expiry:
                logger.debug(
                    f"Market {market.slug}: Too far from expiry "
                    f"({hours_to_expiry:.1f}h > {self.max_hours_before_expiry}h)"
                )
                return False
            
            # Get timing decision from analyzer
            timing = self.timing_analyzer.estimate_optimal_entry_time(market)
            
            # Check timing decision
            if timing.decision == TimingDecision.TOO_LATE:
                if self.skip_late_entries:
                    logger.debug(
                        f"Market {market.slug}: TOO_LATE - convergence nearly complete"
                    )
                    return False
            
            elif timing.decision == TimingDecision.EARLY_ENTRY:
                if self.skip_early_entries:
                    logger.debug(
                        f"Market {market.slug}: EARLY_ENTRY - waiting for optimal window"
                    )
                    return False
            
            # OPTIMAL_WINDOW or LATE_ENTRY (with skip_late=False) is acceptable
            logger.debug(
                f"Market {market.slug}: Timing OK - {timing.decision.value} "
                f"(quality={timing.timing_quality:.2f})"
            )
            return True
            
        except Exception as e:
            logger.warning(
                f"Error checking entry timing for {market_data.market.slug}: {e}",
                exc_info=True
            )
            # On error, allow entry (don't block on timing issues)
            return True
    
    def adjust_signal_confidence_by_timing(
        self,
        base_confidence: float,
        market_data: MarketData,
    ) -> float:
        """
        Adjust signal confidence based on timing quality.
        
        Timing optimization can:
        - BOOST confidence in optimal entry windows
        - REDUCE confidence for early/late entries
        - MAINTAIN confidence if timing is neutral
        
        Args:
            base_confidence: Original confidence from strategy (0.0-1.0)
            market_data: Market data for timing analysis
        
        Returns:
            Adjusted confidence (0.0-1.0), clamped to valid range
        """
        try:
            market = market_data.market
            
            # Check if market has expiry date
            if not market.end_date:
                # No expiry, no timing adjustment
                return base_confidence
            
            # Get timing analysis
            timing = self.timing_analyzer.estimate_optimal_entry_time(market)
            
            # Adjust confidence based on timing quality
            # timing_quality ranges from 0.0 (bad) to 1.0 (perfect)
            timing_quality = timing.timing_quality
            
            if timing.decision == TimingDecision.OPTIMAL_WINDOW:
                # Boost confidence in optimal window
                adjustment = 1.0 + ((self.timing_confidence_multiplier - 1.0) * timing_quality)
                adjusted = base_confidence * adjustment
                
                logger.debug(
                    f"Market {market.slug}: OPTIMAL timing - "
                    f"boosted confidence {base_confidence:.3f} -> {adjusted:.3f}"
                )
            
            elif timing.decision == TimingDecision.LATE_ENTRY:
                # Reduce confidence for late entries
                # Still tradeable but edge is eroding
                reduction = 0.9 - (0.2 * (1.0 - timing_quality))  # 0.7-0.9 multiplier
                adjusted = base_confidence * reduction
                
                logger.debug(
                    f"Market {market.slug}: LATE timing - "
                    f"reduced confidence {base_confidence:.3f} -> {adjusted:.3f}"
                )
            
            elif timing.decision == TimingDecision.EARLY_ENTRY:
                # Slightly reduce confidence for early entries
                # Good signal but not optimal timing yet
                reduction = 0.95 - (0.1 * (1.0 - timing_quality))  # 0.85-0.95 multiplier
                adjusted = base_confidence * reduction
                
                logger.debug(
                    f"Market {market.slug}: EARLY timing - "
                    f"slightly reduced confidence {base_confidence:.3f} -> {adjusted:.3f}"
                )
            
            else:  # TOO_LATE
                # Significantly reduce confidence
                # Should rarely reach here if skip_late_entries=True
                adjusted = base_confidence * 0.5
                
                logger.debug(
                    f"Market {market.slug}: TOO_LATE - "
                    f"heavily reduced confidence {base_confidence:.3f} -> {adjusted:.3f}"
                )
            
            # Clamp to valid range
            return max(0.0, min(1.0, adjusted))
            
        except Exception as e:
            logger.warning(
                f"Error adjusting confidence by timing for {market_data.market.slug}: {e}",
                exc_info=True
            )
            # On error, return original confidence
            return base_confidence
    
    def get_optimal_exit_time(self, market_data: MarketData) -> Optional[datetime]:
        """
        Determine the optimal time to exit a position.
        
        This uses the convergence model to predict when most of the edge
        will have been captured, suggesting an optimal exit before full
        convergence.
        
        Args:
            market_data: Market data for timing analysis
        
        Returns:
            Datetime for optimal exit, or None if not applicable
        """
        try:
            market = market_data.market
            
            if not market.end_date:
                return None
            
            # Get optimal timing (signal_strength default for exit-only use)
            timing = self.timing_analyzer.estimate_optimal_entry_time(
                market=market,
                signal_strength=0.5,
                market_data=None,
            )
            
            # Use recommended_exit from OptimalTiming (exit before acceleration)
            if timing.recommended_exit:
                return timing.recommended_exit
            
            # Fallback: exit 1 hour before expiry
            return market.end_date - timedelta(hours=1)
            
        except Exception as e:
            logger.warning(
                f"Error determining exit time for {market_data.market.slug}: {e}",
                exc_info=True
            )
            return None
    
    def get_time_to_exit(self, market_data: MarketData) -> Optional[timedelta]:
        """
        Get time remaining until optimal exit.
        
        Args:
            market_data: Market data
        
        Returns:
            Timedelta to exit, or None if not applicable
        """
        exit_time = self.get_optimal_exit_time(market_data)
        if exit_time:
            return exit_time - market_data.timestamp
        return None
    
    def should_exit_now(self, market_data: MarketData) -> bool:
        """
        Check if it's time to exit a position based on timing.
        
        Args:
            market_data: Market data
        
        Returns:
            True if should exit now, False otherwise
        """
        try:
            time_to_exit = self.get_time_to_exit(market_data)
            
            if time_to_exit is None:
                return False
            
            # Exit if within 15 minutes of optimal exit time
            if time_to_exit.total_seconds() <= 900:  # 15 minutes
                logger.info(
                    f"Market {market_data.market.slug}: Optimal exit window reached"
                )
                return True
            
            return False
            
        except Exception as e:
            logger.warning(
                f"Error checking exit timing for {market_data.market.slug}: {e}",
                exc_info=True
            )
            return False
    
    def get_timing_metadata(self, market_data: MarketData) -> dict:
        """
        Get detailed timing metadata for signal metadata.
        
        This provides transparency about timing decisions for debugging
        and performance analysis.
        
        Args:
            market_data: Market data
        
        Returns:
            Dictionary with timing metadata
        """
        try:
            market = market_data.market
            
            if not market.end_date:
                return {
                    "timing_applicable": False,
                    "reason": "no_expiry_date",
                }
            
            # Calculate time to expiry (use market_data.timestamp for backtest compat)
            now = market_data.timestamp
            time_to_expiry = market.end_date - now
            hours_to_expiry = time_to_expiry.total_seconds() / 3600
            
            # Get convergence model
            model = self.timing_analyzer.calculate_convergence_rate(market)
            
            # Get optimal timing (signal_strength default for metadata)
            timing = self.timing_analyzer.estimate_optimal_entry_time(
                market=market,
                signal_strength=0.5,
                market_data=None,
            )
            
            # Get optimal exit
            exit_time = self.get_optimal_exit_time(market_data)
            time_to_exit = self.get_time_to_exit(market_data)
            
            return {
                "timing_applicable": True,
                "hours_to_expiry": round(hours_to_expiry, 2),
                "convergence_rate": round(model.convergence_rate, 4),
                "half_life_hours": round(model.half_life.total_seconds() / 3600, 2),
                "volatility": round(model.volatility, 3),
                "timing_decision": timing.entry_rationale[:50] if timing.entry_rationale else "optimal",
                "timing_quality": round(timing.confidence, 3),
                "optimal_entry_start": timing.recommended_entry.isoformat() if timing.recommended_entry else None,
                "optimal_entry_end": timing.recommended_exit.isoformat() if timing.recommended_exit else None,
                "optimal_exit": exit_time.isoformat() if exit_time else None,
                "hours_to_exit": round(time_to_exit.total_seconds() / 3600, 2) if time_to_exit else None,
                "should_enter": self.should_enter_now(market_data),
                "should_exit": self.should_exit_now(market_data),
            }
            
        except Exception as e:
            logger.warning(
                f"Error getting timing metadata for {market_data.market.slug}: {e}",
                exc_info=True
            )
            return {
                "timing_applicable": False,
                "error": str(e),
            }
