"""
Factor Regression Engine for Polymarket Markets.

Implements multi-factor regression to decompose returns into factor exposures.
Uses OLS with Gaussian elimination (no external dependencies beyond numpy).

Model: R_i = α_i + β_liq·LIQ + β_vol·VOL + β_mom·MOM + β_ttc·TTC + ε_i

Adapted from Investment Project's factorExposure.js multi-factor regression.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FactorExposure:
    """Factor exposure for a market or portfolio."""

    market_id: str
    factor_betas: Dict[str, float]  # {factor_name: beta}
    r_squared: float  # Goodness of fit (0-1)
    alpha: float  # Unexplained return (annualized)
    residual_vol: float  # Residual volatility (annualized)
    information_ratio: float  # Alpha / residual_vol
    observations: int  # Number of data points used


class FactorRegressionEngine:
    """
    Regresses returns on factors to estimate exposures.
    
    Model: R_i = α_i + Σ(β_ij * F_j) + ε_i
    
    Where:
        R_i = Return of market i
        α_i = Alpha (unexplained return)
        β_ij = Exposure of market i to factor j
        F_j = Return of factor j
        ε_i = Residual (idiosyncratic risk)
    
    Uses Gaussian elimination for solving the normal equations without
    requiring external linear algebra libraries.
    """

    def __init__(self, session: AsyncSession):
        """
        Initialize the Factor Regression Engine.
        
        Args:
            session: SQLAlchemy async session for database access
        """
        self.session = session
        self.logger = logger

    async def estimate_factor_exposures(
        self,
        market_id: str,
        market_returns: np.ndarray,  # Time series of returns
        factor_returns: Dict[str, np.ndarray],  # {factor_name: time series}
        min_observations: int = 30,
    ) -> Optional[FactorExposure]:
        """
        Estimate factor exposures using linear regression.
        
        Args:
            market_id: Market to analyze
            market_returns: Array of market returns over time
            factor_returns: Dict of factor returns over time
            min_observations: Minimum number of observations required
        
        Returns:
            FactorExposure with betas for each factor, or None if insufficient data
        """
        # Align data
        n_periods = len(market_returns)
        
        if n_periods < min_observations:
            self.logger.warning(
                "insufficient_observations",
                market_id=market_id,
                observations=n_periods,
                min_required=min_observations,
            )
            return None
        
        factor_names = list(factor_returns.keys())
        
        # Build feature matrix X (n_periods × (1 + n_factors))
        # First column is intercept (all 1s)
        X = np.ones((n_periods, 1 + len(factor_names)))
        
        for i, fname in enumerate(factor_names):
            factor_data = factor_returns[fname][:n_periods]
            X[:, i + 1] = factor_data
        
        # Target variable y (market returns)
        y = market_returns[:n_periods]
        
        # Fit linear regression using normal equations
        coefficients = self._multiple_regression(X, y)
        
        if coefficients is None:
            self.logger.warning(
                "regression_failed",
                market_id=market_id,
            )
            return None
        
        # Extract results
        alpha = coefficients[0]
        betas = {
            factor_names[i]: coefficients[i + 1]
            for i in range(len(factor_names))
        }
        
        # Calculate R-squared and residual statistics
        predictions = X @ coefficients
        residuals = y - predictions
        
        y_mean = np.mean(y)
        ss_total = np.sum((y - y_mean) ** 2)
        ss_residual = np.sum(residuals ** 2)
        
        r_squared = 1 - (ss_residual / ss_total) if ss_total > 0 else 0.0
        r_squared = max(0.0, min(1.0, r_squared))  # Clamp to [0, 1]
        
        # Residual volatility (annualized)
        residual_var = ss_residual / (n_periods - len(coefficients))
        residual_vol = np.sqrt(residual_var) * np.sqrt(252)  # Annualize
        
        # Alpha (annualized)
        alpha_annualized = alpha * 252
        
        # Information ratio
        information_ratio = alpha_annualized / residual_vol if residual_vol > 0 else 0.0
        
        return FactorExposure(
            market_id=market_id,
            factor_betas=betas,
            r_squared=float(r_squared),
            alpha=float(alpha_annualized),
            residual_vol=float(residual_vol),
            information_ratio=float(information_ratio),
            observations=n_periods,
        )

    def _multiple_regression(
        self,
        X: np.ndarray,
        y: np.ndarray,
    ) -> Optional[np.ndarray]:
        """
        Multiple linear regression using normal equations.
        
        Solves: (X'X)β = X'y using Gaussian elimination.
        
        Args:
            X: Design matrix (n × k)
            y: Response vector (n × 1)
            
        Returns:
            Coefficient vector β (k × 1), or None if singular
        """
        try:
            n, k = X.shape
            
            # Compute X'X (k × k matrix)
            XtX = X.T @ X
            
            # Compute X'y (k × 1 vector)
            Xty = X.T @ y
            
            # Solve (X'X)β = X'y using Gaussian elimination
            betas = self._gaussian_elimination(XtX, Xty)
            
            return betas
        except Exception as e:
            self.logger.error(
                "regression_error",
                error=str(e),
            )
            return None

    def _gaussian_elimination(
        self,
        A: np.ndarray,
        b: np.ndarray,
    ) -> np.ndarray:
        """
        Gaussian elimination with partial pivoting to solve Ax = b.
        
        This is adapted from the Investment Project's factorExposure.js
        implementation.
        
        Args:
            A: Coefficient matrix (n × n)
            b: Right-hand side vector (n × 1)
            
        Returns:
            Solution vector x (n × 1)
        """
        n = len(b)
        
        # Create augmented matrix [A | b]
        augmented = np.column_stack([A.copy(), b.copy()])
        
        # Forward elimination with partial pivoting
        for i in range(n):
            # Find pivot (row with largest absolute value in column i)
            max_row = i
            for k in range(i + 1, n):
                if abs(augmented[k, i]) > abs(augmented[max_row, i]):
                    max_row = k
            
            # Swap rows
            augmented[[i, max_row]] = augmented[[max_row, i]]
            
            # Check for singular matrix
            if abs(augmented[i, i]) < 1e-10:
                raise ValueError("Matrix is singular or nearly singular")
            
            # Eliminate column i in rows below
            for k in range(i + 1, n):
                factor = augmented[k, i] / augmented[i, i]
                augmented[k, i:] -= factor * augmented[i, i:]
        
        # Back substitution
        x = np.zeros(n)
        for i in range(n - 1, -1, -1):
            x[i] = augmented[i, n]
            for j in range(i + 1, n):
                x[i] -= augmented[i, j] * x[j]
            x[i] /= augmented[i, i]
        
        return x

    async def analyze_portfolio_exposure(
        self,
        portfolio_positions: List[Dict],
        market_exposures: Dict[str, FactorExposure],
    ) -> FactorExposure:
        """
        Calculate portfolio-level factor exposures.
        
        Portfolio beta = Weighted average of individual betas.
        
        Args:
            portfolio_positions: List of positions with 'market_id' and 'notional'
            market_exposures: Dictionary mapping market_id to FactorExposure
            
        Returns:
            FactorExposure for the portfolio
        """
        if len(portfolio_positions) == 0:
            raise ValueError("Portfolio has no positions")
        
        # Calculate total value
        total_value = sum(float(pos.get('notional', 0)) for pos in portfolio_positions)
        
        if total_value == 0:
            raise ValueError("Portfolio has zero notional value")
        
        # Get all factor names from first exposure
        first_exposure = next(iter(market_exposures.values()))
        factor_names = list(first_exposure.factor_betas.keys())
        
        # Calculate weighted average betas
        portfolio_betas = {fname: 0.0 for fname in factor_names}
        portfolio_alpha = 0.0
        portfolio_r2 = 0.0
        total_weight = 0.0
        
        for pos in portfolio_positions:
            market_id = pos.get('market_id')
            notional = float(pos.get('notional', 0))
            
            if market_id not in market_exposures or notional == 0:
                continue
            
            weight = notional / total_value
            total_weight += weight
            
            exposure = market_exposures[market_id]
            
            # Aggregate betas
            for fname in factor_names:
                portfolio_betas[fname] += weight * exposure.factor_betas[fname]
            
            # Aggregate alpha and R²
            portfolio_alpha += weight * exposure.alpha
            portfolio_r2 += weight * exposure.r_squared
        
        # Calculate portfolio residual volatility (simplified)
        # This is an approximation; true portfolio vol would need covariance
        portfolio_residual_vol = 0.0
        for pos in portfolio_positions:
            market_id = pos.get('market_id')
            notional = float(pos.get('notional', 0))
            
            if market_id not in market_exposures or notional == 0:
                continue
            
            weight = notional / total_value
            exposure = market_exposures[market_id]
            portfolio_residual_vol += (weight * exposure.residual_vol) ** 2
        
        portfolio_residual_vol = np.sqrt(portfolio_residual_vol)
        
        # Information ratio
        information_ratio = (
            portfolio_alpha / portfolio_residual_vol
            if portfolio_residual_vol > 0
            else 0.0
        )
        
        return FactorExposure(
            market_id="PORTFOLIO",
            factor_betas=portfolio_betas,
            r_squared=float(portfolio_r2),
            alpha=float(portfolio_alpha),
            residual_vol=float(portfolio_residual_vol),
            information_ratio=float(information_ratio),
            observations=len(portfolio_positions),
        )

    async def get_factor_returns(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> Optional[Dict[str, np.ndarray]]:
        """
        Fetch daily factor returns from database.
        
        Args:
            start_date: Start date for factor returns
            end_date: End date for factor returns
            
        Returns:
            Dictionary mapping factor name to time series array, or None if no data
        """
        query = text("""
            SELECT return_date, mkt_rf, liq, vol_factor, mom, ttc, politics, crypto, sports
            FROM daily_factor_returns
            WHERE return_date >= :start_date AND return_date <= :end_date
            ORDER BY return_date ASC
        """)
        
        result = await self.session.execute(
            query,
            {"start_date": start_date.date(), "end_date": end_date.date()},
        )
        rows = result.fetchall()
        
        if len(rows) == 0:
            return None
        
        # Convert to arrays
        factor_returns = {
            'mkt_rf': np.array([float(row[1]) if row[1] is not None else 0.0 for row in rows]),
            'liq': np.array([float(row[2]) if row[2] is not None else 0.0 for row in rows]),
            'vol_factor': np.array([float(row[3]) if row[3] is not None else 0.0 for row in rows]),
            'mom': np.array([float(row[4]) if row[4] is not None else 0.0 for row in rows]),
            'ttc': np.array([float(row[5]) if row[5] is not None else 0.0 for row in rows]),
            'politics': np.array([float(row[6]) if row[6] is not None else 0.0 for row in rows]),
            'crypto': np.array([float(row[7]) if row[7] is not None else 0.0 for row in rows]),
            'sports': np.array([float(row[8]) if row[8] is not None else 0.0 for row in rows]),
        }
        
        return factor_returns

    async def store_exposure(
        self,
        exposure: FactorExposure,
        analysis_date: datetime,
        lookback_days: int,
    ) -> None:
        """
        Store factor exposure results in database.
        
        Args:
            exposure: FactorExposure to store
            analysis_date: Date of analysis
            lookback_days: Lookback period used
        """
        insert_query = text("""
            INSERT INTO market_factor_exposures (
                market_id, analysis_date, lookback_days,
                beta_mkt, beta_liq, beta_vol, beta_mom, beta_ttc,
                alpha, r_squared, residual_vol, information_ratio,
                observations, created_at
            ) VALUES (
                :market_id, :analysis_date, :lookback_days,
                :beta_mkt, :beta_liq, :beta_vol, :beta_mom, :beta_ttc,
                :alpha, :r_squared, :residual_vol, :information_ratio,
                :observations, NOW()
            )
            ON CONFLICT (market_id, analysis_date, lookback_days)
            DO UPDATE SET
                beta_mkt = EXCLUDED.beta_mkt,
                beta_liq = EXCLUDED.beta_liq,
                beta_vol = EXCLUDED.beta_vol,
                beta_mom = EXCLUDED.beta_mom,
                beta_ttc = EXCLUDED.beta_ttc,
                alpha = EXCLUDED.alpha,
                r_squared = EXCLUDED.r_squared,
                residual_vol = EXCLUDED.residual_vol,
                information_ratio = EXCLUDED.information_ratio,
                observations = EXCLUDED.observations
        """)
        
        await self.session.execute(
            insert_query,
            {
                "market_id": exposure.market_id,
                "analysis_date": analysis_date,
                "lookback_days": lookback_days,
                "beta_mkt": exposure.factor_betas.get('mkt_rf', 0.0),
                "beta_liq": exposure.factor_betas.get('liq', 0.0),
                "beta_vol": exposure.factor_betas.get('vol_factor', 0.0),
                "beta_mom": exposure.factor_betas.get('mom', 0.0),
                "beta_ttc": exposure.factor_betas.get('ttc', 0.0),
                "alpha": exposure.alpha,
                "r_squared": exposure.r_squared,
                "residual_vol": exposure.residual_vol,
                "information_ratio": exposure.information_ratio,
                "observations": exposure.observations,
            },
        )
        
        await self.session.commit()
        
        self.logger.info(
            "exposure_stored",
            market_id=exposure.market_id,
            alpha=exposure.alpha,
            r_squared=exposure.r_squared,
        )
