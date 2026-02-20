"""
Portfolio correlation and risk analysis.

"How correlated are your bets? If you have 10 bets that are 80% correlated,
you effectively have 2-3 independent bets, not 10. This destroys diversification."
- Professional Gamblers & Jim Simons

Analyzes portfolio-level risk from correlated positions.
"""

from __future__ import annotations

import math
import statistics
from typing import Optional

import numpy as np
from scipy.stats import pearsonr

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PortfolioRiskAnalyzer:
    """Analyze portfolio-level risk from correlated positions.
    
    Key insight: Correlation dramatically increases portfolio risk.
    You can't just add up individual Kelly fractions.
    """

    @staticmethod
    def calculate_bet_correlations(
        position_returns: dict[str, list[float]]
    ) -> np.ndarray:
        """Calculate correlation matrix between positions.
        
        Args:
            position_returns: Dictionary mapping position_id to list of returns.
            
        Returns:
            Correlation matrix (n x n).
        """
        if not position_returns:
            return np.array([[]])
        
        position_ids = list(position_returns.keys())
        n = len(position_ids)
        
        # Initialize correlation matrix
        corr_matrix = np.eye(n)
        
        # Calculate pairwise correlations
        for i in range(n):
            for j in range(i + 1, n):
                returns_i = position_returns[position_ids[i]]
                returns_j = position_returns[position_ids[j]]
                
                # Need equal length returns
                min_len = min(len(returns_i), len(returns_j))
                if min_len < 2:
                    continue
                
                returns_i = returns_i[:min_len]
                returns_j = returns_j[:min_len]
                
                # Calculate correlation
                try:
                    corr, p_value = pearsonr(returns_i, returns_j)
                    corr_matrix[i, j] = corr
                    corr_matrix[j, i] = corr
                except (ValueError, FloatingPointError) as e:
                    logger.debug(
                        "pearson_correlation_failed",
                        position_i=i,
                        position_j=j,
                        error=str(e)
                    )
        
        logger.info(
            "bet_correlations_calculated",
            n_positions=n,
            avg_correlation=np.mean(np.abs(corr_matrix[np.triu_indices(n, k=1)]))
        )
        
        return corr_matrix

    @staticmethod
    def calculate_portfolio_variance(
        position_sizes: list[float],
        position_stds: list[float],
        correlation_matrix: np.ndarray
    ) -> float:
        """Calculate portfolio variance accounting for correlations.
        
        Portfolio Variance = w' * Σ * w
        where w = weights, Σ = covariance matrix
        
        Args:
            position_sizes: List of position sizes.
            position_stds: List of position standard deviations.
            correlation_matrix: Correlation matrix.
            
        Returns:
            Portfolio variance.
        """
        if not position_sizes or len(position_sizes) != len(position_stds):
            return 0.0
        
        n = len(position_sizes)
        
        if correlation_matrix.shape != (n, n):
            logger.error("correlation_matrix_shape_mismatch")
            return 0.0
        
        # Convert to numpy arrays
        weights = np.array(position_sizes)
        stds = np.array(position_stds)
        
        # Covariance matrix = D * R * D
        # where D = diag(stds), R = correlation matrix
        D = np.diag(stds)
        cov_matrix = D @ correlation_matrix @ D
        
        # Portfolio variance
        portfolio_var = weights.T @ cov_matrix @ weights
        
        logger.debug("portfolio_variance_calculated", variance=portfolio_var)
        
        return float(portfolio_var)

    @staticmethod
    def calculate_diversification_ratio(
        position_sizes: list[float],
        position_stds: list[float],
        correlation_matrix: np.ndarray
    ) -> Optional[float]:
        """Calculate diversification ratio.
        
        Diversification Ratio = (Weighted Sum of Individual Risks) / Portfolio Risk
        
        Interpretation:
        - Ratio = 1.0: No diversification (perfectly correlated)
        - Ratio > 1.3: Good diversification
        - Ratio > 2.0: Excellent diversification
        
        Args:
            position_sizes: List of position sizes.
            position_stds: List of position standard deviations.
            correlation_matrix: Correlation matrix.
            
        Returns:
            Diversification ratio.
        """
        if not position_sizes:
            return None
        
        # Weighted sum of individual risks
        total_individual_risk = sum(size * std for size, std in zip(position_sizes, position_stds))
        
        # Portfolio risk
        portfolio_var = PortfolioRiskAnalyzer.calculate_portfolio_variance(
            position_sizes, position_stds, correlation_matrix
        )
        portfolio_risk = math.sqrt(portfolio_var)
        
        if portfolio_risk == 0:
            return None
        
        diversification_ratio = total_individual_risk / portfolio_risk
        
        logger.info(
            "diversification_ratio_calculated",
            ratio=diversification_ratio,
            interpretation="excellent" if diversification_ratio > 2.0 else
                          "good" if diversification_ratio > 1.3 else
                          "poor"
        )
        
        return diversification_ratio

    @staticmethod
    def identify_concentration_risk(
        positions: dict[str, dict],
        max_single_position_pct: float = 0.10,
        max_category_pct: float = 0.30
    ) -> dict:
        """Identify concentration risk in portfolio.
        
        Taleb rule: Never > 10% in single position, never > 30% in single category.
        
        Args:
            positions: Dictionary mapping position_id to position data
                      (must include 'size', 'category').
            max_single_position_pct: Max % in single position.
            max_category_pct: Max % in single category.
            
        Returns:
            Dictionary with concentration risk analysis.
        """
        if not positions:
            return {}
        
        total_portfolio_size = sum(pos['size'] for pos in positions.values())
        
        if total_portfolio_size == 0:
            return {}
        
        # Check single position concentration
        position_concentrations = {}
        violations = []
        
        for pos_id, pos in positions.items():
            pct = (pos['size'] / total_portfolio_size) * 100
            position_concentrations[pos_id] = pct
            
            if pct > max_single_position_pct * 100:
                violations.append({
                    'type': 'SINGLE_POSITION',
                    'position_id': pos_id,
                    'percentage': pct,
                    'limit': max_single_position_pct * 100,
                    'severity': 'HIGH' if pct > max_single_position_pct * 150 else 'MEDIUM'
                })
        
        # Check category concentration
        category_concentrations = {}
        for pos_id, pos in positions.items():
            category = pos.get('category', 'Unknown')
            if category not in category_concentrations:
                category_concentrations[category] = 0
            category_concentrations[category] += pos['size']
        
        for category, size in category_concentrations.items():
            pct = (size / total_portfolio_size) * 100
            category_concentrations[category] = pct
            
            if pct > max_category_pct * 100:
                violations.append({
                    'type': 'CATEGORY',
                    'category': category,
                    'percentage': pct,
                    'limit': max_category_pct * 100,
                    'severity': 'HIGH' if pct > max_category_pct * 150 else 'MEDIUM'
                })
        
        result = {
            'total_portfolio_size': total_portfolio_size,
            'position_concentrations': position_concentrations,
            'category_concentrations': category_concentrations,
            'violations': violations,
            'has_violations': len(violations) > 0,
            'risk_level': 'HIGH' if any(v['severity'] == 'HIGH' for v in violations) else
                         'MEDIUM' if violations else
                         'LOW'
        }
        
        logger.info(
            "concentration_risk_identified",
            n_violations=len(violations),
            risk_level=result['risk_level']
        )
        
        return result

    @staticmethod
    def calculate_portfolio_correlation(
        position_returns: dict[str, list[float]]
    ) -> float:
        """Calculate average correlation between all positions.
        
        High average correlation = poor diversification.
        
        Args:
            position_returns: Dictionary mapping position_id to returns.
            
        Returns:
            Average pairwise correlation.
        """
        corr_matrix = PortfolioRiskAnalyzer.calculate_bet_correlations(position_returns)
        
        if corr_matrix.size == 0:
            return 0.0
        
        n = corr_matrix.shape[0]
        
        if n < 2:
            return 0.0
        
        # Average of upper triangle (excluding diagonal)
        upper_triangle = corr_matrix[np.triu_indices(n, k=1)]
        avg_correlation = np.mean(np.abs(upper_triangle))
        
        logger.debug("portfolio_correlation_calculated", avg_corr=avg_correlation)
        
        return float(avg_correlation)

    @staticmethod
    def calculate_category_exposure(
        positions: dict[str, dict]
    ) -> dict:
        """Calculate exposure by market category.
        
        Args:
            positions: Dictionary of positions with 'size' and 'category'.
            
        Returns:
            Dictionary mapping category to exposure percentage.
        """
        if not positions:
            return {}
        
        total_size = sum(pos['size'] for pos in positions.values())
        
        if total_size == 0:
            return {}
        
        category_exposure = {}
        
        for pos in positions.values():
            category = pos.get('category', 'Unknown')
            size = pos['size']
            
            if category not in category_exposure:
                category_exposure[category] = 0
            category_exposure[category] += size
        
        # Convert to percentages
        for category in category_exposure:
            category_exposure[category] = (category_exposure[category] / total_size) * 100
        
        logger.debug("category_exposure_calculated", n_categories=len(category_exposure))
        
        return category_exposure

    @staticmethod
    def calculate_effective_number_of_bets(
        correlation_matrix: np.ndarray
    ) -> float:
        """Calculate effective number of independent bets.
        
        If you have 10 bets with 80% correlation, you effectively have
        ~2-3 independent bets, not 10.
        
        Formula: N_effective = N / (1 + (N-1) * avg_correlation)
        
        Args:
            correlation_matrix: Correlation matrix.
            
        Returns:
            Effective number of independent bets.
        """
        if correlation_matrix.size == 0:
            return 0.0
        
        n = correlation_matrix.shape[0]
        
        if n < 2:
            return float(n)
        
        # Average correlation (excluding diagonal)
        upper_triangle = correlation_matrix[np.triu_indices(n, k=1)]
        avg_corr = np.mean(upper_triangle)
        
        # Effective number
        n_effective = n / (1 + (n - 1) * avg_corr)
        
        logger.info(
            "effective_number_of_bets_calculated",
            actual_bets=n,
            effective_bets=n_effective,
            avg_correlation=avg_corr
        )
        
        return float(n_effective)

    @staticmethod
    def get_portfolio_risk_summary(
        positions: dict[str, dict],
        position_returns: dict[str, list[float]]
    ) -> dict:
        """Get comprehensive portfolio risk summary.
        
        Args:
            positions: Dictionary of positions with 'size', 'category', 'std'.
            position_returns: Dictionary of position returns for correlation.
            
        Returns:
            Dictionary with all portfolio risk metrics.
        """
        if not positions:
            return {
                'has_data': False,
                'message': 'No positions in portfolio'
            }
        
        summary = {
            'has_data': True,
            'n_positions': len(positions)
        }
        
        # Calculate correlation matrix
        corr_matrix = PortfolioRiskAnalyzer.calculate_bet_correlations(position_returns)
        summary['correlation_matrix_shape'] = corr_matrix.shape
        
        # Average correlation
        summary['portfolio_correlation'] = PortfolioRiskAnalyzer.calculate_portfolio_correlation(
            position_returns
        )
        
        # Effective number of bets
        summary['effective_number_of_bets'] = PortfolioRiskAnalyzer.calculate_effective_number_of_bets(
            corr_matrix
        )
        
        # Diversification ratio
        if len(positions) >= 2:
            position_sizes = [pos['size'] for pos in positions.values()]
            position_stds = [pos.get('std', 0.1) for pos in positions.values()]
            
            summary['diversification_ratio'] = PortfolioRiskAnalyzer.calculate_diversification_ratio(
                position_sizes, position_stds, corr_matrix
            )
        
        # Concentration risk
        summary['concentration_risk'] = PortfolioRiskAnalyzer.identify_concentration_risk(positions)
        
        # Category exposure
        summary['category_exposure'] = PortfolioRiskAnalyzer.calculate_category_exposure(positions)
        
        # Portfolio assessment
        if summary['portfolio_correlation'] > 0.7:
            summary['correlation_assessment'] = 'HIGH_CORRELATION'
            summary['correlation_warning'] = 'Portfolio is highly correlated - limited diversification'
        elif summary['portfolio_correlation'] > 0.4:
            summary['correlation_assessment'] = 'MODERATE_CORRELATION'
            summary['correlation_warning'] = 'Moderate correlation - some diversification'
        else:
            summary['correlation_assessment'] = 'LOW_CORRELATION'
            summary['correlation_warning'] = 'Good diversification'
        
        # Simons verdict
        if (summary.get('diversification_ratio', 0) > 1.5 and
            summary['portfolio_correlation'] < 0.5 and
            not summary['concentration_risk']['has_violations']):
            summary['simons_verdict'] = 'APPROVED - Well-diversified portfolio'
        else:
            summary['simons_verdict'] = 'NEEDS_IMPROVEMENT - Reduce correlation or concentration'
        
        logger.info(
            "portfolio_risk_summary_generated",
            n_positions=summary['n_positions'],
            avg_correlation=summary['portfolio_correlation'],
            diversification=summary.get('diversification_ratio'),
            verdict=summary['simons_verdict']
        )
        
        return summary
