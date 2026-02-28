"""
Portfolio State Machine - Decision Framework for Position Management.

A deterministic state machine (NOT a statistical model) for managing positions.
States are defined by position characteristics, transitions are triggered by events.

States:
- EVALUATING: Analyzing opportunity, no position yet
- ENTRY: Building initial position
- BUILDING: Scaling into position
- AT_TARGET: Position at target size
- DISTRIBUTING: Scaling out of position
- EXIT: Closing position
- CLOSED: No position

Per expert panel recommendation: This is a DECISION FRAMEWORK, not a
statistical model. No transition probabilities are estimated from data.
The value is in STRUCTURING decisions and ENFORCING discipline.

Key insight from Taleb: "Call it what it is: a decision tree, not a statistical
model. The moment you estimate transition probabilities from data, you're back
to the overfitting trap."
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Callable, Dict, List, Optional, Set

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PositionState(str, Enum):
    """Position lifecycle states."""
    
    EVALUATING = "evaluating"
    """Analyzing opportunity, no position yet."""
    
    ENTRY = "entry"
    """Executing initial position."""
    
    BUILDING = "building"
    """Scaling into position toward target."""
    
    AT_TARGET = "at_target"
    """Position at target size, monitoring."""
    
    REDUCING = "reducing"
    """Scaling out, taking profits or cutting losses."""
    
    EXIT = "exit"
    """Closing remaining position."""
    
    CLOSED = "closed"
    """Position fully closed."""
    
    STOPPED = "stopped"
    """Position stopped out (risk limit triggered)."""


class TransitionTrigger(str, Enum):
    """Events that trigger state transitions."""
    
    # Entry triggers
    SIGNAL_CONFIRMED = "signal_confirmed"
    ENTRY_FILLED = "entry_filled"
    
    # Building triggers
    ADD_CONFIRMED = "add_confirmed"
    TARGET_REACHED = "target_reached"
    
    # Exit triggers
    TAKE_PROFIT = "take_profit"
    STOP_LOSS = "stop_loss"
    TIME_EXIT = "time_exit"
    SIGNAL_REVERSED = "signal_reversed"
    RISK_LIMIT = "risk_limit"
    
    # Order triggers
    ORDER_FILLED = "order_filled"
    ORDER_CANCELLED = "order_cancelled"
    ORDER_REJECTED = "order_rejected"
    
    # Manual triggers
    MANUAL_CLOSE = "manual_close"
    MANUAL_REDUCE = "manual_reduce"
    MANUAL_HOLD = "manual_hold"
    
    # Market triggers
    MARKET_RESOLVED = "market_resolved"
    MARKET_CLOSED = "market_closed"


@dataclass
class StateConfig:
    """Configuration for a position state."""
    
    state: PositionState
    
    # Allowed transitions from this state
    allowed_transitions: Set[PositionState]
    
    # Actions to execute when entering this state
    entry_actions: List[str] = field(default_factory=list)
    
    # Actions to execute while in this state
    monitor_actions: List[str] = field(default_factory=list)
    
    # Maximum time in state (hours) before forcing review
    max_duration_hours: Optional[float] = None
    
    # Risk controls active in this state
    risk_controls: List[str] = field(default_factory=list)


@dataclass
class PositionContext:
    """Context for a position being managed."""
    
    market_id: str
    position_id: str
    current_state: PositionState
    state_entered_at: datetime
    
    # Position details
    side: str  # "yes" or "no"
    current_size: Decimal
    target_size: Decimal
    entry_price: Decimal
    current_price: Decimal
    
    # P&L
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    
    # Risk parameters
    stop_loss_price: Optional[Decimal] = None
    take_profit_price: Optional[Decimal] = None
    max_loss: Optional[Decimal] = None
    
    # Metadata
    entry_reason: str = ""
    notes: List[str] = field(default_factory=list)
    
    @property
    def time_in_state_hours(self) -> float:
        """Hours in current state."""
        return (datetime.now(timezone.utc) - self.state_entered_at).total_seconds() / 3600
    
    @property
    def fill_percentage(self) -> float:
        """Percentage of target size filled."""
        if self.target_size == 0:
            return 0.0
        return float(self.current_size / self.target_size)
    
    @property
    def is_profitable(self) -> bool:
        """Whether position is currently profitable."""
        return self.unrealized_pnl > 0


@dataclass
class StateTransition:
    """Record of a state transition."""
    
    from_state: PositionState
    to_state: PositionState
    trigger: TransitionTrigger
    timestamp: datetime
    context_snapshot: Dict
    notes: str = ""


class PortfolioStateMachine:
    """
    Deterministic state machine for position lifecycle management.
    
    This is a DECISION FRAMEWORK, not a statistical model.
    It enforces discipline by:
    1. Defining clear states for positions
    2. Specifying allowed transitions
    3. Requiring explicit triggers for transitions
    4. Logging all state changes for review
    
    Per expert panel: "The value is in FORCING yourself to think about states.
    Before I enter a trade, what state am I in? What states can I transition to?
    What's my action in each state? That's just good planning."
    """
    
    # Default state configuration
    DEFAULT_STATE_CONFIGS: Dict[PositionState, StateConfig] = {
        PositionState.EVALUATING: StateConfig(
            state=PositionState.EVALUATING,
            allowed_transitions={PositionState.ENTRY, PositionState.CLOSED},
            entry_actions=["calculate_target_size", "set_risk_parameters"],
            monitor_actions=["check_signal_validity"],
            max_duration_hours=24.0,
            risk_controls=[],
        ),
        PositionState.ENTRY: StateConfig(
            state=PositionState.ENTRY,
            allowed_transitions={PositionState.BUILDING, PositionState.CLOSED, PositionState.STOPPED},
            entry_actions=["submit_entry_order", "set_stop_loss"],
            monitor_actions=["monitor_fill", "check_slippage"],
            max_duration_hours=4.0,
            risk_controls=["max_slippage"],
        ),
        PositionState.BUILDING: StateConfig(
            state=PositionState.BUILDING,
            allowed_transitions={PositionState.AT_TARGET, PositionState.REDUCING, PositionState.EXIT, PositionState.STOPPED},
            entry_actions=["schedule_adds"],
            monitor_actions=["check_add_conditions", "monitor_pnl"],
            max_duration_hours=48.0,
            risk_controls=["stop_loss", "max_drawdown"],
        ),
        PositionState.AT_TARGET: StateConfig(
            state=PositionState.AT_TARGET,
            allowed_transitions={PositionState.REDUCING, PositionState.EXIT, PositionState.STOPPED, PositionState.CLOSED},
            entry_actions=["log_target_reached"],
            monitor_actions=["monitor_pnl", "check_exit_conditions", "check_resolution"],
            max_duration_hours=None,  # Can hold indefinitely
            risk_controls=["stop_loss", "take_profit", "time_stop"],
        ),
        PositionState.REDUCING: StateConfig(
            state=PositionState.REDUCING,
            allowed_transitions={PositionState.AT_TARGET, PositionState.EXIT, PositionState.CLOSED},
            entry_actions=["submit_reduce_order"],
            monitor_actions=["monitor_fill", "check_remaining_size"],
            max_duration_hours=12.0,
            risk_controls=["min_exit_price"],
        ),
        PositionState.EXIT: StateConfig(
            state=PositionState.EXIT,
            allowed_transitions={PositionState.CLOSED},
            entry_actions=["submit_exit_orders", "cancel_pending_orders"],
            monitor_actions=["monitor_fill"],
            max_duration_hours=4.0,
            risk_controls=["market_close_fallback"],
        ),
        PositionState.CLOSED: StateConfig(
            state=PositionState.CLOSED,
            allowed_transitions={PositionState.EVALUATING},  # Can re-enter
            entry_actions=["log_final_pnl", "record_trade_result"],
            monitor_actions=[],
            max_duration_hours=None,
            risk_controls=[],
        ),
        PositionState.STOPPED: StateConfig(
            state=PositionState.STOPPED,
            allowed_transitions={PositionState.CLOSED},
            entry_actions=["execute_stop", "log_stop_reason"],
            monitor_actions=["monitor_stop_fill"],
            max_duration_hours=1.0,
            risk_controls=["force_close_on_timeout"],
        ),
    }
    
    def __init__(
        self,
        custom_configs: Optional[Dict[PositionState, StateConfig]] = None,
    ):
        """Initialize portfolio state machine.
        
        Args:
            custom_configs: Override default state configurations.
        """
        self.state_configs = self.DEFAULT_STATE_CONFIGS.copy()
        if custom_configs:
            self.state_configs.update(custom_configs)
        
        # Active positions being managed
        self._positions: Dict[str, PositionContext] = {}
        
        # Transition history
        self._history: Dict[str, List[StateTransition]] = {}
        
        # Callbacks for actions
        self._action_handlers: Dict[str, Callable] = {}
        
        logger.info(
            "portfolio_state_machine_initialized",
            n_states=len(self.state_configs),
        )
    
    def register_action_handler(
        self,
        action_name: str,
        handler: Callable[[PositionContext], None],
    ) -> None:
        """Register a handler for a state action.
        
        Args:
            action_name: Name of the action.
            handler: Function to call when action is triggered.
        """
        self._action_handlers[action_name] = handler
        logger.debug("action_handler_registered", action=action_name)
    
    def create_position(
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
        """Create a new position and enter EVALUATING state.
        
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
            Created PositionContext.
        """
        now = datetime.now(timezone.utc)
        
        context = PositionContext(
            market_id=market_id,
            position_id=position_id,
            current_state=PositionState.EVALUATING,
            state_entered_at=now,
            side=side,
            current_size=Decimal("0"),
            target_size=target_size,
            entry_price=entry_price,
            current_price=entry_price,
            unrealized_pnl=Decimal("0"),
            realized_pnl=Decimal("0"),
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
            max_loss=max_loss,
            entry_reason=entry_reason,
        )
        
        self._positions[position_id] = context
        self._history[position_id] = []
        
        # Execute entry actions for EVALUATING state
        self._execute_entry_actions(context)
        
        logger.info(
            "position_created",
            position_id=position_id,
            market_id=market_id,
            side=side,
            target_size=str(target_size),
            state=PositionState.EVALUATING.value,
        )
        
        return context
    
    def transition(
        self,
        position_id: str,
        trigger: TransitionTrigger,
        target_state: Optional[PositionState] = None,
        notes: str = "",
        **context_updates,
    ) -> Optional[PositionContext]:
        """Attempt to transition a position to a new state.
        
        Args:
            position_id: Position identifier.
            trigger: Event triggering the transition.
            target_state: Target state (inferred from trigger if not provided).
            notes: Notes about the transition.
            **context_updates: Updates to apply to context.
            
        Returns:
            Updated PositionContext or None if transition invalid.
        """
        if position_id not in self._positions:
            logger.warning("position_not_found", position_id=position_id)
            return None
        
        context = self._positions[position_id]
        current_state = context.current_state
        
        # Determine target state from trigger if not provided
        if target_state is None:
            target_state = self._infer_target_state(current_state, trigger)
        
        if target_state is None:
            logger.warning(
                "cannot_infer_target_state",
                position_id=position_id,
                current_state=current_state.value,
                trigger=trigger.value,
            )
            return None
        
        # Validate transition is allowed
        config = self.state_configs.get(current_state)
        if config is None or target_state not in config.allowed_transitions:
            logger.warning(
                "invalid_transition",
                position_id=position_id,
                from_state=current_state.value,
                to_state=target_state.value,
                trigger=trigger.value,
                allowed=str([s.value for s in config.allowed_transitions]) if config else "none",
            )
            return None
        
        # Record transition
        now = datetime.now(timezone.utc)
        transition = StateTransition(
            from_state=current_state,
            to_state=target_state,
            trigger=trigger,
            timestamp=now,
            context_snapshot={
                "current_size": str(context.current_size),
                "current_price": str(context.current_price),
                "unrealized_pnl": str(context.unrealized_pnl),
            },
            notes=notes,
        )
        self._history[position_id].append(transition)
        
        # Update context
        context.current_state = target_state
        context.state_entered_at = now
        
        for key, value in context_updates.items():
            if hasattr(context, key):
                setattr(context, key, value)
        
        if notes:
            context.notes.append(f"[{now.isoformat()}] {notes}")
        
        logger.info(
            "position_transitioned",
            position_id=position_id,
            from_state=current_state.value,
            to_state=target_state.value,
            trigger=trigger.value,
        )
        
        # Execute entry actions for new state
        self._execute_entry_actions(context)
        
        return context
    
    def _infer_target_state(
        self,
        current_state: PositionState,
        trigger: TransitionTrigger,
    ) -> Optional[PositionState]:
        """Infer target state from current state and trigger."""
        
        # State machine logic
        transitions = {
            (PositionState.EVALUATING, TransitionTrigger.SIGNAL_CONFIRMED): PositionState.ENTRY,
            (PositionState.EVALUATING, TransitionTrigger.ORDER_CANCELLED): PositionState.CLOSED,
            
            (PositionState.ENTRY, TransitionTrigger.ENTRY_FILLED): PositionState.BUILDING,
            (PositionState.ENTRY, TransitionTrigger.ORDER_REJECTED): PositionState.CLOSED,
            (PositionState.ENTRY, TransitionTrigger.STOP_LOSS): PositionState.STOPPED,
            
            (PositionState.BUILDING, TransitionTrigger.TARGET_REACHED): PositionState.AT_TARGET,
            (PositionState.BUILDING, TransitionTrigger.ADD_CONFIRMED): PositionState.BUILDING,  # Stay
            (PositionState.BUILDING, TransitionTrigger.STOP_LOSS): PositionState.STOPPED,
            (PositionState.BUILDING, TransitionTrigger.RISK_LIMIT): PositionState.REDUCING,
            (PositionState.BUILDING, TransitionTrigger.SIGNAL_REVERSED): PositionState.EXIT,
            
            (PositionState.AT_TARGET, TransitionTrigger.TAKE_PROFIT): PositionState.REDUCING,
            (PositionState.AT_TARGET, TransitionTrigger.STOP_LOSS): PositionState.STOPPED,
            (PositionState.AT_TARGET, TransitionTrigger.TIME_EXIT): PositionState.EXIT,
            (PositionState.AT_TARGET, TransitionTrigger.SIGNAL_REVERSED): PositionState.EXIT,
            (PositionState.AT_TARGET, TransitionTrigger.MANUAL_REDUCE): PositionState.REDUCING,
            (PositionState.AT_TARGET, TransitionTrigger.MARKET_RESOLVED): PositionState.CLOSED,
            
            (PositionState.REDUCING, TransitionTrigger.ORDER_FILLED): PositionState.REDUCING,  # Stay
            (PositionState.REDUCING, TransitionTrigger.MANUAL_CLOSE): PositionState.EXIT,
            
            (PositionState.EXIT, TransitionTrigger.ORDER_FILLED): PositionState.CLOSED,
            (PositionState.EXIT, TransitionTrigger.MARKET_RESOLVED): PositionState.CLOSED,
            
            (PositionState.STOPPED, TransitionTrigger.ORDER_FILLED): PositionState.CLOSED,
        }
        
        return transitions.get((current_state, trigger))
    
    def _execute_entry_actions(self, context: PositionContext) -> None:
        """Execute entry actions for current state."""
        config = self.state_configs.get(context.current_state)
        if not config:
            return
        
        for action in config.entry_actions:
            handler = self._action_handlers.get(action)
            if handler:
                try:
                    handler(context)
                except Exception as e:
                    logger.error(
                        "action_failed",
                        action=action,
                        position_id=context.position_id,
                        error=str(e),
                    )
    
    def check_state_timeout(self, position_id: str) -> Optional[str]:
        """Check if position has exceeded max time in state.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Warning message if timeout, None otherwise.
        """
        if position_id not in self._positions:
            return None
        
        context = self._positions[position_id]
        config = self.state_configs.get(context.current_state)
        
        if config and config.max_duration_hours:
            if context.time_in_state_hours > config.max_duration_hours:
                return (
                    f"Position {position_id} in {context.current_state.value} "
                    f"for {context.time_in_state_hours:.1f}h "
                    f"(max: {config.max_duration_hours}h)"
                )
        
        return None
    
    def get_position(self, position_id: str) -> Optional[PositionContext]:
        """Get position context.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            PositionContext or None.
        """
        return self._positions.get(position_id)
    
    def get_positions_by_state(
        self,
        state: PositionState,
    ) -> List[PositionContext]:
        """Get all positions in a specific state.
        
        Args:
            state: State to filter by.
            
        Returns:
            List of positions in that state.
        """
        return [
            ctx for ctx in self._positions.values()
            if ctx.current_state == state
        ]
    
    def get_active_positions(self) -> List[PositionContext]:
        """Get all active (non-closed) positions.
        
        Returns:
            List of active positions.
        """
        closed_states = {PositionState.CLOSED}
        return [
            ctx for ctx in self._positions.values()
            if ctx.current_state not in closed_states
        ]
    
    def get_transition_history(
        self,
        position_id: str,
    ) -> List[StateTransition]:
        """Get transition history for a position.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            List of transitions.
        """
        return self._history.get(position_id, [])
    
    def get_allowed_transitions(
        self,
        position_id: str,
    ) -> List[Tuple[PositionState, List[TransitionTrigger]]]:
        """Get allowed transitions from current state.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            List of (target_state, possible_triggers) tuples.
        """
        if position_id not in self._positions:
            return []
        
        context = self._positions[position_id]
        config = self.state_configs.get(context.current_state)
        
        if not config:
            return []
        
        result = []
        for target_state in config.allowed_transitions:
            # Find triggers that lead to this state
            triggers = [
                trigger for trigger in TransitionTrigger
                if self._infer_target_state(context.current_state, trigger) == target_state
            ]
            result.append((target_state, triggers))
        
        return result
    
    def generate_status_report(self, position_id: str) -> Dict:
        """Generate a status report for a position.
        
        Args:
            position_id: Position identifier.
            
        Returns:
            Status report dictionary.
        """
        if position_id not in self._positions:
            return {"error": "Position not found"}
        
        context = self._positions[position_id]
        config = self.state_configs.get(context.current_state)
        history = self._history.get(position_id, [])
        
        return {
            "position_id": position_id,
            "market_id": context.market_id,
            "side": context.side,
            "current_state": context.current_state.value,
            "time_in_state_hours": context.time_in_state_hours,
            "max_duration_hours": config.max_duration_hours if config else None,
            "fill_percentage": context.fill_percentage,
            "current_size": str(context.current_size),
            "target_size": str(context.target_size),
            "unrealized_pnl": str(context.unrealized_pnl),
            "realized_pnl": str(context.realized_pnl),
            "is_profitable": context.is_profitable,
            "active_risk_controls": config.risk_controls if config else [],
            "allowed_next_states": [s.value for s in config.allowed_transitions] if config else [],
            "transition_count": len(history),
            "entry_reason": context.entry_reason,
            "notes": context.notes[-5:],  # Last 5 notes
        }


# Convenience function for common workflow
def create_standard_state_machine() -> PortfolioStateMachine:
    """Create a standard portfolio state machine with default configuration.
    
    Returns:
        Configured PortfolioStateMachine.
    """
    return PortfolioStateMachine()
