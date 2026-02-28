"""
Multi-Armed Bandit for exploration-exploitation in strategy selection.

Uses Thompson Sampling or Upper Confidence Bound (UCB) algorithms to balance
trying new strategies while exploiting known good ones.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class BanditAlgorithm(Enum):
    """Available bandit algorithms."""
    
    THOMPSON_SAMPLING = "thompson_sampling"
    """Thompson Sampling (Bayesian)."""
    
    UCB = "ucb"
    """Upper Confidence Bound."""


@dataclass
class BanditState:
    """State for a single strategy (bandit arm)."""
    
    strategy_name: str
    """Strategy name."""
    
    alpha: float = 1.0
    """Beta distribution alpha parameter (successes + 1)."""
    
    beta: float = 1.0
    """Beta distribution beta parameter (failures + 1)."""
    
    total_selections: int = 0
    """Total number of times selected."""
    
    successful_outcomes: int = 0
    """Number of successful outcomes."""
    
    last_updated: datetime = None
    """Last update timestamp."""
    
    @property
    def win_rate(self) -> float:
        """Estimated win rate."""
        return self.alpha / (self.alpha + self.beta)
    
    @property
    def uncertainty(self) -> float:
        """Uncertainty in estimate."""
        return np.sqrt(
            (self.alpha * self.beta) /
            ((self.alpha + self.beta) ** 2 * (self.alpha + self.beta + 1))
        )


@dataclass
class SelectionRecord:
    """Record of a strategy selection."""
    
    strategy_name: str
    """Strategy that was selected."""
    
    selection_score: float
    """Score used for selection."""
    
    was_selected: bool
    """Whether this strategy was actually selected."""
    
    outcome: Optional[bool] = None
    """Outcome (success/failure) if selected."""
    
    timestamp: datetime = None
    """Selection timestamp."""


class MultiArmedBandit:
    """
    Multi-Armed Bandit for strategy selection.
    
    Treats each strategy as a "bandit arm" and uses exploration-exploitation
    algorithms to balance trying new strategies with using known good ones.
    
    Features:
    - Thompson Sampling or UCB algorithms
    - Automatic exploration-exploitation balance
    - Adapts to changing strategy performance
    - Tracks selection history
    
    Example:
        ```python
        bandit = MultiArmedBandit(
            strategies=["strategy_a", "strategy_b", "strategy_c"],
            algorithm=BanditAlgorithm.THOMPSON_SAMPLING,
        )
        
        # Select strategy for next trade
        strategy = bandit.select_strategy()
        
        # After trade completes
        bandit.update(strategy_name, was_successful=True)
        ```
    """
    
    def __init__(
        self,
        strategies: list[str],
        algorithm: BanditAlgorithm = BanditAlgorithm.THOMPSON_SAMPLING,
        exploration_rate: float = 0.1,
        database=None,
    ):
        """Initialize multi-armed bandit.
        
        Args:
            strategies: List of strategy names.
            algorithm: Bandit algorithm to use.
            exploration_rate: Exploration rate (for UCB).
            database: Database for persistence.
        """
        self.algorithm = algorithm
        self.exploration_rate = exploration_rate
        self.database = database
        
        # Initialize state for each strategy
        self.states: dict[str, BanditState] = {
            name: BanditState(strategy_name=name)
            for name in strategies
        }
        
        # Selection history
        self.selection_history: list[SelectionRecord] = []
        
        # Total selections across all strategies
        self.total_selections = 0
        
        logger.info(
            "multi_armed_bandit_initialized",
            num_strategies=len(strategies),
            algorithm=algorithm.value,
        )
    
    def select_strategy(self) -> str:
        """Select strategy using bandit algorithm.
        
        Returns:
            Name of selected strategy.
        """
        if self.algorithm == BanditAlgorithm.THOMPSON_SAMPLING:
            strategy_name, score = self._thompson_sampling()
        elif self.algorithm == BanditAlgorithm.UCB:
            strategy_name, score = self._ucb_selection()
        else:
            raise ValueError(f"Unknown algorithm: {self.algorithm}")
        
        # Record selection
        record = SelectionRecord(
            strategy_name=strategy_name,
            selection_score=score,
            was_selected=True,
            timestamp=datetime.now(timezone.utc),
        )
        self.selection_history.append(record)
        
        # Keep history reasonable size
        if len(self.selection_history) > 10000:
            self.selection_history.pop(0)
        
        # Increment selection count
        self.states[strategy_name].total_selections += 1
        self.total_selections += 1
        
        logger.debug(
            "strategy_selected",
            strategy=strategy_name,
            score=score,
            algorithm=self.algorithm.value,
        )
        
        return strategy_name
    
    def _thompson_sampling(self) -> tuple[str, float]:
        """Select strategy using Thompson Sampling.
        
        Returns:
            Tuple of (strategy_name, sampled_score).
        """
        samples = {}
        
        for strategy_name, state in self.states.items():
            # Sample from Beta distribution
            sample = np.random.beta(state.alpha, state.beta)
            samples[strategy_name] = sample
        
        # Select strategy with highest sample
        best_strategy = max(samples.items(), key=lambda x: x[1])
        return best_strategy[0], best_strategy[1]
    
    def _ucb_selection(self) -> tuple[str, float]:
        """Select strategy using Upper Confidence Bound.
        
        Returns:
            Tuple of (strategy_name, ucb_score).
        """
        ucb_scores = {}
        
        for strategy_name, state in self.states.items():
            # UCB formula: mean + c * sqrt(ln(t) / n)
            mean = state.win_rate
            
            if state.total_selections == 0:
                # Haven't tried this strategy yet, give it high priority
                ucb_score = float("inf")
            else:
                exploration_bonus = self.exploration_rate * np.sqrt(
                    np.log(self.total_selections + 1) / state.total_selections
                )
                ucb_score = mean + exploration_bonus
            
            ucb_scores[strategy_name] = ucb_score
        
        # Select strategy with highest UCB score
        best_strategy = max(ucb_scores.items(), key=lambda x: x[1])
        return best_strategy[0], best_strategy[1]
    
    def update(self, strategy_name: str, was_successful: bool) -> None:
        """Update bandit state based on outcome.
        
        Args:
            strategy_name: Strategy that was used.
            was_successful: Whether the trade was successful.
        """
        if strategy_name not in self.states:
            logger.warning(
                "unknown_strategy_update",
                strategy=strategy_name,
            )
            return
        
        state = self.states[strategy_name]
        
        # Update Beta distribution parameters
        if was_successful:
            state.alpha += 1
            state.successful_outcomes += 1
        else:
            state.beta += 1
        
        state.last_updated = datetime.now(timezone.utc)
        
        # Update last selection record
        if self.selection_history and self.selection_history[-1].strategy_name == strategy_name:
            self.selection_history[-1].outcome = was_successful
        
        logger.debug(
            "bandit_updated",
            strategy=strategy_name,
            success=was_successful,
            alpha=state.alpha,
            beta=state.beta,
            win_rate=state.win_rate,
        )
        
        # Persist to database
        if self.database:
            self._save_state_to_db(state)
    
    def add_strategy(self, strategy_name: str) -> None:
        """Add a new strategy to the bandit.
        
        Args:
            strategy_name: Name of new strategy.
        """
        if strategy_name in self.states:
            logger.warning(
                "strategy_already_exists",
                strategy=strategy_name,
            )
            return
        
        self.states[strategy_name] = BanditState(strategy_name=strategy_name)
        
        logger.info(
            "strategy_added_to_bandit",
            strategy=strategy_name,
        )
    
    def remove_strategy(self, strategy_name: str) -> None:
        """Remove a strategy from the bandit.
        
        Args:
            strategy_name: Name of strategy to remove.
        """
        if strategy_name not in self.states:
            logger.warning(
                "strategy_not_found",
                strategy=strategy_name,
            )
            return
        
        del self.states[strategy_name]
        
        logger.info(
            "strategy_removed_from_bandit",
            strategy=strategy_name,
        )
    
    def get_state(self, strategy_name: str) -> Optional[BanditState]:
        """Get bandit state for a strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            BanditState or None if not found.
        """
        return self.states.get(strategy_name)
    
    def get_all_states(self) -> dict[str, BanditState]:
        """Get all bandit states.
        
        Returns:
            Dictionary mapping strategy names to BanditState.
        """
        return self.states.copy()
    
    def get_strategy_rankings(self) -> list[tuple[str, float]]:
        """Get strategies ranked by estimated win rate.
        
        Returns:
            List of (strategy_name, win_rate) tuples, sorted by win rate descending.
        """
        rankings = [
            (name, state.win_rate)
            for name, state in self.states.items()
        ]
        rankings.sort(key=lambda x: x[1], reverse=True)
        return rankings
    
    def reset_strategy(self, strategy_name: str) -> None:
        """Reset bandit state for a strategy.
        
        Args:
            strategy_name: Strategy name.
        """
        if strategy_name not in self.states:
            logger.warning(
                "strategy_not_found",
                strategy=strategy_name,
            )
            return
        
        self.states[strategy_name] = BanditState(strategy_name=strategy_name)
        
        logger.info(
            "strategy_bandit_state_reset",
            strategy=strategy_name,
        )
    
    def _save_state_to_db(self, state: BanditState) -> None:
        """Save bandit state to database.
        
        Args:
            state: BanditState to save.
        """
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                # Upsert bandit state
                session.execute(
                    """
                    INSERT OR REPLACE INTO bandit_state (
                        strategy_name, alpha, beta, total_selections,
                        successful_outcomes, last_updated
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        state.strategy_name,
                        state.alpha,
                        state.beta,
                        state.total_selections,
                        state.successful_outcomes,
                        state.last_updated,
                    ),
                )
                session.commit()
        except Exception as e:
            logger.error(
                "save_bandit_state_failed",
                strategy=state.strategy_name,
                error=str(e),
            )
    
    def load_from_db(self) -> None:
        """Load bandit states from database."""
        if not self.database:
            return
        
        try:
            with self.database.session() as session:
                rows = session.execute(
                    """
                    SELECT strategy_name, alpha, beta, total_selections,
                           successful_outcomes, last_updated
                    FROM bandit_state
                    """
                ).fetchall()
                
                for row in rows:
                    strategy_name = row[0]
                    if strategy_name in self.states:
                        self.states[strategy_name] = BanditState(
                            strategy_name=strategy_name,
                            alpha=row[1],
                            beta=row[2],
                            total_selections=row[3],
                            successful_outcomes=row[4],
                            last_updated=row[5],
                        )
                
                logger.info(
                    "bandit_states_loaded",
                    num_states=len(rows),
                )
        except Exception as e:
            logger.error(
                "load_bandit_states_failed",
                error=str(e),
            )
