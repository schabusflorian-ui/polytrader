"""
Stable Regime Provider - Reduces whipsaw from noisy regime classification.

Only confirms a regime change after the new regime has been observed for a
minimum time window (e.g. 15 minutes) or N consecutive scorer runs.
Strategies and mixin can use get_stable_regime() instead of raw scorer.identify_market_regime().
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Union

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class StableRegimeState:
    """Per-market state for stable regime."""

    confirmed_regime: Optional[str] = None
    candidate_regime: Optional[str] = None
    candidate_start: Optional[datetime] = None
    candidate_count: int = 0


class StableRegimeProvider:
    """
    Returns a stable market regime: only change when the new regime has been
    observed for min_confirmation_minutes and at least min_consecutive_runs.
    """

    def __init__(
        self,
        min_confirmation_minutes: float = 15.0,
        min_consecutive_runs: int = 3,
    ):
        """
        Args:
            min_confirmation_minutes: Minimum time (minutes) the new regime must be observed.
            min_consecutive_runs: Minimum number of consecutive scorer runs with same regime.
        """
        self.min_confirmation_minutes = min_confirmation_minutes
        self.min_consecutive_runs = min_consecutive_runs
        self._state: dict[str, StableRegimeState] = {}

    def get_stable_regime(
        self,
        market_id: str,
        current_regime: Union["MarketRegime", str],  # noqa: F821
        timestamp: Optional[datetime] = None,
    ) -> str:
        """
        Return the stable regime for this market. Only transitions to a new
        regime after it has been observed for min_confirmation_minutes and
        at least min_consecutive_runs.

        Args:
            market_id: Market identifier.
            current_regime: Raw regime from scorer.identify_market_regime().
            timestamp: Observation time (default: now).

        Returns:
            Stable regime string (same format as MarketRegime.value).
        """
        now = timestamp or datetime.now(timezone.utc)
        current_str = (
            current_regime.value
            if hasattr(current_regime, "value")
            else str(current_regime)
        )
        state = self._state.get(market_id)
        if state is None:
            state = StableRegimeState(
                confirmed_regime=current_str,
                candidate_regime=current_str,
                candidate_start=now,
                candidate_count=1,
            )
            self._state[market_id] = state
            return current_str

        if current_str == state.candidate_regime:
            state.candidate_count += 1
        else:
            state.candidate_regime = current_str
            state.candidate_start = now
            state.candidate_count = 1

        # Check if we can confirm the candidate
        if state.candidate_start is None:
            return state.confirmed_regime or current_str

        elapsed_minutes = (now - state.candidate_start).total_seconds() / 60.0
        run_long_enough = (
            state.candidate_count >= self.min_consecutive_runs
            and elapsed_minutes >= self.min_confirmation_minutes
        )
        if run_long_enough and state.candidate_regime is not None:
            if state.confirmed_regime != state.candidate_regime:
                logger.info(
                    "stable_regime_confirmed",
                    market_id=market_id,
                    old_regime=state.confirmed_regime,
                    new_regime=state.candidate_regime,
                    elapsed_minutes=round(elapsed_minutes, 1),
                    consecutive_runs=state.candidate_count,
                )
            state.confirmed_regime = state.candidate_regime

        return state.confirmed_regime or current_str

    def get_confirmed_regime(self, market_id: str) -> Optional[str]:
        """Return the last confirmed stable regime for the market, or None."""
        state = self._state.get(market_id)
        return state.confirmed_regime if state else None

    def reset_market(self, market_id: str) -> None:
        """Clear stable state for one market (e.g. for testing)."""
        self._state.pop(market_id, None)
