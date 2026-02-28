"""
Regime Model Integration Layer.

Provides integration between the ResolutionPathModel, PortfolioStateMachine,
and the existing trading system components.

This module acts as the bridge connecting:
1. ResolutionPathModel → Signal filtering, position sizing, exit timing
2. PortfolioStateMachine → Position lifecycle management

Usage:
    from polytrader.analytics.regime.integration import (
        ResolutionPathService,
        PositionLifecycleManager,
    )
    
    # Create services
    resolution_service = ResolutionPathService()
    lifecycle_manager = PositionLifecycleManager()
    
    # Analyze market resolution path
    analysis = resolution_service.analyze_market(market_id, price, category)
    
    # Manage position lifecycle
    ctx = lifecycle_manager.open_position(market_id, "pos-123", "yes", Decimal("100"))
    lifecycle_manager.handle_fill("pos-123", Decimal("50"))
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set

from polytrader.analytics.regime.resolution_path_model import (
    ResolutionPathModel,
    ResolutionState,
    ResolutionPathState,
    create_category_model,
)
from polytrader.analytics.regime.portfolio_state_machine import (
    PortfolioStateMachine,
    PositionState,
    PositionContext,
    TransitionTrigger,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


# =============================================================================
# Resolution Path Service
# =============================================================================


@dataclass
class ResolutionAnalysis:
    """Combined resolution analysis for trading decisions."""
    
    market_id: str
    current_state: ResolutionState
    time_to_resolution_hours: float
    resolution_probability_yes: float
    confidence: float
    
    # Trading recommendations
    should_enter: bool
    should_exit: bool
    position_size_multiplier: float
    exit_urgency: str
    reasoning: str
    
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ResolutionPathService:
    """
    Service for integrating ResolutionPathModel into the trading system.
    
    Provides:
    - Market analysis with trading recommendations
    - Category-specific model selection
    - Position sizing adjustments
    - Exit timing recommendations
    
    Integration points:
    - TradingLoop: Filter markets by resolution state
    - SignalEngine: Adjust signal strength by time-to-resolution
    - RiskManager: Scale position sizes
    - TradePlanner: Filter and prioritize trades
    """
    
    def __init__(self):
        """Initialize resolution path service."""
        # Category-specific models
        self._models: Dict[str, ResolutionPathModel] = {}
        self._default_model = ResolutionPathModel()
        
        # Analysis cache (avoid re-analyzing same market too frequently)
        self._cache: Dict[str, ResolutionPathState] = {}
        self._cache_ttl_seconds = 300  # 5 minutes
        self._cache_timestamps: Dict[str, datetime] = {}
        
        logger.info("resolution_path_service_initialized")
    
    def _get_model(self, category: Optional[str]) -> ResolutionPathModel:
        """Get or create model for category.
        
        Args:
            category: Market category.
            
        Returns:
            Appropriate ResolutionPathModel.
        """
        if not category:
            return self._default_model
        
        category_lower = category.lower()
        
        if category_lower not in self._models:
            self._models[category_lower] = create_category_model(category_lower)
        
        return self._models[category_lower]
    
    def analyze_market(
        self,
        market_id: str,
        current_price: float,
        category: Optional[str] = None,
        force_refresh: bool = False,
    ) -> ResolutionAnalysis:
        """Analyze market resolution path with trading recommendations.
        
        Args:
            market_id: Market identifier.
            current_price: Current YES price (0-1).
            category: Market category for model selection.
            force_refresh: Force cache refresh.
            
        Returns:
            ResolutionAnalysis with recommendations.
        """
        # Check cache
        now = datetime.now(timezone.utc)
        if not force_refresh and market_id in self._cache:
            cache_time = self._cache_timestamps.get(market_id)
            if cache_time and (now - cache_time).total_seconds() < self._cache_ttl_seconds:
                state = self._cache[market_id]
                return self._build_analysis(market_id, state, current_price)
        
        # Get model and analyze
        model = self._get_model(category)
        state = model.analyze_market(market_id, current_price)
        
        # Update cache
        self._cache[market_id] = state
        self._cache_timestamps[market_id] = now
        
        return self._build_analysis(market_id, state, current_price)
    
    def _build_analysis(
        self,
        market_id: str,
        state: ResolutionPathState,
        current_price: float,
    ) -> ResolutionAnalysis:
        """Build trading analysis from resolution state.
        
        Args:
            market_id: Market identifier.
            state: ResolutionPathState from model.
            current_price: Current price for context.
            
        Returns:
            ResolutionAnalysis with recommendations.
        """
        # Default values
        should_enter = True
        should_exit = False
        position_size_multiplier = 1.0
        exit_urgency = "low"
        reasoning = ""
        
        # Don't enter in EXTREME states (near resolution)
        if state.current_state in [ResolutionState.EXTREME_YES, ResolutionState.EXTREME_NO]:
            should_enter = False
            position_size_multiplier = 0.5  # If forced to enter, reduce size
            reasoning = "Near resolution - avoid new entries"
        
        # Don't enter if extended uncertainty (stuck market)
        elif (state.current_state == ResolutionState.UNCERTAIN and 
              state.time_in_state_hours > 200):
            should_enter = False
            position_size_multiplier = 0.7
            reasoning = "Extended uncertainty - capital efficiency concern"
        
        # Scale position size by time-to-resolution
        # Shorter resolution = higher capital turnover = can take larger position
        if state.expected_time_to_resolution_hours < 24:
            position_size_multiplier = min(position_size_multiplier, 1.2)
        elif state.expected_time_to_resolution_hours < 72:
            position_size_multiplier = min(position_size_multiplier, 1.0)
        elif state.expected_time_to_resolution_hours < 168:  # 1 week
            position_size_multiplier = min(position_size_multiplier, 0.8)
        else:
            position_size_multiplier = min(position_size_multiplier, 0.6)
        
        # Exit recommendations
        if state.current_state in [ResolutionState.EXTREME_YES, ResolutionState.EXTREME_NO]:
            # Let profitable positions ride to resolution
            # Flag losing positions for exit
            if state.current_state == ResolutionState.EXTREME_YES and current_price > 0.95:
                exit_urgency = "low"  # Winning YES position, hold
            elif state.current_state == ResolutionState.EXTREME_NO and current_price < 0.05:
                exit_urgency = "low"  # Winning NO position, hold
            else:
                should_exit = True
                exit_urgency = "high"
                reasoning = "Losing position near resolution"
        
        return ResolutionAnalysis(
            market_id=market_id,
            current_state=state.current_state,
            time_to_resolution_hours=state.expected_time_to_resolution_hours,
            resolution_probability_yes=state.resolution_probability_yes,
            confidence=state.confidence,
            should_enter=should_enter,
            should_exit=should_exit,
            position_size_multiplier=position_size_multiplier,
            exit_urgency=exit_urgency,
            reasoning=reasoning,
        )
    
    def filter_markets_for_entry(
        self,
        markets: List[Dict],
        min_time_to_resolution_hours: float = 6.0,
    ) -> List[Dict]:
        """Filter markets suitable for entry.
        
        Args:
            markets: List of market dicts with 'id', 'price', 'category'.
            min_time_to_resolution_hours: Minimum time to resolution.
            
        Returns:
            Filtered list of markets.
        """
        filtered = []
        
        for market in markets:
            market_id = market.get("id")
            price = market.get("price", 0.5)
            category = market.get("category")
            
            try:
                analysis = self.analyze_market(market_id, price, category)
                
                if (analysis.should_enter and 
                    analysis.time_to_resolution_hours >= min_time_to_resolution_hours):
                    market["resolution_analysis"] = analysis
                    filtered.append(market)
            except Exception as e:
                logger.warning(
                    "market_analysis_failed",
                    market_id=market_id,
                    error=str(e),
                )
                # Include market if analysis fails (fail open)
                filtered.append(market)
        
        return filtered
    
    def get_exit_recommendations(
        self,
        positions: List[Dict],
    ) -> List[Dict]:
        """Get exit recommendations for positions.
        
        Args:
            positions: List of position dicts with 'market_id', 'side', 'price'.
            
        Returns:
            List of positions with 'exit_recommendation' added.
        """
        for position in positions:
            market_id = position.get("market_id")
            price = position.get("price", 0.5)
            side = position.get("side", "yes")
            category = position.get("category")
            time_in_position = position.get("time_in_position_hours", 0)
            
            try:
                model = self._get_model(category)
                state = ResolutionState.from_price(price)
                
                rec = model.get_exit_recommendation(state, side, time_in_position)
                position["exit_recommendation"] = rec
            except Exception as e:
                logger.warning(
                    "exit_recommendation_failed",
                    market_id=market_id,
                    error=str(e),
                )
                position["exit_recommendation"] = {
                    "action": "hold",
                    "urgency": "low",
                    "reason": "Analysis failed",
                }
        
        return positions


# =============================================================================
# Position Lifecycle Manager
# =============================================================================


@dataclass 
class LifecycleEvent:
    """Event in position lifecycle."""
    position_id: str
    event_type: str
    from_state: Optional[PositionState]
    to_state: PositionState
    trigger: TransitionTrigger
    timestamp: datetime
    details: Dict = field(default_factory=dict)


class PositionLifecycleManager:
    """
    Service for integrating PortfolioStateMachine into the trading system.
    
    Provides:
    - Position lifecycle management
    - State transition handling
    - Integration with execution service
    - Event logging for analysis
    
    Integration points:
    - ExecutionService: Create position on entry, transition on fills
    - RiskManager: Check state before orders
    - TradePlanner: Validate transitions
    - ResolutionMonitor: Handle market resolution
    """
    
    def __init__(self):
        """Initialize position lifecycle manager."""
        self._state_machine = PortfolioStateMachine()
        self._events: List[LifecycleEvent] = []
        self._max_events = 10000
        
        # Register action handlers
        self._register_default_handlers()
        
        logger.info("position_lifecycle_manager_initialized")
    
    def _register_default_handlers(self):
        """Register default action handlers."""
        
        def log_target_reached(ctx: PositionContext):
            logger.info(
                "position_target_reached",
                position_id=ctx.position_id,
                market_id=ctx.market_id,
                size=str(ctx.current_size),
            )
        
        def log_final_pnl(ctx: PositionContext):
            logger.info(
                "position_closed",
                position_id=ctx.position_id,
                market_id=ctx.market_id,
                realized_pnl=str(ctx.realized_pnl),
                unrealized_pnl=str(ctx.unrealized_pnl),
            )
        
        self._state_machine.register_action_handler("log_target_reached", log_target_reached)
        self._state_machine.register_action_handler("log_final_pnl", log_final_pnl)
    
    def _record_event(
        self,
        position_id: str,
        event_type: str,
        from_state: Optional[PositionState],
        to_state: PositionState,
        trigger: TransitionTrigger,
        details: Optional[Dict] = None,
    ):
        """Record lifecycle event."""
        event = LifecycleEvent(
            position_id=position_id,
            event_type=event_type,
            from_state=from_state,
            to_state=to_state,
            trigger=trigger,
            timestamp=datetime.now(timezone.utc),
            details=details or {},
        )
        self._events.append(event)
        
        # Trim old events
        if len(self._events) > self._max_events:
            self._events = self._events[-self._max_events:]
    
    def open_position(
        self,
        market_id: str,
        position_id: str,
        side: str,
        target_size: Decimal,
        entry_price: Decimal,
        entry_reason: str = "",
        stop_loss_price: Optional[Decimal] = None,
        take_profit_price: Optional[Decimal] = None,
        max_loss: Optional[Decimal] = None,
    ) -> PositionContext:
        """Open a new position (enters EVALUATING state).
        
        Args:
            market_id: Market identifier.
            position_id: Unique position identifier.
            side: "yes" or "no".
            target_size: Target position size.
            entry_price: Expected entry price.
            entry_reason: Reason for entering.
            stop_loss_price: Stop loss price.
            take_profit_price: Take profit price.
            max_loss: Maximum loss allowed.
            
        Returns:
            PositionContext for the new position.
        """
        ctx = self._state_machine.create_position(
            market_id=market_id,
            position_id=position_id,
            side=side,
            target_size=target_size,
            entry_price=entry_price,
            entry_reason=entry_reason,
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            max_loss=max_loss,
        )
        
        self._record_event(
            position_id=position_id,
            event_type="opened",
            from_state=None,
            to_state=PositionState.EVALUATING,
            trigger=TransitionTrigger.SIGNAL_CONFIRMED,
            details={"market_id": market_id, "side": side, "target_size": str(target_size)},
        )
        
        return ctx
    
    def confirm_signal(self, position_id: str) -> Optional[PositionContext]:
        """Confirm signal and transition to ENTRY state.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Updated PositionContext or None if failed.
        """
        ctx = self._state_machine.transition(
            position_id=position_id,
            trigger=TransitionTrigger.SIGNAL_CONFIRMED,
        )
        
        if ctx:
            self._record_event(
                position_id=position_id,
                event_type="signal_confirmed",
                from_state=PositionState.EVALUATING,
                to_state=PositionState.ENTRY,
                trigger=TransitionTrigger.SIGNAL_CONFIRMED,
            )
        
        return ctx
    
    def handle_fill(
        self,
        position_id: str,
        filled_size: Decimal,
        fill_price: Optional[Decimal] = None,
    ) -> Optional[PositionContext]:
        """Handle order fill event.
        
        Args:
            position_id: Position identifier.
            filled_size: New total filled size.
            fill_price: Fill price (optional).
            
        Returns:
            Updated PositionContext or None if failed.
        """
        ctx = self._state_machine.get_position(position_id)
        if not ctx:
            return None
        
        original_state = ctx.current_state
        
        # Update context values
        updates = {"current_size": filled_size}
        if fill_price:
            updates["current_price"] = fill_price
        
        # Handle ENTRY state - must go through BUILDING first
        if ctx.current_state == PositionState.ENTRY:
            # First transition to BUILDING
            result = self._state_machine.transition(
                position_id=position_id,
                trigger=TransitionTrigger.ENTRY_FILLED,
                **updates,
            )
            
            if result:
                self._record_event(
                    position_id=position_id,
                    event_type="fill",
                    from_state=original_state,
                    to_state=result.current_state,
                    trigger=TransitionTrigger.ENTRY_FILLED,
                    details={"filled_size": str(filled_size)},
                )
                
                # If target reached, also transition to AT_TARGET
                if filled_size >= ctx.target_size:
                    building_state = result.current_state
                    result = self._state_machine.transition(
                        position_id=position_id,
                        trigger=TransitionTrigger.TARGET_REACHED,
                    )
                    if result:
                        self._record_event(
                            position_id=position_id,
                            event_type="target_reached",
                            from_state=building_state,
                            to_state=result.current_state,
                            trigger=TransitionTrigger.TARGET_REACHED,
                        )
            
            return result
        
        # Handle BUILDING state
        elif ctx.current_state == PositionState.BUILDING:
            if filled_size >= ctx.target_size:
                trigger = TransitionTrigger.TARGET_REACHED
                target_state = PositionState.AT_TARGET
            else:
                trigger = TransitionTrigger.ADD_CONFIRMED
                target_state = None
            
            result = self._state_machine.transition(
                position_id=position_id,
                trigger=trigger,
                target_state=target_state,
                **updates,
            )
            
            if result:
                self._record_event(
                    position_id=position_id,
                    event_type="fill",
                    from_state=original_state,
                    to_state=result.current_state,
                    trigger=trigger,
                    details={"filled_size": str(filled_size)},
                )
            
            return result
        
        # Handle EXIT/STOPPED/REDUCING states
        elif ctx.current_state in [PositionState.EXIT, PositionState.STOPPED, PositionState.REDUCING]:
            if filled_size == 0:
                target_state = PositionState.CLOSED
            else:
                target_state = None
            
            result = self._state_machine.transition(
                position_id=position_id,
                trigger=TransitionTrigger.ORDER_FILLED,
                target_state=target_state,
                **updates,
            )
            
            if result:
                self._record_event(
                    position_id=position_id,
                    event_type="fill",
                    from_state=original_state,
                    to_state=result.current_state,
                    trigger=TransitionTrigger.ORDER_FILLED,
                    details={"filled_size": str(filled_size)},
                )
            
            return result
        
        # Other states - just update context
        else:
            result = self._state_machine.transition(
                position_id=position_id,
                trigger=TransitionTrigger.ORDER_FILLED,
                **updates,
            )
            
            return result
    
    def trigger_stop_loss(self, position_id: str) -> Optional[PositionContext]:
        """Trigger stop loss for position.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Updated PositionContext or None if failed.
        """
        ctx = self._state_machine.get_position(position_id)
        if not ctx:
            return None
        
        result = self._state_machine.transition(
            position_id=position_id,
            trigger=TransitionTrigger.STOP_LOSS,
            notes="Stop loss triggered",
        )
        
        if result:
            self._record_event(
                position_id=position_id,
                event_type="stop_loss",
                from_state=ctx.current_state,
                to_state=result.current_state,
                trigger=TransitionTrigger.STOP_LOSS,
            )
        
        return result
    
    def trigger_take_profit(self, position_id: str) -> Optional[PositionContext]:
        """Trigger take profit for position.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Updated PositionContext or None if failed.
        """
        ctx = self._state_machine.get_position(position_id)
        if not ctx:
            return None
        
        result = self._state_machine.transition(
            position_id=position_id,
            trigger=TransitionTrigger.TAKE_PROFIT,
            notes="Take profit triggered",
        )
        
        if result:
            self._record_event(
                position_id=position_id,
                event_type="take_profit",
                from_state=ctx.current_state,
                to_state=result.current_state,
                trigger=TransitionTrigger.TAKE_PROFIT,
            )
        
        return result
    
    def handle_market_resolution(
        self,
        market_id: str,
        resolved_yes: bool,
    ) -> List[PositionContext]:
        """Handle market resolution for all positions.
        
        Args:
            market_id: Resolved market identifier.
            resolved_yes: Whether market resolved YES.
            
        Returns:
            List of closed position contexts.
        """
        closed = []
        
        for ctx in self._state_machine.get_active_positions():
            if ctx.market_id == market_id:
                result = self._state_machine.transition(
                    position_id=ctx.position_id,
                    trigger=TransitionTrigger.MARKET_RESOLVED,
                    target_state=PositionState.CLOSED,
                    notes=f"Market resolved {'YES' if resolved_yes else 'NO'}",
                )
                
                if result:
                    self._record_event(
                        position_id=ctx.position_id,
                        event_type="market_resolved",
                        from_state=ctx.current_state,
                        to_state=PositionState.CLOSED,
                        trigger=TransitionTrigger.MARKET_RESOLVED,
                        details={"resolved_yes": resolved_yes},
                    )
                    closed.append(result)
        
        return closed
    
    def get_position(self, position_id: str) -> Optional[PositionContext]:
        """Get position context.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            PositionContext or None.
        """
        return self._state_machine.get_position(position_id)
    
    def get_active_positions(self) -> List[PositionContext]:
        """Get all active positions.
        
        Returns:
            List of active positions.
        """
        return self._state_machine.get_active_positions()
    
    def get_positions_by_state(self, state: PositionState) -> List[PositionContext]:
        """Get positions in a specific state.
        
        Args:
            state: Position state to filter by.
            
        Returns:
            List of positions in that state.
        """
        return self._state_machine.get_positions_by_state(state)
    
    def get_status_report(self, position_id: str) -> Dict:
        """Get status report for position.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Status report dictionary.
        """
        return self._state_machine.generate_status_report(position_id)
    
    def check_timeouts(self) -> List[str]:
        """Check for positions exceeding max time in state.
        
        Returns:
            List of warning messages.
        """
        warnings = []
        
        for ctx in self._state_machine.get_active_positions():
            warning = self._state_machine.check_state_timeout(ctx.position_id)
            if warning:
                warnings.append(warning)
        
        return warnings
    
    def get_recent_events(self, limit: int = 100) -> List[LifecycleEvent]:
        """Get recent lifecycle events.
        
        Args:
            limit: Maximum events to return.
            
        Returns:
            List of recent events.
        """
        return self._events[-limit:]


# =============================================================================
# Combined Trading Integration
# =============================================================================


class TradingRegimeIntegration:
    """
    Combined integration for resolution path analysis and position lifecycle.
    
    Use this class to integrate both models into the trading system with
    a single entry point.
    
    Example:
        integration = TradingRegimeIntegration()
        
        # Before entering trade
        analysis = integration.analyze_before_entry(market_id, price, category)
        if analysis.should_enter:
            # Open position with lifecycle tracking
            integration.open_position(market_id, position_id, side, size, price)
    """
    
    def __init__(self):
        """Initialize combined integration."""
        self.resolution_service = ResolutionPathService()
        self.lifecycle_manager = PositionLifecycleManager()
        
        logger.info("trading_regime_integration_initialized")
    
    def analyze_before_entry(
        self,
        market_id: str,
        price: float,
        category: Optional[str] = None,
    ) -> ResolutionAnalysis:
        """Analyze market before entry decision.
        
        Args:
            market_id: Market identifier.
            price: Current YES price.
            category: Market category.
            
        Returns:
            ResolutionAnalysis with entry recommendations.
        """
        return self.resolution_service.analyze_market(market_id, price, category)
    
    def open_position(
        self,
        market_id: str,
        position_id: str,
        side: str,
        target_size: Decimal,
        entry_price: Decimal,
        category: Optional[str] = None,
        entry_reason: str = "",
        stop_loss_price: Optional[Decimal] = None,
        take_profit_price: Optional[Decimal] = None,
    ) -> Optional[PositionContext]:
        """Open position with resolution-aware sizing.
        
        Args:
            market_id: Market identifier.
            position_id: Position identifier.
            side: "yes" or "no".
            target_size: Target size (will be adjusted by resolution analysis).
            entry_price: Entry price.
            category: Market category.
            entry_reason: Entry reason.
            stop_loss_price: Stop loss price.
            take_profit_price: Take profit price.
            
        Returns:
            PositionContext or None if entry not recommended.
        """
        # Analyze resolution path
        analysis = self.resolution_service.analyze_market(
            market_id, float(entry_price), category
        )
        
        if not analysis.should_enter:
            logger.info(
                "entry_blocked_by_resolution_analysis",
                market_id=market_id,
                reason=analysis.reasoning,
            )
            return None
        
        # Adjust size by resolution multiplier
        adjusted_size = Decimal(str(
            float(target_size) * analysis.position_size_multiplier
        ))
        
        # Open position
        ctx = self.lifecycle_manager.open_position(
            market_id=market_id,
            position_id=position_id,
            side=side,
            target_size=adjusted_size,
            entry_price=entry_price,
            entry_reason=f"{entry_reason} (resolution: {analysis.current_state.value})",
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
        )
        
        # Confirm signal to transition to ENTRY
        self.lifecycle_manager.confirm_signal(position_id)
        
        return ctx
    
    def check_exit_conditions(
        self,
        position_id: str,
        current_price: float,
        category: Optional[str] = None,
    ) -> Dict:
        """Check if position should exit.
        
        Args:
            position_id: Position identifier.
            current_price: Current market price.
            category: Market category.
            
        Returns:
            Exit recommendation dict.
        """
        ctx = self.lifecycle_manager.get_position(position_id)
        if not ctx:
            return {"action": "none", "reason": "Position not found"}
        
        # Get resolution analysis
        analysis = self.resolution_service.analyze_market(
            ctx.market_id, current_price, category
        )
        
        if analysis.should_exit:
            return {
                "action": "exit",
                "urgency": analysis.exit_urgency,
                "reason": analysis.reasoning,
                "current_state": analysis.current_state.value,
            }
        
        return {
            "action": "hold",
            "urgency": "low",
            "reason": "No exit condition met",
            "current_state": analysis.current_state.value,
        }


# Factory functions for easy instantiation
def create_resolution_service() -> ResolutionPathService:
    """Create resolution path service."""
    return ResolutionPathService()


def create_lifecycle_manager() -> PositionLifecycleManager:
    """Create position lifecycle manager."""
    return PositionLifecycleManager()


def create_trading_integration() -> TradingRegimeIntegration:
    """Create combined trading integration."""
    return TradingRegimeIntegration()
