"""
Volatility Smile Analyzer - Implied Volatility Analysis for Prediction Markets.

In options markets, the "volatility smile" describes how implied volatility
varies across strike prices. Similarly, in prediction markets, we can
analyze how uncertainty is priced across different probability levels.

Key Concepts:
- Implied Volatility: The market's expectation of future price movement
- Volatility Skew: Asymmetry in tail pricing (puts vs calls)
- Volatility Surface: IV across both strikes and time to expiration

For Prediction Markets:
- "Strike" = probability level (0.1, 0.5, 0.9)
- IV extracted from price dynamics
- Smile indicates mispricing opportunities

Mispricing Opportunities:
- Tails underpriced: Buy cheap tail bets (Universa strategy)
- Tails overpriced: Sell expensive tail bets (income strategy)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ImpliedVolatility:
    """Implied volatility for a single market/price level."""
    market_id: str
    outcome_id: str
    timestamp: datetime
    
    # Price level
    current_price: float  # Current probability
    
    # Volatility metrics
    implied_vol: float  # Annualized implied volatility
    realized_vol: float  # Recent realized volatility
    vol_premium: float  # implied_vol - realized_vol
    
    # Time context
    time_to_resolution_days: float


@dataclass
class VolatilitySmile:
    """
    Volatility smile/skew for prediction markets.
    
    Describes how implied volatility varies across probability levels
    within a market or related markets.
    """
    market_id: str
    timestamp: datetime
    
    # Volatility by "strike" (probability level)
    implied_vol_by_level: Dict[float, float] = field(default_factory=dict)
    # e.g., {0.1: 0.45, 0.5: 0.30, 0.9: 0.40}
    
    # Smile characteristics
    skew: float = 0.0  # Asymmetry (positive = left tail expensive)
    smile_curvature: float = 0.0  # Kurtosis of smile (0 = flat)
    atm_vol: float = 0.0  # At-the-money (0.5) volatility
    
    # Fair value analysis
    fair_tail_vol: float = 0.0  # Expected vol for tail outcomes
    market_tail_vol: float = 0.0  # Current implied vol for tails
    mispricing: float = 0.0  # fair_tail_vol - market_tail_vol
    
    # Category context
    category: Optional[str] = None
    historical_tail_frequency: Optional[float] = None


@dataclass
class VolatilitySurface:
    """Full volatility surface across price levels and time."""
    category: str
    timestamp: datetime
    
    # Surface data: [price_level][time_to_expiry] -> implied_vol
    surface: Dict[float, Dict[float, float]] = field(default_factory=dict)
    
    # Summary metrics
    term_structure_slope: float = 0.0  # How vol changes with time
    smile_intensity: float = 0.0  # Average smile curvature


class VolatilitySmileAnalyzer:
    """
    Analyzes volatility smile patterns in prediction markets.
    
    Key Applications:
    1. Detect mispriced tails (Universa opportunity)
    2. Compare implied vs realized volatility
    3. Build term structure of uncertainty
    4. Identify category-level patterns
    
    Methodology:
    1. Extract implied volatility from price dynamics
    2. Group by probability level (tail, ATM, favorite)
    3. Compare to historical realized volatility
    4. Identify systematic mispricings
    """
    
    def __init__(
        self,
        session: AsyncSession,
        historical_window_days: int = 90,
        vol_estimation_window_days: int = 30,
    ):
        """
        Initialize the VolatilitySmileAnalyzer.
        
        Args:
            session: Database session
            historical_window_days: Days of history for baseline
            vol_estimation_window_days: Days for volatility estimation
        """
        self.session = session
        self.historical_window_days = historical_window_days
        self.vol_estimation_window_days = vol_estimation_window_days
        self.logger = logger
    
    def extract_implied_volatility(
        self,
        current_price: float,
        price_history: List[float],
        time_to_resolution_days: float,
        sample_interval_hours: float = 1.0
    ) -> float:
        """
        Extract implied volatility from price dynamics.
        
        Uses the price series to estimate volatility, then adjusts
        for time to resolution to get implied vol.
        
        Args:
            current_price: Current market price
            price_history: Historical prices
            time_to_resolution_days: Days until resolution
            sample_interval_hours: Time between price samples
            
        Returns:
            Annualized implied volatility
        """
        if len(price_history) < 2:
            return 0.0
        
        # Calculate log returns
        returns = []
        for i in range(1, len(price_history)):
            if price_history[i-1] > 0 and price_history[i] > 0:
                log_return = math.log(price_history[i] / price_history[i-1])
                returns.append(log_return)
        
        if not returns:
            return 0.0
        
        # Calculate realized volatility (standard deviation of returns)
        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
        std_dev = math.sqrt(variance)
        
        # Annualize the volatility
        # Assuming hourly data: sqrt(24 * 365) ≈ 93.6
        samples_per_year = (24 / sample_interval_hours) * 365
        annualized_vol = std_dev * math.sqrt(samples_per_year)
        
        # Adjust for time decay (vol tends to increase as resolution approaches)
        time_adjustment = 1.0
        if time_to_resolution_days < 7:
            # Higher vol near resolution
            time_adjustment = 1.0 + (7 - time_to_resolution_days) * 0.05
        
        implied_vol = annualized_vol * time_adjustment
        
        return implied_vol
    
    async def get_implied_volatility(
        self,
        market_id: str,
        outcome_id: str
    ) -> Optional[ImpliedVolatility]:
        """
        Get implied volatility for a specific market.
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID
            
        Returns:
            ImpliedVolatility metrics or None
        """
        # Get recent price history
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=self.vol_estimation_window_days)
        
        query = text("""
            SELECT 
                price,
                timestamp
            FROM trades
            WHERE market_id = :market_id
              AND outcome_id = :outcome_id
              AND timestamp >= :cutoff_time
            ORDER BY timestamp
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "outcome_id": outcome_id,
            "cutoff_time": cutoff_time
        })
        rows = result.fetchall()
        
        if len(rows) < 10:
            return None
        
        price_history = [float(row.price) for row in rows]
        current_price = price_history[-1]
        
        # Get time to resolution
        time_query = text("""
            SELECT end_date
            FROM markets
            WHERE id = :market_id
        """)
        
        time_result = await self.session.execute(time_query, {"market_id": market_id})
        time_row = time_result.fetchone()
        
        if not time_row or not time_row.end_date:
            time_to_resolution = 30.0  # Default
        else:
            time_to_resolution = (time_row.end_date - datetime.now(timezone.utc)).total_seconds() / 86400
            time_to_resolution = max(0.1, time_to_resolution)
        
        # Calculate implied vol
        implied_vol = self.extract_implied_volatility(
            current_price=current_price,
            price_history=price_history,
            time_to_resolution_days=time_to_resolution,
            sample_interval_hours=1.0
        )
        
        # Calculate realized vol (recent, unadjusted)
        recent_prices = price_history[-20:] if len(price_history) >= 20 else price_history
        realized_vol = self.extract_implied_volatility(
            current_price=current_price,
            price_history=recent_prices,
            time_to_resolution_days=30.0,  # No time adjustment
            sample_interval_hours=1.0
        )
        
        return ImpliedVolatility(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            current_price=current_price,
            implied_vol=implied_vol,
            realized_vol=realized_vol,
            vol_premium=implied_vol - realized_vol,
            time_to_resolution_days=time_to_resolution
        )
    
    async def build_volatility_smile(
        self,
        market_id: str
    ) -> Optional[VolatilitySmile]:
        """
        Build volatility smile for a market.
        
        For a single market, we analyze how volatility varies as
        the price moves through different levels.
        
        Args:
            market_id: Market ID
            
        Returns:
            VolatilitySmile or None
        """
        # Get price history to analyze smile at different levels
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=self.vol_estimation_window_days)
        
        query = text("""
            SELECT 
                t.price,
                t.timestamp,
                t.outcome_id
            FROM trades t
            WHERE t.market_id = :market_id
              AND t.timestamp >= :cutoff_time
            ORDER BY t.timestamp
        """)
        
        result = await self.session.execute(query, {
            "market_id": market_id,
            "cutoff_time": cutoff_time
        })
        rows = result.fetchall()
        
        if len(rows) < 20:
            return None
        
        # Group volatility by price level
        price_level_vols = {}  # level -> list of realized vols
        
        # Define price level buckets
        levels = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
        
        # Calculate local volatility at each price level
        for level in levels:
            # Find periods when price was near this level
            level_returns = []
            for i in range(1, len(rows)):
                price_i = float(rows[i].price)
                price_prev = float(rows[i-1].price)
                
                # Check if both prices are within 0.05 of the level
                if abs(price_i - level) < 0.1 and abs(price_prev - level) < 0.1:
                    if price_prev > 0:
                        log_return = math.log(price_i / price_prev)
                        level_returns.append(log_return)
            
            if len(level_returns) >= 5:
                # Calculate volatility at this level
                mean_return = sum(level_returns) / len(level_returns)
                variance = sum((r - mean_return) ** 2 for r in level_returns) / len(level_returns)
                std_dev = math.sqrt(variance)
                
                # Annualize (assuming hourly data)
                annualized_vol = std_dev * math.sqrt(24 * 365)
                price_level_vols[level] = annualized_vol
        
        if not price_level_vols:
            return None
        
        # Calculate smile characteristics
        smile = self._calculate_smile_characteristics(price_level_vols)
        smile.market_id = market_id
        smile.timestamp = datetime.now(timezone.utc)
        
        return smile
    
    def _calculate_smile_characteristics(
        self,
        vol_by_level: Dict[float, float]
    ) -> VolatilitySmile:
        """Calculate smile characteristics from volatility by level."""
        smile = VolatilitySmile(market_id="", timestamp=datetime.now(timezone.utc))
        smile.implied_vol_by_level = vol_by_level
        
        if not vol_by_level:
            return smile
        
        # ATM vol (near 0.5)
        atm_candidates = [(level, vol) for level, vol in vol_by_level.items() if 0.4 <= level <= 0.6]
        if atm_candidates:
            smile.atm_vol = sum(v for _, v in atm_candidates) / len(atm_candidates)
        
        # Tail vols
        left_tail = [vol for level, vol in vol_by_level.items() if level <= 0.2]
        right_tail = [vol for level, vol in vol_by_level.items() if level >= 0.8]
        
        left_tail_vol = sum(left_tail) / len(left_tail) if left_tail else 0
        right_tail_vol = sum(right_tail) / len(right_tail) if right_tail else 0
        
        smile.market_tail_vol = (left_tail_vol + right_tail_vol) / 2 if (left_tail or right_tail) else 0
        
        # Skew: left tail vol - right tail vol
        # Positive = left tail more expensive
        smile.skew = left_tail_vol - right_tail_vol if left_tail and right_tail else 0
        
        # Smile curvature: average tail vol vs ATM vol
        if smile.atm_vol > 0:
            avg_tail_vol = smile.market_tail_vol
            smile.smile_curvature = (avg_tail_vol - smile.atm_vol) / smile.atm_vol
        
        return smile
    
    def detect_smile_mispricing(
        self,
        market_price: float,
        implied_vol: float,
        historical_tail_frequency: float,
        time_to_resolution_days: float
    ) -> float:
        """
        Detect if a tail is mispriced relative to historical frequency.
        
        Compares implied tail probability (from vol) to historical
        frequency of tail events.
        
        Args:
            market_price: Current price (probability)
            implied_vol: Implied volatility
            historical_tail_frequency: Historical rate of tail outcomes
            time_to_resolution_days: Days until resolution
            
        Returns:
            Mispricing score: >0 = tails underpriced, <0 = tails overpriced
        """
        if market_price <= 0.1:  # Left tail
            # Compare price to historical tail frequency
            # If price < historical frequency, tail is underpriced
            fair_price = historical_tail_frequency
            mispricing = fair_price - market_price
            
            # Adjust for volatility (higher vol = more tail chance)
            vol_adjustment = implied_vol / 0.5 - 1  # Relative to baseline 0.5 vol
            mispricing += vol_adjustment * 0.05  # Add 5% per unit of excess vol
            
        elif market_price >= 0.9:  # Right tail (but we're betting NO)
            # For NO bets on favorites, we want high-price outcomes to be overpriced
            fair_no_price = 1 - (1 - historical_tail_frequency)  # Complement of favorite winning
            mispricing = market_price - (1 - fair_no_price)
        else:
            mispricing = 0.0
        
        return mispricing
    
    async def get_category_smile(
        self,
        category: str
    ) -> Optional[VolatilitySmile]:
        """
        Get aggregate volatility smile for a category.
        
        Args:
            category: Market category
            
        Returns:
            VolatilitySmile aggregated across category
        """
        # Get all active markets in category
        query = text("""
            SELECT id
            FROM markets
            WHERE category = :category
              AND status = 'open'
            ORDER BY volume_24h DESC
            LIMIT 20
        """)
        
        result = await self.session.execute(query, {"category": category})
        market_ids = [row.id for row in result.fetchall()]
        
        if not market_ids:
            return None
        
        # Aggregate smiles
        all_vols_by_level: Dict[float, List[float]] = {}
        
        for market_id in market_ids:
            smile = await self.build_volatility_smile(market_id)
            if smile:
                for level, vol in smile.implied_vol_by_level.items():
                    if level not in all_vols_by_level:
                        all_vols_by_level[level] = []
                    all_vols_by_level[level].append(vol)
        
        if not all_vols_by_level:
            return None
        
        # Average across markets
        avg_vol_by_level = {
            level: sum(vols) / len(vols)
            for level, vols in all_vols_by_level.items()
        }
        
        smile = self._calculate_smile_characteristics(avg_vol_by_level)
        smile.category = category
        
        return smile
    
    async def find_mispriced_tails(
        self,
        min_mispricing: float = 0.02,
        max_markets: int = 20
    ) -> List[Dict]:
        """
        Find markets with mispriced tails (opportunities).
        
        Args:
            min_mispricing: Minimum mispricing to report
            max_markets: Maximum markets to analyze
            
        Returns:
            List of mispricing opportunities
        """
        # Get active tail positions (price < 0.15 or price > 0.85)
        query = text("""
            SELECT DISTINCT
                t.market_id,
                t.outcome_id,
                t.price as current_price,
                m.category
            FROM trades t
            JOIN markets m ON t.market_id = m.id
            WHERE m.status = 'open'
              AND t.timestamp > NOW() - INTERVAL '1 hour'
              AND (t.price < 0.15 OR t.price > 0.85)
            ORDER BY m.volume_24h DESC
            LIMIT :max_markets
        """)
        
        result = await self.session.execute(query, {"max_markets": max_markets})
        candidates = result.fetchall()
        
        opportunities = []
        
        for candidate in candidates:
            iv = await self.get_implied_volatility(candidate.market_id, candidate.outcome_id)
            
            if not iv:
                continue
            
            # Use category average as historical tail frequency (simplified)
            historical_freq = 0.10  # Default 10% tail frequency
            
            mispricing = self.detect_smile_mispricing(
                market_price=candidate.current_price,
                implied_vol=iv.implied_vol,
                historical_tail_frequency=historical_freq,
                time_to_resolution_days=iv.time_to_resolution_days
            )
            
            if abs(mispricing) >= min_mispricing:
                opportunities.append({
                    "market_id": candidate.market_id,
                    "outcome_id": candidate.outcome_id,
                    "current_price": candidate.current_price,
                    "implied_vol": iv.implied_vol,
                    "vol_premium": iv.vol_premium,
                    "mispricing": mispricing,
                    "direction": "BUY" if mispricing > 0 else "SELL",
                    "category": candidate.category
                })
        
        # Sort by absolute mispricing
        opportunities.sort(key=lambda x: abs(x["mispricing"]), reverse=True)
        
        return opportunities
