"""
Regime-aware agent controller for automatic strategy switching.

Detects market regime changes and automatically switches agent strategies
based on predefined regime-strategy mappings.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from polytrader.agents.state_manager import get_state_manager
from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.adaptive_parameters import (
    MarketRegime,
    RegimeClassifier,
)

logger = get_logger(__name__)


@dataclass
class RegimeTransition:
    """Details of a regime transition event.

    Captures when and why a regime switch occurred.
    """

    agent_name: str
    from_regime: Optional[str]
    to_regime: str
    strategies_before: list[str]
    strategies_after: list[str]
    transition_time: datetime
    confidence: float
    trigger_reason: str


@dataclass
class RegimeStatus:
    """Current regime status for an agent.

    Contains current regime, detection history, and pending transitions.
    """

    agent_name: str
    current_regime: str
    active_strategies: list[str]
    regime_detections: list[str]  # Last N detections for smoothing
    consecutive_count: int  # Count of consecutive same-regime detections
    transition_pending: bool
    pending_regime: Optional[str]


class RegimeAwareAgentController:
    """Controls agent strategy selection based on market regime.

    Detects regime changes using RegimeClassifier and automatically
    switches agent strategies according to regime-strategy mappings.

    Features:
    - Automatic regime detection from OHLCV data
    - 3-consecutive-detection smoothing to prevent flapping
    - Regime-specific parameter loading
    - Transition history tracking

    Example:
        ```python
        controller = RegimeAwareAgentController()

        # Classify regime and get strategy selection
        status = controller.evaluate_regime(
            agent_name="agent_06",
            ohlcv_bars=recent_bars,
        )

        if status.transition_pending:
            # Transition to new regime
            controller.transition_regime(
                agent_name="agent_06",
                new_regime=status.pending_regime,
            )
        ```
    """

    def __init__(
        self,
        smoothing_window: int = 3,
        lookback_bars: int = 100,
    ):
        """Initialize regime controller.

        Args:
            smoothing_window: Number of consecutive detections required for transition.
            lookback_bars: Number of bars to use for regime classification.
        """
        self.smoothing_window = smoothing_window
        self.state_manager = get_state_manager()
        self.regime_classifier = RegimeClassifier(lookback_bars=lookback_bars)

        # Track recent regime detections per agent
        # Key: agent_name, Value: list of recent MarketRegime detections
        self._detection_history: dict[str, list[MarketRegime]] = {}

        logger.info(
            "regime_controller_initialized",
            smoothing_window=smoothing_window,
            lookback_bars=lookback_bars,
        )

    def evaluate_regime(
        self,
        agent_name: str,
        ohlcv_bars: list,
        market = None,
    ) -> RegimeStatus:
        """Evaluate current regime and determine if transition needed.

        Args:
            agent_name: Agent name.
            ohlcv_bars: List of OHLCV bars for regime classification.
            market: Optional market object for context.

        Returns:
            RegimeStatus with current state and transition recommendation.
        """
        # Load agent deployment state
        state = self.state_manager.load_deployment_state(agent_name)

        if not state:
            logger.warning("no_deployment_state_for_regime_eval", agent_name=agent_name)
            return RegimeStatus(
                agent_name=agent_name,
                current_regime="UNKNOWN",
                active_strategies=[],
                regime_detections=[],
                consecutive_count=0,
                transition_pending=False,
                pending_regime=None,
            )

        current_regime = state.get("current_regime")
        active_strategies = state.get("active_strategy_names", [])
        regime_strategy_map = state.get("regime_strategy_map", {})

        # Classify current regime
        detected_regime = self.regime_classifier.classify_regime(ohlcv_bars, market)
        detected_regime_str = detected_regime.value

        # Update detection history
        if agent_name not in self._detection_history:
            self._detection_history[agent_name] = []

        self._detection_history[agent_name].append(detected_regime)

        # Keep only recent detections
        if len(self._detection_history[agent_name]) > self.smoothing_window * 2:
            self._detection_history[agent_name] = self._detection_history[agent_name][-self.smoothing_window * 2:]

        # Check for consecutive detections
        recent = self._detection_history[agent_name][-self.smoothing_window:]
        consecutive_count = 0

        if len(recent) >= self.smoothing_window:
            if all(r == detected_regime for r in recent):
                consecutive_count = self.smoothing_window
            else:
                # Count how many of the most recent match
                for r in reversed(recent):
                    if r == detected_regime:
                        consecutive_count += 1
                    else:
                        break
        else:
            # Not enough detections yet
            consecutive_count = len([r for r in recent if r == detected_regime])

        # Determine if transition should occur
        transition_pending = False
        pending_regime = None

        if consecutive_count >= self.smoothing_window:
            if detected_regime_str != current_regime:
                # New regime confirmed by smoothing window
                transition_pending = True
                pending_regime = detected_regime_str

                logger.info(
                    "regime_transition_triggered",
                    agent_name=agent_name,
                    from_regime=current_regime,
                    to_regime=pending_regime,
                    consecutive_count=consecutive_count,
                )

        # Get detection history as strings
        detection_strings = [r.value for r in recent]

        return RegimeStatus(
            agent_name=agent_name,
            current_regime=current_regime or "UNKNOWN",
            active_strategies=active_strategies,
            regime_detections=detection_strings,
            consecutive_count=consecutive_count,
            transition_pending=transition_pending,
            pending_regime=pending_regime,
        )

    def transition_regime(
        self,
        agent_name: str,
        new_regime: str,
        confidence: float = 1.0,
        trigger_reason: str = "Consecutive regime detections",
    ) -> bool:
        """Transition agent to new regime.

        Updates deployment state with new regime and activates
        corresponding strategies based on regime-strategy mapping.

        Args:
            agent_name: Agent name.
            new_regime: New regime to transition to.
            confidence: Confidence score for transition (0-1).
            trigger_reason: Reason for transition.

        Returns:
            True if transition successful.
        """
        # Load current state
        state = self.state_manager.load_deployment_state(agent_name)

        if not state:
            logger.error("cannot_transition_no_state", agent_name=agent_name)
            return False

        old_regime = state.get("current_regime")
        old_strategies = state.get("active_strategy_names", [])
        regime_strategy_map = state.get("regime_strategy_map", {})

        # Get strategies for new regime
        new_strategies = regime_strategy_map.get(new_regime, [])

        if not new_strategies:
            logger.warning(
                "no_strategies_for_regime",
                agent_name=agent_name,
                regime=new_regime,
                available_regimes=list(regime_strategy_map.keys()),
            )
            # Keep current strategies if no mapping exists
            new_strategies = old_strategies

        logger.info(
            "transitioning_regime",
            agent_name=agent_name,
            from_regime=old_regime,
            to_regime=new_regime,
            strategies_before=old_strategies,
            strategies_after=new_strategies,
        )

        try:
            # Update deployment state
            self.state_manager.update_deployment_state(
                agent_name=agent_name,
                updates={
                    "current_regime": new_regime,
                    "active_strategy_names": new_strategies,
                },
            )

            # Record transition in history
            self.state_manager.record_regime_transition(
                agent_name=agent_name,
                from_regime=old_regime,
                to_regime=new_regime,
                strategies_before=old_strategies,
                strategies_after=new_strategies,
                confidence=confidence,
                trigger_reason=trigger_reason,
            )

            logger.info(
                "regime_transition_complete",
                agent_name=agent_name,
                new_regime=new_regime,
                new_strategies=new_strategies,
            )

            return True

        except Exception as e:
            logger.error(
                "regime_transition_failed",
                agent_name=agent_name,
                error=str(e),
            )
            return False

    def get_regime_strategies(
        self,
        agent_name: str,
        regime: Optional[str] = None,
    ) -> list[str]:
        """Get strategies for a specific regime.

        Args:
            agent_name: Agent name.
            regime: Regime to get strategies for (uses current if None).

        Returns:
            List of strategy names for the regime.
        """
        state = self.state_manager.load_deployment_state(agent_name)

        if not state:
            return []

        if regime is None:
            regime = state.get("current_regime")

        if not regime:
            return state.get("active_strategy_names", [])

        regime_strategy_map = state.get("regime_strategy_map", {})
        return regime_strategy_map.get(regime, [])

    def load_regime_parameters(
        self,
        agent_name: str,
        strategy_name: str,
        regime: Optional[str] = None,
    ) -> Optional[dict]:
        """Load regime-specific parameters for a strategy.

        Args:
            agent_name: Agent name.
            strategy_name: Strategy name.
            regime: Regime to load parameters for (uses current if None).

        Returns:
            Parameters dict or None if not found.
        """
        state = self.state_manager.load_deployment_state(agent_name)

        if not state:
            return None

        if regime is None:
            regime = state.get("current_regime")

        # Load regime-specific parameters from database
        params = self.state_manager.load_optimal_parameters(
            agent_name=agent_name,
            strategy_name=strategy_name,
            regime=regime,
        )

        if params:
            logger.debug(
                "regime_parameters_loaded",
                agent_name=agent_name,
                strategy_name=strategy_name,
                regime=regime,
            )
        else:
            # Fall back to default parameters
            params = self.state_manager.load_optimal_parameters(
                agent_name=agent_name,
                strategy_name=strategy_name,
                regime=None,  # Load default
            )

            if params:
                logger.debug(
                    "using_default_parameters",
                    agent_name=agent_name,
                    strategy_name=strategy_name,
                )

        return params

    def get_recent_transitions(
        self,
        agent_name: str,
        limit: int = 10,
    ) -> list[dict]:
        """Get recent regime transitions for an agent.

        Args:
            agent_name: Agent name.
            limit: Maximum number of transitions to return.

        Returns:
            List of transition records.
        """
        return self.state_manager.get_recent_regime_transitions(
            agent_name=agent_name,
            limit=limit,
        )


# Global instance
_regime_controller: Optional[RegimeAwareAgentController] = None


def get_regime_controller() -> RegimeAwareAgentController:
    """Get global regime controller instance.

    Returns:
        Singleton RegimeAwareAgentController instance.
    """
    global _regime_controller
    if _regime_controller is None:
        _regime_controller = RegimeAwareAgentController()
    return _regime_controller
