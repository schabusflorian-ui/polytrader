"""
Factor Weight Optimizer - Automatically adjust factor weights based on IC performance.

Gradually adjusts weights toward IC-optimal allocation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import yaml

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class FactorWeightOptimizer:
    """
    Automatically optimize factor weights based on recent IC performance.
    """
    
    def __init__(self, max_adjustment: float = 0.10):
        """
        Initialize weight optimizer.
        
        Args:
            max_adjustment: Maximum weight change per update (0.10 = 10%)
        """
        self.max_adjustment = max_adjustment
        
        logger.info(
            "weight_optimizer_initialized",
            max_adjustment=max_adjustment
        )
    
    def optimize_weights(
        self,
        recent_ics: Dict[str, float],
        current_weights: Dict[str, float],
    ) -> Dict[str, float]:
        """
        Adjust weights proportional to IC performance.
        
        Strategy:
        - If momentum IC increases, increase momentum weight
        - If liquidity IC weakens, decrease liquidity weight
        - Gradually move toward IC-optimal allocation
        
        Args:
            recent_ics: Dictionary of recent factor ICs
            current_weights: Dictionary of current factor weights
        
        Returns:
            Dictionary of optimized factor weights
        """
        logger.info(
            "weight_optimization_started",
            recent_ics=recent_ics,
            current_weights=current_weights
        )
        
        # Calculate IC-based scores (absolute value for ranking)
        ic_scores = {factor: abs(ic) for factor, ic in recent_ics.items()}
        total_score = sum(ic_scores.values())
        
        if total_score == 0:
            logger.warning("no_ic_signal_cannot_optimize")
            return current_weights.copy()
        
        # Calculate ideal weights (proportional to IC strength)
        ideal_weights = {
            factor: score / total_score 
            for factor, score in ic_scores.items()
        }
        
        logger.info(
            "ideal_weights_calculated",
            ideal_weights=ideal_weights
        )
        
        # Gradually adjust current weights toward ideal
        new_weights = {}
        for factor in current_weights:
            current = current_weights[factor]
            ideal = ideal_weights.get(factor, current)
            
            # Calculate adjustment (move toward ideal, capped at max_adjustment)
            difference = ideal - current
            adjustment = difference * min(1.0, self.max_adjustment / abs(difference) if difference != 0 else 0)
            
            new_weight = current + adjustment
            new_weights[factor] = max(0.0, min(1.0, new_weight))
            
            logger.debug(
                "weight_adjusted",
                factor=factor,
                current=f"{current:.3f}",
                ideal=f"{ideal:.3f}",
                adjusted=f"{new_weights[factor]:.3f}",
                change=f"{adjustment:.3f}"
            )
        
        # Normalize to sum to 1.0
        total = sum(new_weights.values())
        if total > 0:
            new_weights = {f: w / total for f, w in new_weights.items()}
        
        logger.info(
            "weight_optimization_completed",
            new_weights=new_weights
        )
        
        return new_weights
    
    def save_weights_to_config(
        self,
        weights: Dict[str, float],
        category: Optional[str] = None,
        backup: bool = True
    ) -> bool:
        """
        Save optimized weights to config file.
        
        Args:
            weights: Dictionary of factor weights
            category: If specified, save as category override
            backup: If True, backup existing config first
        
        Returns:
            True if successful
        """
        config_path = Path(__file__).parent.parent.parent.parent / 'config' / 'factor_analysis.yaml'
        
        try:
            # Backup existing config
            if backup and config_path.exists():
                backup_path = config_path.with_suffix('.yaml.backup')
                import shutil
                shutil.copy(config_path, backup_path)
                logger.info("config_backed_up", backup_path=str(backup_path))
            
            # Load existing config
            with open(config_path) as f:
                config = yaml.safe_load(f)
            
            # Update weights
            if category:
                category_key = category.lower().replace(' ', '-').replace('_', '-')
                if 'factor_weights' not in config:
                    config['factor_weights'] = {}
                if 'category_overrides' not in config['factor_weights']:
                    config['factor_weights']['category_overrides'] = {}
                config['factor_weights']['category_overrides'][category_key] = weights
                logger.info("category_weights_updated", category=category_key, weights=weights)
            else:
                if 'factor_weights' not in config:
                    config['factor_weights'] = {}
                config['factor_weights']['global'] = weights
                logger.info("global_weights_updated", weights=weights)
            
            # Save config
            with open(config_path, 'w') as f:
                yaml.safe_dump(config, f, default_flow_style=False)
            
            logger.info("weights_saved_to_config", path=str(config_path))
            
            return True
        
        except Exception as e:
            logger.error("failed_to_save_weights", error=str(e), exc_info=True)
            return False
    
    def should_update_weights(
        self,
        ic_drift: Dict[str, float],
        drift_threshold: float = 0.15
    ) -> tuple[bool, str]:
        """
        Determine if weights should be updated based on IC drift.
        
        Args:
            ic_drift: Dictionary of IC drift percentages
            drift_threshold: Threshold for triggering update (0.15 = 15%)
        
        Returns:
            (should_update, reason) tuple
        """
        # Check if any factor has significant drift
        max_drift = max((abs(drift) for drift in ic_drift.values()), default=0)
        
        if max_drift > drift_threshold:
            factor_name = max(ic_drift.items(), key=lambda x: abs(x[1]))[0]
            reason = f"{factor_name} IC drift = {ic_drift[factor_name]*100:.1f}% (threshold {drift_threshold*100:.0f}%)"
            logger.info("weight_update_recommended", reason=reason)
            return (True, reason)
        else:
            reason = f"Max drift = {max_drift*100:.1f}% (threshold {drift_threshold*100:.0f}%)"
            logger.info("weights_stable_no_update_needed", reason=reason)
            return (False, reason)


# Optional import
Optional = None
try:
    from typing import Optional
except ImportError:
    pass
