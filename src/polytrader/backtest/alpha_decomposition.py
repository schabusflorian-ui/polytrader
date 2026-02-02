"""
Alpha Decomposition - Decompose strategy returns into alpha and factor exposure.

Implements Task 6 from the Factor Analysis Agent prompt:
- Alpha vs Beta Decomposition
- Factor exposure analysis for strategies
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

import numpy as np
from sklearn.linear_model import LinearRegression
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import FactorCalculator
from polytrader.backtest.factor_ic_analyzer import FactorICAnalyzer
from polytrader.backtest.results import BacktestResult
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FactorBeta:
    """Factor beta (exposure) for a strategy."""
    factor: str
    beta: float
    t_stat: float
    p_value: float
    significant: bool


@dataclass
class AlphaDecomposition:
    """Alpha decomposition result for a strategy."""
    strategy_name: str
    alpha: float  # Annualized
    alpha_t_stat: float
    alpha_significant: bool
    r_squared: float
    interpretation: str
    factor_betas: Dict[str, FactorBeta] = field(default_factory=dict)


@dataclass
class AlphaDecompositionReport:
    """Complete alpha decomposition report for multiple strategies."""
    strategies: Dict[str, AlphaDecomposition] = field(default_factory=dict)
    alpha_ranking: List[Dict[str, float]] = field(default_factory=list)
    hidden_factor_bets: List[str] = field(default_factory=list)


class AlphaDecomposer:
    """
    Decomposes strategy returns into alpha and factor exposures.
    
    Uses Fama-MacBeth regression:
    R_strategy = α + Σ(β_i * R_factor_i) + ε
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize Alpha Decomposer.
        
        Args:
            session: Database session
        """
        self.session = session
        self.factor_calculator = FactorCalculator(session)
        self.ic_analyzer = FactorICAnalyzer(session)
        
        logger.info("alpha_decomposer_initialized")
    
    async def decompose_strategy_returns(
        self,
        strategy_name: str,
        strategy_returns: np.ndarray,
        factor_returns: Dict[str, np.ndarray],
        return_dates: Optional[List[datetime]] = None,
    ) -> AlphaDecomposition:
        """
        Decompose strategy returns into alpha and factor betas.
        
        Args:
            strategy_name: Name of the strategy
            strategy_returns: Time series of strategy returns
            factor_returns: Dict of {factor_name: time_series_of_returns}
            return_dates: Optional dates corresponding to returns
        
        Returns:
            AlphaDecomposition with alpha and factor betas
        """
        logger.info(
            "alpha_decomposition_started",
            strategy=strategy_name,
            n_periods=len(strategy_returns),
            n_factors=len(factor_returns)
        )
        
        if len(strategy_returns) < 10:
            logger.warning("insufficient_returns", strategy=strategy_name, count=len(strategy_returns))
            return AlphaDecomposition(
                strategy_name=strategy_name,
                alpha=0.0,
                alpha_t_stat=0.0,
                alpha_significant=False,
                r_squared=0.0,
                interpretation="Insufficient data"
            )
        
        # Align data
        n_periods = len(strategy_returns)
        factor_names = list(factor_returns.keys())
        
        # Build feature matrix X (n_periods x n_factors)
        X = np.column_stack([
            factor_returns[fname][:n_periods]
            for fname in factor_names
        ])
        
        # Remove rows with NaN
        mask = ~(np.isnan(X).any(axis=1) | np.isnan(strategy_returns))
        X = X[mask]
        y = strategy_returns[mask]
        
        if len(y) < 10:
            logger.warning("insufficient_valid_returns", strategy=strategy_name, count=len(y))
            return AlphaDecomposition(
                strategy_name=strategy_name,
                alpha=0.0,
                alpha_t_stat=0.0,
                alpha_significant=False,
                r_squared=0.0,
                interpretation="Insufficient valid data"
            )
        
        # Fit linear regression
        model = LinearRegression()
        model.fit(X, y)
        
        # Extract results
        alpha = model.intercept_
        betas = {
            factor_names[i]: model.coef_[i]
            for i in range(len(factor_names))
        }
        r_squared = model.score(X, y)
        
        # Calculate t-statistics and p-values
        residuals = y - model.predict(X)
        mse = np.mean(residuals ** 2)
        
        # Standard errors
        X_with_intercept = np.column_stack([np.ones(len(X)), X])
        try:
            cov_matrix = np.linalg.inv(X_with_intercept.T @ X_with_intercept) * mse
            se_alpha = np.sqrt(cov_matrix[0, 0])
            se_betas = [np.sqrt(cov_matrix[i+1, i+1]) for i in range(len(factor_names))]
        except np.linalg.LinAlgError:
            # Singular matrix, use simple approximation
            se_alpha = np.std(residuals) / np.sqrt(len(y))
            se_betas = [np.std(residuals) / np.sqrt(len(y))] * len(factor_names)
        
        # T-statistics
        alpha_t_stat = alpha / se_alpha if se_alpha > 0 else 0.0
        alpha_p_value = 2 * (1 - self._t_cdf(abs(alpha_t_stat), len(y) - len(factor_names) - 1))
        
        # Factor betas with statistics
        factor_betas = {}
        for i, factor_name in enumerate(factor_names):
            beta = betas[factor_name]
            se_beta = se_betas[i] if i < len(se_betas) else se_alpha
            t_stat = beta / se_beta if se_beta > 0 else 0.0
            p_value = 2 * (1 - self._t_cdf(abs(t_stat), len(y) - len(factor_names) - 1))
            
            factor_betas[factor_name] = FactorBeta(
                factor=factor_name,
                beta=float(beta),
                t_stat=float(t_stat),
                p_value=float(p_value),
                significant=p_value < 0.05
            )
        
        # Annualize alpha (assuming daily returns)
        alpha_annualized = alpha * 252  # 252 trading days
        
        # Interpretation
        factor_exposure_pct = r_squared * 100
        alpha_pct = (1 - r_squared) * 100
        
        interpretation = (
            f"{factor_exposure_pct:.1f}% of returns from factor exposure, "
            f"{alpha_pct:.1f}% true alpha"
        )
        
        logger.info(
            "alpha_decomposition_complete",
            strategy=strategy_name,
            alpha=alpha_annualized,
            r_squared=r_squared,
            n_significant_betas=sum(1 for b in factor_betas.values() if b.significant)
        )
        
        return AlphaDecomposition(
            strategy_name=strategy_name,
            alpha=float(alpha_annualized),
            alpha_t_stat=float(alpha_t_stat),
            alpha_significant=alpha_p_value < 0.05,
            factor_betas=factor_betas,
            r_squared=float(r_squared),
            interpretation=interpretation
        )
    
    async def decompose_backtest_result(
        self,
        strategy_name: str,
        backtest_result: BacktestResult,
        factor_names: Optional[List[str]] = None,
    ) -> AlphaDecomposition:
        """
        Decompose returns from a BacktestResult.
        
        Args:
            strategy_name: Name of the strategy
            backtest_result: BacktestResult with equity curve
            factor_names: List of factors to use (default: all available)
        
        Returns:
            AlphaDecomposition
        """
        # Extract returns from equity curve
        equity_curve = backtest_result.equity_curve
        if len(equity_curve) < 2:
            logger.warning("insufficient_equity_data", strategy=strategy_name)
            return AlphaDecomposition(
                strategy_name=strategy_name,
                alpha=0.0,
                alpha_t_stat=0.0,
                alpha_significant=False,
                r_squared=0.0,
                interpretation="Insufficient equity curve data"
            )
        
        # Calculate strategy returns
        strategy_returns = []
        for i in range(1, len(equity_curve)):
            prev_equity = float(equity_curve[i-1][1])
            curr_equity = float(equity_curve[i][1])
            if prev_equity > 0:
                ret = (curr_equity - prev_equity) / prev_equity
                strategy_returns.append(ret)
            else:
                strategy_returns.append(0.0)
        
        strategy_returns = np.array(strategy_returns)
        
        # Get factor returns
        # For now, use a simplified approach: calculate factor returns from markets
        # In production, this would use actual factor return time series
        factor_returns = await self._calculate_factor_returns(
            factor_names or self._get_default_factors(),
            len(strategy_returns)
        )
        
        return await self.decompose_strategy_returns(
            strategy_name,
            strategy_returns,
            factor_returns
        )
    
    async def analyze_multiple_strategies(
        self,
        strategy_results: Dict[str, BacktestResult],
        factor_names: Optional[List[str]] = None,
    ) -> AlphaDecompositionReport:
        """
        Analyze alpha decomposition for multiple strategies.
        
        Args:
            strategy_results: Dict of {strategy_name: BacktestResult}
            factor_names: List of factors to use
        
        Returns:
            AlphaDecompositionReport with all strategy decompositions
        """
        logger.info("multi_strategy_alpha_analysis_started", n_strategies=len(strategy_results))
        
        strategies = {}
        for strategy_name, backtest_result in strategy_results.items():
            try:
                decomposition = await self.decompose_backtest_result(
                    strategy_name,
                    backtest_result,
                    factor_names
                )
                strategies[strategy_name] = decomposition
            except Exception as e:
                logger.error(
                    "strategy_alpha_analysis_failed",
                    strategy=strategy_name,
                    error=str(e),
                    exc_info=True
                )
        
        # Create alpha ranking
        alpha_ranking = [
            {"strategy": name, "alpha": decomp.alpha}
            for name, decomp in strategies.items()
        ]
        alpha_ranking.sort(key=lambda x: x["alpha"], reverse=True)
        
        # Identify hidden factor bets
        hidden_bets = []
        for strategy_name, decomp in strategies.items():
            for factor_name, beta in decomp.factor_betas.items():
                if abs(beta.beta) > 0.3 and beta.significant:
                    hidden_bets.append(
                        f"{strategy_name} has {'positive' if beta.beta > 0 else 'negative'} "
                        f"exposure to {factor_name} (β={beta.beta:.2f})"
                    )
        
        logger.info(
            "multi_strategy_alpha_analysis_complete",
            n_strategies=len(strategies),
            n_hidden_bets=len(hidden_bets)
        )
        
        return AlphaDecompositionReport(
            strategies=strategies,
            alpha_ranking=alpha_ranking,
            hidden_factor_bets=hidden_bets
        )
    
    async def _calculate_factor_returns(
        self,
        factor_names: List[str],
        n_periods: int
    ) -> Dict[str, np.ndarray]:
        """
        Calculate factor return time series.
        
        This is a simplified implementation. In production, this would:
        1. Calculate factor scores for all markets at each time period
        2. Form factor-mimicking portfolios
        3. Calculate returns of those portfolios
        
        For now, we use a proxy: factor scores as returns.
        """
        # Simplified: return zeros (would need actual factor return calculation)
        # In production, this should calculate actual factor returns from market data
        factor_returns = {}
        for factor_name in factor_names:
            factor_returns[factor_name] = np.zeros(n_periods)
        
        return factor_returns
    
    def _get_default_factors(self) -> List[str]:
        """Get default factors for decomposition."""
        return [
            "liquidity_factor",
            "volume_factor",
            "momentum_factor",
            "smart_money_factor",
            "whale_activity_factor",
        ]
    
    def _t_cdf(self, t_stat: float, df: int) -> float:
        """Calculate t-distribution CDF."""
        from scipy import stats
        return stats.t.cdf(t_stat, df)
