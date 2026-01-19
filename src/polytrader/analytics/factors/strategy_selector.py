"""
Factor-Based Strategy Selector for Polymarket.

Selects strategies based on their factor-adjusted alpha.
Identifies strategies that generate returns NOT explained by common factors.

Adapted from Agent 14 prompt.
"""

from __future__ import annotations

import logging
from typing import Dict, List

import numpy as np

from polytrader.analytics.factors.regression_engine import (
    FactorExposure,
    FactorRegressionEngine,
)
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class FactorBasedStrategySelector:
    """
    Selects strategies based on their factor-adjusted alpha.
    
    Goal: Find strategies that generate returns NOT explained by common factors.
    This helps identify genuine alpha sources vs. strategies that simply
    capture known factor exposures (e.g., momentum, liquidity).
    """

    def __init__(
        self,
        regression_engine: FactorRegressionEngine,
        min_alpha: float = 0.02,  # 2% annualized alpha threshold
        min_r_squared: float = 0.0,  # No minimum R² by default
        max_factor_exposure: float = 1.5,  # Maximum beta for any single factor
    ):
        """
        Initialize the strategy selector.
        
        Args:
            regression_engine: FactorRegressionEngine instance
            min_alpha: Minimum annualized alpha to select strategy
            min_r_squared: Minimum R² (goodness of fit)
            max_factor_exposure: Maximum absolute beta for any factor
        """
        self.regression = regression_engine
        self.min_alpha = min_alpha
        self.min_r_squared = min_r_squared
        self.max_factor_exposure = max_factor_exposure
        self.logger = logger

    async def evaluate_strategy_alpha(
        self,
        strategy_name: str,
        strategy_returns: np.ndarray,
        factor_returns: Dict[str, np.ndarray],
    ) -> FactorExposure:
        """
        Estimate factor-adjusted alpha for a strategy.
        
        Args:
            strategy_name: Strategy identifier
            strategy_returns: Time series of strategy returns
            factor_returns: Dictionary of factor return time series
            
        Returns:
            FactorExposure with alpha and factor betas
        """
        exposure = await self.regression.estimate_factor_exposures(
            market_id=strategy_name,  # Use strategy_name as market_id
            market_returns=strategy_returns,
            factor_returns=factor_returns,
        )
        
        if exposure is None:
            self.logger.warning(
                "strategy_evaluation_failed",
                strategy=strategy_name,
                reason="insufficient_data",
            )
            # Return a default exposure with zero alpha
            return FactorExposure(
                market_id=strategy_name,
                factor_betas={fname: 0.0 for fname in factor_returns.keys()},
                r_squared=0.0,
                alpha=0.0,
                residual_vol=0.0,
                information_ratio=0.0,
                observations=len(strategy_returns),
            )
        
        self.logger.info(
            "strategy_factor_analysis",
            strategy=strategy_name,
            alpha=exposure.alpha,
            alpha_pct=f"{exposure.alpha * 100:.2f}%",
            r_squared=exposure.r_squared,
            information_ratio=exposure.information_ratio,
            betas={
                fname: f"{beta:.3f}"
                for fname, beta in exposure.factor_betas.items()
            },
        )
        
        return exposure

    def select_strategies_by_alpha(
        self,
        strategy_exposures: Dict[str, FactorExposure],
    ) -> List[str]:
        """
        Select strategies with significant positive alpha.
        
        Filters strategies based on:
        1. Alpha > min_alpha
        2. R² > min_r_squared (if set)
        3. No single factor exposure > max_factor_exposure (if set)
        
        Args:
            strategy_exposures: Dictionary mapping strategy name to FactorExposure
            
        Returns:
            List of selected strategy names, sorted by alpha (descending)
        """
        selected = []
        rejected = []
        
        for strategy_name, exposure in strategy_exposures.items():
            # Check alpha threshold
            if exposure.alpha < self.min_alpha:
                rejected.append({
                    'strategy': strategy_name,
                    'reason': 'alpha_too_low',
                    'alpha': exposure.alpha,
                })
                continue
            
            # Check R² threshold
            if exposure.r_squared < self.min_r_squared:
                rejected.append({
                    'strategy': strategy_name,
                    'reason': 'r_squared_too_low',
                    'r_squared': exposure.r_squared,
                })
                continue
            
            # Check factor exposures
            if self.max_factor_exposure is not None:
                max_beta = max(abs(beta) for beta in exposure.factor_betas.values())
                if max_beta > self.max_factor_exposure:
                    rejected.append({
                        'strategy': strategy_name,
                        'reason': 'excessive_factor_exposure',
                        'max_beta': max_beta,
                    })
                    continue
            
            # Strategy passed all filters
            selected.append((strategy_name, exposure.alpha))
            
            self.logger.info(
                "strategy_selected_alpha",
                strategy=strategy_name,
                alpha=exposure.alpha,
                alpha_pct=f"{exposure.alpha * 100:.2f}%",
                information_ratio=exposure.information_ratio,
            )
        
        # Log rejected strategies
        for rejection in rejected:
            self.logger.info(
                "strategy_rejected",
                **rejection,
            )
        
        # Sort by alpha (descending)
        selected.sort(key=lambda x: x[1], reverse=True)
        
        # Return just the strategy names
        return [name for name, _ in selected]

    def rank_strategies(
        self,
        strategy_exposures: Dict[str, FactorExposure],
        metric: str = "alpha",
    ) -> List[tuple[str, float]]:
        """
        Rank strategies by a specific metric.
        
        Args:
            strategy_exposures: Dictionary mapping strategy name to FactorExposure
            metric: Metric to rank by ('alpha', 'information_ratio', 'r_squared')
            
        Returns:
            List of (strategy_name, metric_value) tuples, sorted descending
        """
        rankings = []
        
        for strategy_name, exposure in strategy_exposures.items():
            if metric == "alpha":
                value = exposure.alpha
            elif metric == "information_ratio":
                value = exposure.information_ratio
            elif metric == "r_squared":
                value = exposure.r_squared
            else:
                raise ValueError(f"Unknown metric: {metric}")
            
            rankings.append((strategy_name, value))
        
        # Sort descending
        rankings.sort(key=lambda x: x[1], reverse=True)
        
        return rankings

    def analyze_factor_concentration(
        self,
        strategy_exposures: Dict[str, FactorExposure],
    ) -> Dict:
        """
        Analyze factor concentration across selected strategies.
        
        Identifies if multiple strategies are betting on the same factors,
        which could indicate crowding or lack of diversification.
        
        Args:
            strategy_exposures: Dictionary mapping strategy name to FactorExposure
            
        Returns:
            Dictionary with factor concentration analysis
        """
        if len(strategy_exposures) == 0:
            return {
                'factor_exposures': {},
                'concentration_risk': 'unknown',
                'dominant_factors': [],
            }
        
        # Aggregate factor exposures across all strategies
        factor_names = list(next(iter(strategy_exposures.values())).factor_betas.keys())
        
        factor_exposures = {fname: [] for fname in factor_names}
        
        for exposure in strategy_exposures.values():
            for fname in factor_names:
                factor_exposures[fname].append(exposure.factor_betas[fname])
        
        # Calculate statistics for each factor
        factor_stats = {}
        for fname, betas in factor_exposures.items():
            betas_array = np.array(betas)
            factor_stats[fname] = {
                'mean': float(np.mean(betas_array)),
                'std': float(np.std(betas_array)),
                'abs_mean': float(np.mean(np.abs(betas_array))),
                'max_abs': float(np.max(np.abs(betas_array))),
            }
        
        # Identify dominant factors (highest average absolute exposure)
        dominant_factors = sorted(
            factor_stats.items(),
            key=lambda x: x[1]['abs_mean'],
            reverse=True,
        )[:3]
        
        # Assess concentration risk
        max_exposure = max(stat['abs_mean'] for stat in factor_stats.values())
        
        if max_exposure > 1.0:
            concentration_risk = 'HIGH'
        elif max_exposure > 0.5:
            concentration_risk = 'MODERATE'
        else:
            concentration_risk = 'LOW'
        
        self.logger.info(
            "factor_concentration_analysis",
            concentration_risk=concentration_risk,
            dominant_factors=[{
                'factor': fname,
                'mean_exposure': stats['abs_mean'],
            } for fname, stats in dominant_factors],
        )
        
        return {
            'factor_exposures': factor_stats,
            'concentration_risk': concentration_risk,
            'dominant_factors': [
                {
                    'factor': fname,
                    'mean_exposure': stats['abs_mean'],
                    'max_exposure': stats['max_abs'],
                }
                for fname, stats in dominant_factors
            ],
        }

    def diversification_score(
        self,
        strategy_exposures: Dict[str, FactorExposure],
    ) -> float:
        """
        Calculate a diversification score for the strategy portfolio.
        
        Higher score = better diversification across factors.
        
        Args:
            strategy_exposures: Dictionary mapping strategy name to FactorExposure
            
        Returns:
            Diversification score (0-100)
        """
        if len(strategy_exposures) == 0:
            return 0.0
        
        # Get factor concentration
        analysis = self.analyze_factor_concentration(strategy_exposures)
        
        # Penalize high concentration
        factor_stats = analysis['factor_exposures']
        
        # Calculate Herfindahl index for factor exposures
        total_exposure = sum(stat['abs_mean'] for stat in factor_stats.values())
        
        if total_exposure == 0:
            return 100.0  # Perfect diversification (no exposures)
        
        # Normalized squared exposures
        herfindahl = sum(
            (stat['abs_mean'] / total_exposure) ** 2
            for stat in factor_stats.values()
        )
        
        # Convert to diversification score (inverse of Herfindahl)
        # H = 1 (concentrated) -> score = 0
        # H = 1/n (perfectly diversified) -> score = 100
        n_factors = len(factor_stats)
        min_herfindahl = 1.0 / n_factors
        
        if herfindahl >= 1.0:
            return 0.0
        
        score = ((1.0 - herfindahl) / (1.0 - min_herfindahl)) * 100
        
        return max(0.0, min(100.0, score))

    def get_alpha_summary(
        self,
        strategy_exposures: Dict[str, FactorExposure],
    ) -> Dict:
        """
        Get summary statistics for strategy alphas.
        
        Args:
            strategy_exposures: Dictionary mapping strategy name to FactorExposure
            
        Returns:
            Dictionary with alpha summary statistics
        """
        if len(strategy_exposures) == 0:
            return {
                'count': 0,
                'mean_alpha': 0.0,
                'median_alpha': 0.0,
                'positive_count': 0,
                'negative_count': 0,
            }
        
        alphas = [exp.alpha for exp in strategy_exposures.values()]
        alphas_array = np.array(alphas)
        
        return {
            'count': len(alphas),
            'mean_alpha': float(np.mean(alphas_array)),
            'median_alpha': float(np.median(alphas_array)),
            'std_alpha': float(np.std(alphas_array)),
            'min_alpha': float(np.min(alphas_array)),
            'max_alpha': float(np.max(alphas_array)),
            'positive_count': int(np.sum(alphas_array > 0)),
            'negative_count': int(np.sum(alphas_array < 0)),
            'zero_count': int(np.sum(alphas_array == 0)),
        }
