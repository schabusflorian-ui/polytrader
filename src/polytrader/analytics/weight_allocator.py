"""
Strategy Weight Allocator - Allocate capital across strategies based on IC and Sharpe.

Dynamically allocates capital to strategies proportional to their
predictive power (IC) and risk-adjusted returns (Sharpe).
"""

from __future__ import annotations

from typing import Dict

from polytrader.core.logging import get_logger
from polytrader.analytics.strategy_selector import StrategyStatus

logger = get_logger(__name__)


class StrategyWeightAllocator:
    """
    Allocates capital across strategies based on performance.
    
    Formula: weight_i = (IC_i * Sharpe_i) / Σ(IC_j * Sharpe_j)
    
    Simple heuristic that allocates more to strategies with both
    high predictive power (IC) and good risk-adjusted returns (Sharpe).
    """
    
    def __init__(
        self,
        min_allocation: float = 0.05,
        max_allocation: float = 0.50,
        use_sharpe: bool = True,
        use_icir_weighting: bool = False,
        use_decay_weighting: bool = False,
    ):
        """Initialize weight allocator.
        
        Args:
            min_allocation: Minimum allocation to any active strategy (default 5%).
            max_allocation: Maximum allocation to any single strategy (default 50%).
            use_sharpe: Whether to include Sharpe in weight calculation (default True).
            use_icir_weighting: Weight by ICIR (IC stability) instead of raw IC.
            use_decay_weighting: Use decay-weighted IC (more weight to recent performance).
        """
        self.min_allocation = min_allocation
        self.max_allocation = max_allocation
        self.use_sharpe = use_sharpe
        self.use_icir_weighting = use_icir_weighting
        self.use_decay_weighting = use_decay_weighting
    
    def calculate_weights(
        self,
        strategy_statuses: dict[str, StrategyStatus],
        icir_values: dict[str, float] = None,
        decay_weighted_ic: dict[str, float] = None,
    ) -> dict[str, float]:
        """Calculate capital allocation weights for each strategy.
        
        Args:
            strategy_statuses: Dictionary of strategy statuses.
            icir_values: Optional ICIR (IC stability) values per strategy.
            decay_weighted_ic: Optional decay-weighted IC values per strategy.
        
        Returns:
            Dictionary mapping strategy_name -> weight (weights sum to 1.0).
        """
        # Filter to active strategies only
        active_strategies = {
            name: status
            for name, status in strategy_statuses.items()
            if status.is_active()
        }
        
        if not active_strategies:
            logger.warning("no_active_strategies_for_allocation")
            return {}
        
        # Calculate raw scores
        scores = {}
        for name, status in active_strategies.items():
            # Determine base IC to use
            if self.use_decay_weighting and decay_weighted_ic and name in decay_weighted_ic:
                # Use decay-weighted IC (recent performance matters more)
                ic = max(0.0, decay_weighted_ic[name])
                logger.debug(
                    "using_decay_weighted_ic",
                    strategy=name,
                    decay_ic=ic,
                    standard_ic=status.ic,
                )
            elif self.use_icir_weighting and icir_values and name in icir_values:
                # Use ICIR (IC stability) instead of raw IC
                icir = max(0.0, icir_values[name])
                # Scale ICIR to similar magnitude as IC for weighting
                # Typical ICIR range: 0.2-1.0, typical IC range: 0.03-0.15
                # Scale factor: ~0.1
                ic = icir * 0.1
                logger.debug(
                    "using_icir_weighting",
                    strategy=name,
                    icir=icir,
                    scaled_ic=ic,
                    standard_ic=status.ic,
                )
            else:
                # Use standard IC
                ic = max(0.0, status.ic)
            
            # Optionally multiply by Sharpe
            if self.use_sharpe:
                sharpe = max(0.0, status.sharpe)
                score = ic * sharpe
            else:
                score = ic
            
            scores[name] = score
        
        total_score = sum(scores.values())
        
        if total_score == 0:
            # Equal weight fallback if all scores are 0
            logger.info("all_strategy_scores_zero_using_equal_weight")
            equal_weight = 1.0 / len(active_strategies)
            return {name: equal_weight for name in active_strategies}
        
        # Normalize to get raw weights
        raw_weights = {
            name: score / total_score
            for name, score in scores.items()
        }
        
        # Apply min/max constraints iteratively
        # This is tricky: after constraining and renormalizing, weights can exceed max again
        # So we need to iterate until convergence
        constrained_weights = raw_weights.copy()
        max_iterations = 10
        
        for iteration in range(max_iterations):
            # Apply constraints
            needs_adjustment = False
            temp_weights = {}
            
            for name, weight in constrained_weights.items():
                if weight < self.min_allocation:
                    temp_weights[name] = self.min_allocation
                    needs_adjustment = True
                elif weight > self.max_allocation:
                    temp_weights[name] = self.max_allocation
                    needs_adjustment = True
                else:
                    temp_weights[name] = weight
            
            if not needs_adjustment:
                # All weights within bounds, we're done
                constrained_weights = temp_weights
                break
            
            # Renormalize
            total = sum(temp_weights.values())
            if total > 0:
                constrained_weights = {
                    name: weight / total
                    for name, weight in temp_weights.items()
                }
            else:
                # Shouldn't happen, but fallback to equal
                constrained_weights = {
                    name: 1.0 / len(temp_weights)
                    for name in temp_weights
                }
        
        final_weights = constrained_weights
        
        logger.info(
            "strategy_weights_calculated",
            num_strategies=len(final_weights),
            weights={k: f"{v:.2%}" for k, v in final_weights.items()},
        )
        
        return final_weights
    
    def calculate_weights_with_scores(
        self,
        strategy_statuses: dict[str, StrategyStatus],
    ) -> dict[str, dict]:
        """Calculate weights and return detailed scoring.
        
        Args:
            strategy_statuses: Dictionary of strategy statuses.
        
        Returns:
            Dictionary with weights and scoring details.
        """
        # Get weights
        weights = self.calculate_weights(strategy_statuses)
        
        # Build detailed response
        results = {}
        for name, weight in weights.items():
            status = strategy_statuses[name]
            score = max(0.0, status.ic)
            if self.use_sharpe:
                score *= max(0.0, status.sharpe)
            
            results[name] = {
                "weight": weight,
                "ic": status.ic,
                "sharpe": status.sharpe,
                "score": score,
            }
        
        return results
    
    def generate_allocation_report(
        self,
        strategy_statuses: dict[str, StrategyStatus],
        total_capital: float = None,
    ) -> str:
        """Generate human-readable allocation report.
        
        Args:
            strategy_statuses: Dictionary of strategy statuses.
            total_capital: Optional total capital for dollar amounts.
        
        Returns:
            Allocation report string.
        """
        weights = self.calculate_weights(strategy_statuses)
        
        if not weights:
            return "No active strategies to allocate capital."
        
        lines = ["=" * 80]
        lines.append("CAPITAL ALLOCATION REPORT")
        if total_capital:
            lines.append(f"Total Capital: ${total_capital:,.2f}")
        lines.append("=" * 80)
        lines.append("")
        
        # Sort by weight (descending)
        sorted_weights = sorted(
            weights.items(),
            key=lambda x: x[1],
            reverse=True,
        )
        
        for name, weight in sorted_weights:
            status = strategy_statuses[name]
            
            lines.append(f"Strategy: {name}")
            lines.append(f"  Allocation: {weight:.1%}")
            
            if total_capital:
                capital_allocated = total_capital * weight
                lines.append(f"  Capital:    ${capital_allocated:,.2f}")
            
            lines.append(f"  IC:         {status.ic:.3f}")
            lines.append(f"  Sharpe:     {status.sharpe:.2f}")
            lines.append(f"  Win Rate:   {status.win_rate:.1%}")
            lines.append("")
        
        return "\n".join(lines)
    
    def validate_weights(
        self,
        weights: dict[str, float],
    ) -> tuple[bool, list[str]]:
        """Validate that weights are valid.
        
        Args:
            weights: Dictionary of weights.
        
        Returns:
            Tuple of (is_valid, errors).
        """
        errors = []
        
        # Check sum to 1.0 (within tolerance)
        total = sum(weights.values())
        if abs(total - 1.0) > 0.01:
            errors.append(f"Weights sum to {total:.3f}, not 1.0")
        
        # Check min/max constraints
        for name, weight in weights.items():
            if weight < 0:
                errors.append(f"{name}: negative weight {weight}")
            if weight > self.max_allocation:
                errors.append(f"{name}: exceeds max allocation {weight:.2%} > {self.max_allocation:.2%}")
        
        return len(errors) == 0, errors
