"""
Constraint enforcement for Kelly bet sizing.

Enforces risk limits and constraints on bet sizes including per-bet limits,
total exposure limits, correlation caps, and drawdown-based reductions.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

import numpy as np

from polytrader.core.exceptions import RiskLimitExceededError, ValidationError
from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix

if TYPE_CHECKING:
    from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager

logger = get_logger(__name__)


@dataclass
class ConstraintResult:
    """Result of constraint enforcement."""

    adjusted_fractions: np.ndarray
    """Adjusted Kelly fractions after constraint enforcement."""
    
    violations: list[str]
    """List of constraint violations that were applied."""
    
    warnings: list[str]
    """Warnings about constraint enforcement."""


class ConstraintEnforcer:
    """Enforce risk limits and constraints on bet sizes.
    
    Applies multiple constraint types:
    - Per-bet maximum fraction
    - Total exposure limit
    - Correlation-based exposure caps
    - Drawdown-based position reduction
    - Integration with RiskManager limits
    """

    def __init__(
        self,
        config: KellyConfig,
        risk_manager: Optional["PolymarketRiskManager"] = None,
    ):
        """Initialize constraint enforcer.
        
        Args:
            config: Kelly configuration.
            risk_manager: Optional risk manager for additional checks.
        """
        self.config = config
        self.risk_manager = risk_manager

    def enforce_constraints(
        self,
        kelly_fractions: np.ndarray,
        active_bets: list[ActiveBet],
        account_equity: Decimal,
        correlation_matrix: Optional[CorrelationMatrix] = None,
        current_drawdown: float = 0.0,
    ) -> ConstraintResult:
        """Enforce all constraints on Kelly fractions.
        
        Args:
            kelly_fractions: Array of Kelly fractions (one per bet).
            active_bets: List of active bets.
            account_equity: Current account equity.
            correlation_matrix: Optional correlation matrix.
            current_drawdown: Current drawdown [0.0, 1.0].
        
        Returns:
            Constraint result with adjusted fractions and violations.
        """
        if len(kelly_fractions) != len(active_bets):
            raise ValidationError(
                f"Length mismatch: {len(kelly_fractions)} fractions vs "
                f"{len(active_bets)} bets",
                context={
                    "fractions_count": str(len(kelly_fractions)),
                    "bets_count": str(len(active_bets)),
                },
            )
        
        adjusted = kelly_fractions.copy()
        violations = []
        warnings = []
        
        # 1. Per-bet maximum
        adjusted, per_bet_violations = self._enforce_per_bet_max(adjusted)
        violations.extend(per_bet_violations)
        
        # 2. Total exposure limit
        adjusted, total_violations = self._enforce_total_exposure(
            adjusted, active_bets, account_equity
        )
        violations.extend(total_violations)
        
        # 3. Correlation-based caps
        if correlation_matrix is not None:
            adjusted_before_corr = adjusted.copy()
            adjusted, corr_violations = self._enforce_correlation_caps(
                adjusted, active_bets, correlation_matrix, account_equity
            )
            violations.extend(corr_violations)
            
            if len(corr_violations) > 0:
                logger.debug(
                    "correlation_constraints_applied",
                    violations=len(corr_violations),
                    total_before=float(np.sum(adjusted_before_corr)),
                    total_after=float(np.sum(adjusted)),
                    reduction_pct=((np.sum(adjusted_before_corr) - np.sum(adjusted)) / np.sum(adjusted_before_corr) * 100) if np.sum(adjusted_before_corr) > 0 else 0,
                )
        
        # 4. Drawdown-based reduction
        if current_drawdown > 0:
            adjusted, dd_violations = self._enforce_drawdown_reduction(
                adjusted, current_drawdown
            )
            violations.extend(dd_violations)
        
        # 5. Risk manager integration (lazy import to avoid DB model loading)
        if self.risk_manager:
            # Lazy import to avoid loading database models during test collection
            from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager
            adjusted, rm_violations, rm_warnings = self._enforce_risk_manager(
                adjusted, active_bets, account_equity
            )
            violations.extend(rm_violations)
            warnings.extend(rm_warnings)
        
        # Ensure non-negative
        adjusted = np.maximum(adjusted, 0.0)
        
        logger.debug(
            "constraints_enforced",
            original_total=float(np.sum(kelly_fractions)),
            adjusted_total=float(np.sum(adjusted)),
            violations=len(violations),
        )
        
        return ConstraintResult(
            adjusted_fractions=adjusted,
            violations=violations,
            warnings=warnings,
        )

    def _enforce_per_bet_max(
        self, fractions: np.ndarray
    ) -> tuple[np.ndarray, list[str]]:
        """Enforce per-bet maximum fraction.
        
        Args:
            fractions: Kelly fractions.
        
        Returns:
            Tuple of (adjusted fractions, violations).
        """
        max_fraction = self.config.max_bet_fraction
        violations = []
        
        capped = np.minimum(fractions, max_fraction)
        
        for i, (original, capped_val) in enumerate(zip(fractions, capped)):
            if original > max_fraction:
                violations.append(
                    f"Bet {i}: {original:.4f} capped to {max_fraction:.4f}"
                )
        
        return capped, violations

    def _enforce_total_exposure(
        self,
        fractions: np.ndarray,
        active_bets: list[ActiveBet],
        account_equity: Decimal,
    ) -> tuple[np.ndarray, list[str]]:
        """Enforce total exposure limit.
        
        Args:
            fractions: Kelly fractions.
            active_bets: Active bets.
            account_equity: Account equity.
        
        Returns:
            Tuple of (adjusted fractions, violations).
        """
        max_total = self.config.max_total_exposure
        total_fraction = float(np.sum(fractions))
        violations = []
        
        if total_fraction <= max_total:
            return fractions, violations
        
        # Scale down proportionally
        scale_factor = max_total / total_fraction
        adjusted = fractions * scale_factor
        
        violations.append(
            f"Total exposure {total_fraction:.4f} exceeds {max_total:.4f}, "
            f"scaled by {scale_factor:.4f}"
        )
        
        return adjusted, violations

    def _enforce_correlation_caps(
        self,
        fractions: np.ndarray,
        active_bets: list[ActiveBet],
        correlation_matrix: CorrelationMatrix,
        account_equity: Decimal,
    ) -> tuple[np.ndarray, list[str]]:
        """Enforce correlation-based exposure caps.
        
        Reduces exposure to highly correlated bets to avoid over-concentration.
        
        Args:
            fractions: Kelly fractions.
            active_bets: Active bets.
            correlation_matrix: Correlation matrix.
            account_equity: Account equity.
        
        Returns:
            Tuple of (adjusted fractions, violations).
        """
        violations = []
        adjusted = fractions.copy()
        
        # For each bet, check correlation with others
        # If highly correlated (>0.7), reduce combined exposure
        high_corr_threshold = 0.7
        max_correlated_exposure = 0.15  # Max 15% in highly correlated bets
        
        for i, bet1 in enumerate(active_bets):
            correlated_exposure = fractions[i]
            
            # Sum exposure to highly correlated bets
            for j, bet2 in enumerate(active_bets):
                if i == j:
                    continue
                
                corr = correlation_matrix.get_correlation(bet1.bet_id, bet2.bet_id)
                if corr > high_corr_threshold:
                    correlated_exposure += fractions[j]
            
            # If correlated exposure exceeds limit, scale down
            if correlated_exposure > max_correlated_exposure:
                scale = max_correlated_exposure / correlated_exposure
                adjusted[i] *= scale
                violations.append(
                    f"Bet {i} ({bet1.bet_id}): correlated exposure "
                    f"{correlated_exposure:.4f} exceeds {max_correlated_exposure:.4f}"
                )
        
        return adjusted, violations

    def _enforce_drawdown_reduction(
        self, fractions: np.ndarray, current_drawdown: float
    ) -> tuple[np.ndarray, list[str]]:
        """Enforce drawdown-based position reduction.
        
        Args:
            fractions: Kelly fractions.
            current_drawdown: Current drawdown.
        
        Returns:
            Tuple of (adjusted fractions, violations).
        """
        violations = []
        
        if current_drawdown <= 0:
            return fractions, violations
        
        # Reduce positions proportionally to drawdown
        # More aggressive reduction as drawdown increases
        max_dd = self.config.max_drawdown_threshold
        
        if max_dd <= 0:
            return fractions, violations
        
        # Reduction factor: more reduction as we approach max drawdown
        reduction_factor = 1.0 - (current_drawdown / max_dd) * 0.5  # Max 50% reduction
        reduction_factor = max(0.5, reduction_factor)  # Minimum 50% of original
        
        adjusted = fractions * reduction_factor
        
        if reduction_factor < 1.0:
            violations.append(
                f"Drawdown {current_drawdown:.2%} triggers {reduction_factor:.2%} "
                f"position reduction"
            )
        
        return adjusted, violations

    def _enforce_risk_manager(
        self,
        fractions: np.ndarray,
        active_bets: list[ActiveBet],
        account_equity: Decimal,
    ) -> tuple[np.ndarray, list[str], list[str]]:
        """Enforce RiskManager constraints.
        
        Args:
            fractions: Kelly fractions.
            active_bets: Active bets.
            account_equity: Account equity.
        
        Returns:
            Tuple of (adjusted fractions, violations, warnings).
        """
        violations = []
        warnings = []
        adjusted = fractions.copy()
        
        if not self.risk_manager:
            return adjusted, violations, warnings
        
        # Check each bet against risk manager limits
        for i, bet in enumerate(active_bets):
            position_size = Decimal(str(fractions[i] * float(account_equity)))
            
            try:
                # Check position limits
                self.risk_manager.check_position_limits(
                    market_id=bet.market_id,
                    outcome_id=bet.outcome_id,
                    new_position_size=position_size,
                )
                
                # Check category exposure if category exists
                if bet.category:
                    self.risk_manager.check_category_exposure(
                        category=bet.category,
                        new_position_size=position_size,
                    )
            except Exception as e:
                # Risk manager rejected, reduce to zero
                warnings.append(
                    f"Bet {i} ({bet.bet_id}): RiskManager rejected: {str(e)}"
                )
                adjusted[i] = 0.0
                violations.append(f"Bet {i}: RiskManager constraint violation")
        
        return adjusted, violations, warnings
