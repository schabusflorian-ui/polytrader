"""
Portfolio optimizer service.

High-level service that integrates HRP with Kelly sizing and other
portfolio construction tools.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models import Position, Signal
from polytrader.core.models_polymarket import Market
from polytrader.portfolio.hrp_engine import HRPEngine
from polytrader.portfolio.models import (
    PortfolioAllocation,
    PortfolioConstraints,
    PositionAllocation,
)
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine

logger = get_logger(__name__)


class PortfolioOptimizerService:
    """
    Service that optimizes portfolio allocation using HRP.
    
    Integrates:
    - HRP engine for portfolio-level diversification
    - Kelly engine for position-level risk management
    - Correlation estimation
    - Category diversification
    """
    
    def __init__(
        self,
        hrp_engine: HRPEngine,
        correlation_estimator: CorrelationEstimator,
        kelly_engine: KellyBetSizingEngine,
        constraints: Optional[PortfolioConstraints] = None,
    ):
        """Initialize optimizer service.
        
        Args:
            hrp_engine: HRP engine for portfolio optimization.
            correlation_estimator: Correlation estimator.
            kelly_engine: Kelly engine for position sizing.
            constraints: Portfolio constraints (min/max weights, category limits).
        """
        self.hrp = hrp_engine
        self.correlation_estimator = correlation_estimator
        self.kelly = kelly_engine
        self.constraints = constraints or PortfolioConstraints(
            min_weight=0.02,  # 2% minimum
            max_weight=0.25,  # 25% maximum
        )
    
    async def optimize_portfolio(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
        current_positions: list[Position],
        bankroll: Decimal,
        price_history: Optional[dict[str, list[tuple[datetime, float]]]] = None,
    ) -> PortfolioAllocation:
        """
        Optimize portfolio allocation using HRP.
        
        Process:
        1. Calculate expected returns and covariances from signals
        2. Run HRP to get optimal weights
        3. Convert weights to dollar positions
        4. Apply Kelly adjustments for risk limits
        5. Return allocation plan
        
        Args:
            signals: List of signals for active opportunities.
            markets: Dictionary of market_id -> Market.
            current_positions: Current open positions.
            bankroll: Total available bankroll.
            price_history: Historical price data for correlation/volatility estimation.
        
        Returns:
            Portfolio allocation with HRP weights and dollar sizes.
        """
        if not signals:
            logger.info("optimize_portfolio_no_signals")
            return PortfolioAllocation(
                allocations=[],
                total_size=Decimal(0),
                hrp_weights=np.array([]),
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        
        n_assets = len(signals)
        
        logger.info(
            "optimize_portfolio_start",
            n_signals=n_assets,
            bankroll=float(bankroll),
        )
        
        # Step 1: Prepare inputs
        expected_returns = self._calculate_expected_returns(signals, markets)
        
        # Step 2: Get covariance matrix
        covariance_matrix = await self._estimate_covariance_matrix(
            signals,
            markets,
            price_history,
        )
        
        # Step 3: Run HRP
        try:
            hrp_weights = self.hrp.calculate_weights(
                expected_returns=expected_returns,
                covariance_matrix=covariance_matrix,
                constraints=self.constraints,
            )
        except Exception as e:
            logger.error(
                "hrp_optimization_failed",
                error=str(e),
                falling_back_to_equal_weight=True,
            )
            # Fallback to equal weight
            hrp_weights = np.ones(n_assets) / n_assets
        
        # Step 4: Convert to dollar allocations with Kelly limits
        allocations = await self._convert_to_allocations(
            signals=signals,
            markets=markets,
            hrp_weights=hrp_weights,
            bankroll=bankroll,
        )
        
        total_size = sum(alloc.size for alloc in allocations)
        
        logger.info(
            "optimize_portfolio_complete",
            n_allocations=len(allocations),
            total_size=float(total_size),
            total_weight=float(np.sum(hrp_weights)),
        )
        
        return PortfolioAllocation(
            allocations=allocations,
            total_size=total_size,
            hrp_weights=hrp_weights,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    
    def _calculate_expected_returns(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
    ) -> np.ndarray:
        """Calculate expected returns for each signal.
        
        Args:
            signals: List of signals.
            markets: Dictionary of markets.
        
        Returns:
            Expected return vector.
        """
        expected_returns = []
        
        for signal in signals:
            # Expected return is the signal's edge (expected value)
            # Adjusted for entry price
            market = markets.get(signal.market_id)
            if not market:
                expected_returns.append(0.0)
                continue
            
            # Simple expected return calculation
            # For binary market: E[R] = p * (1/price - 1) - (1-p)
            prob = signal.probability
            price = signal.entry_price or 0.5  # Default to 50% if no price
            
            if price > 0 and price < 1:
                win_return = (1.0 - price) / price
                loss_return = -1.0
                expected_return = prob * win_return + (1 - prob) * loss_return
            else:
                expected_return = 0.0
            
            expected_returns.append(expected_return)
        
        return np.array(expected_returns)
    
    async def _estimate_covariance_matrix(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
        price_history: Optional[dict[str, list[tuple[datetime, float]]]] = None,
    ) -> np.ndarray:
        """Estimate covariance matrix for signals.
        
        Args:
            signals: List of signals.
            markets: Dictionary of markets.
            price_history: Historical price data.
        
        Returns:
            Covariance matrix (n_assets x n_assets).
        """
        n_assets = len(signals)
        
        # Get correlation matrix from correlation estimator
        # Convert signals to active bets format for correlation estimator
        from polytrader.risk.polymarket.kelly.models import ActiveBet
        
        active_bets = []
        for signal in signals:
            bet = ActiveBet(
                bet_id=f"{signal.market_id}_{signal.outcome_id}",
                market_id=signal.market_id,
                outcome_id=signal.outcome_id,
                entry_price=Decimal(str(signal.entry_price or 0.5)),
                strategy_probability=signal.probability,
                calibrated_probability=signal.probability,  # Use same for now
                category=markets.get(signal.market_id).category if signal.market_id in markets else None,
            )
            active_bets.append(bet)
        
        # Estimate correlation matrix
        corr_matrix_obj = self.correlation_estimator.estimate_correlation_matrix(
            active_bets=active_bets,
            markets=markets,
        )
        
        correlation_matrix = corr_matrix_obj.matrix
        
        # Estimate volatilities
        volatilities = self._estimate_volatilities(signals, markets, price_history)
        
        # Convert correlation to covariance: Cov(i,j) = Corr(i,j) * Vol(i) * Vol(j)
        covariance_matrix = np.zeros((n_assets, n_assets))
        
        for i in range(n_assets):
            for j in range(n_assets):
                if i == j:
                    # Diagonal: variance
                    covariance_matrix[i, j] = volatilities[i] ** 2
                else:
                    # Off-diagonal: covariance
                    covariance_matrix[i, j] = (
                        correlation_matrix[i, j] * volatilities[i] * volatilities[j]
                    )
        
        return covariance_matrix
    
    def _estimate_volatilities(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
        price_history: Optional[dict[str, list[tuple[datetime, float]]]] = None,
    ) -> np.ndarray:
        """Estimate volatility for each signal.
        
        Args:
            signals: List of signals.
            markets: Dictionary of markets.
            price_history: Historical price data.
        
        Returns:
            Volatility vector.
        """
        volatilities = []
        
        for signal in signals:
            # Use price history if available
            if price_history and signal.market_id in price_history:
                prices = [p[1] for p in price_history[signal.market_id]]
                
                if len(prices) >= 10:
                    # Calculate returns
                    returns = [
                        np.log(prices[i] / prices[i - 1])
                        for i in range(1, len(prices))
                        if prices[i - 1] > 0
                    ]
                    
                    if returns:
                        vol = float(np.std(returns))
                        volatilities.append(vol)
                        continue
            
            # Default volatility based on probability
            # Binary outcomes have higher vol near 0.5
            prob = signal.probability
            # Volatility approximation: vol = sqrt(p * (1-p))
            default_vol = np.sqrt(prob * (1 - prob))
            volatilities.append(default_vol)
        
        return np.array(volatilities)
    
    async def _convert_to_allocations(
        self,
        signals: list[Signal],
        markets: dict[str, Market],
        hrp_weights: np.ndarray,
        bankroll: Decimal,
    ) -> list[PositionAllocation]:
        """Convert HRP weights to dollar allocations with Kelly limits.
        
        Args:
            signals: List of signals.
            markets: Dictionary of markets.
            hrp_weights: HRP weight vector.
            bankroll: Total bankroll.
        
        Returns:
            List of position allocations.
        """
        allocations = []
        
        for i, signal in enumerate(signals):
            # HRP allocation
            hrp_allocation = float(bankroll) * hrp_weights[i]
            
            # Kelly fraction (from signal strength or edge)
            # Simple Kelly: f = edge / odds
            prob = signal.probability
            price = signal.entry_price or 0.5
            
            if price > 0 and price < 1:
                edge = prob - price
                odds = (1 - price) / price if price > 0 else 1.0
                kelly_fraction = edge / odds if odds > 0 else 0.0
                
                # Apply fractional Kelly (e.g., 0.5 Kelly)
                kelly_fraction = kelly_fraction * 0.5
                
                # Clip to reasonable bounds
                kelly_fraction = max(0.0, min(kelly_fraction, 0.25))
            else:
                kelly_fraction = 0.0
            
            kelly_limit = float(bankroll) * kelly_fraction
            
            # Final size = min(HRP allocation, Kelly limit)
            # This ensures we don't over-allocate based on edge
            final_size = min(hrp_allocation, kelly_limit)
            
            # Only include if size is meaningful (>= 1% of bankroll)
            min_size = float(bankroll) * 0.01
            if final_size >= min_size:
                market = markets.get(signal.market_id)
                
                allocation = PositionAllocation(
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    size=Decimal(str(final_size)),
                    hrp_weight=hrp_weights[i],
                    kelly_fraction=kelly_fraction,
                    category=market.category if market else None,
                )
                allocations.append(allocation)
        
        return allocations
