"""
Feature engineering for Agent 01 strategies.

Extracts 20+ features from market data for improved probability estimation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

import pandas as pd
import numpy as np

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, Outcome
from polytrader.signals.polymarket.strategies.market_data import MarketData

logger = get_logger(__name__)


@dataclass
class MarketFeatures:
    """Extracted features from market data."""
    
    # Price features
    current_price: float
    price_change_1h: Optional[float] = None
    price_change_6h: Optional[float] = None
    price_change_24h: Optional[float] = None
    price_volatility: Optional[float] = None
    price_distance_from_mean: Optional[float] = None
    price_zscore: Optional[float] = None
    
    # Volume features
    volume_24h: Optional[float] = None
    volume_trend: Optional[float] = None  # Increasing/decreasing
    volume_to_liquidity_ratio: Optional[float] = None
    volume_spike: Optional[float] = None  # Unusual volume
    
    # Microstructure features (if available)
    bid_ask_spread: Optional[float] = None
    order_book_imbalance: Optional[float] = None
    depth_concentration: Optional[float] = None
    
    # Time features
    time_to_close_hours: Optional[float] = None
    time_since_created_hours: Optional[float] = None
    hour_of_day: Optional[int] = None
    day_of_week: Optional[int] = None
    is_weekend: Optional[bool] = None
    
    # Market features
    category: Optional[str] = None
    liquidity_usd: Optional[float] = None
    liquidity_tier: Optional[str] = None  # "high", "medium", "low"
    num_outcomes: Optional[int] = None
    
    # Outcome features
    margin_to_second: Optional[float] = None  # Distance to 2nd place
    is_favorite: Optional[bool] = None
    
    # Momentum features
    momentum_strength: Optional[float] = None  # Rate of price change
    momentum_consistency: Optional[float] = None  # Consistency of direction
    
    def to_dict(self) -> dict:
        """Convert features to dictionary.
        
        Returns:
            Dictionary of feature names to values.
        """
        return {
            k: v for k, v in self.__dict__.items()
            if v is not None
        }
    
    def to_array(self, feature_names: list[str]) -> np.ndarray:
        """Convert features to numpy array in specified order.
        
        Args:
            feature_names: Ordered list of feature names.
        
        Returns:
            Numpy array of feature values.
        """
        values = []
        for name in feature_names:
            value = getattr(self, name, None)
            values.append(value if value is not None else 0.0)
        return np.array(values)


class FeatureExtractor:
    """Extract features from market data for ML models and heuristics."""
    
    def __init__(self, lookback_period: int = 20):
        """Initialize feature extractor.
        
        Args:
            lookback_period: Number of bars to look back for features.
        """
        self.lookback_period = lookback_period
    
    def extract(
        self,
        market: Market,
        outcome: Optional[Outcome] = None,
        market_data: Optional[MarketData] = None,
        current_price: Optional[float] = None,
        reference_time: Optional[datetime] = None,
    ) -> MarketFeatures:
        """Extract all available features from market data.

        Args:
            market: Market instance.
            outcome: Optional outcome instance.
            market_data: Optional MarketData with OHLCV.
            current_price: Current price (required).
            reference_time: Reference time for time features. Defaults to now.
                In backtesting, pass the simulated timestamp so time_to_close
                is computed relative to the backtest time, not wall-clock time.

        Returns:
            MarketFeatures with extracted values.
        """
        if current_price is None and outcome:
            current_price = float(outcome.price)
        elif current_price is None:
            raise ValueError("current_price must be provided if outcome is None")
        
        features = MarketFeatures(current_price=current_price)
        
        # Extract price features
        if market_data and market_data.ohlcv is not None:
            self._extract_price_features(features, market_data.ohlcv)
        
        # Extract volume features
        if market_data and market_data.ohlcv is not None:
            self._extract_volume_features(features, market_data.ohlcv, market)
        
        # Extract time features
        self._extract_time_features(features, market, reference_time=reference_time)
        
        # Extract market features
        self._extract_market_features(features, market)
        
        # Extract outcome features
        if outcome and market_data:
            self._extract_outcome_features(features, outcome, market, market_data)
        
        # Extract momentum features
        if market_data and market_data.ohlcv is not None:
            self._extract_momentum_features(features, market_data.ohlcv)
        
        # Removed: extracted_features debug log (too verbose, causes Railway rate limiting)
        
        return features
    
    def _extract_price_features(
        self,
        features: MarketFeatures,
        ohlcv: pd.DataFrame,
    ) -> None:
        """Extract price-based features from OHLCV data.
        
        Args:
            features: MarketFeatures to populate.
            ohlcv: OHLCV DataFrame.
        """
        if "close" not in ohlcv.columns or len(ohlcv) == 0:
            return
        
        prices = ohlcv["close"].dropna()
        
        if len(prices) == 0:
            return
        
        current_price = features.current_price
        
        # Price changes over different timeframes
        if len(prices) >= 12:  # 1 hour (assuming 5min bars)
            features.price_change_1h = current_price - float(prices.iloc[-12])
        
        if len(prices) >= 72:  # 6 hours
            features.price_change_6h = current_price - float(prices.iloc[-72])
        
        if len(prices) >= 288:  # 24 hours
            features.price_change_24h = current_price - float(prices.iloc[-288])
        
        # Price volatility (rolling standard deviation)
        if len(prices) >= self.lookback_period:
            recent_prices = prices.tail(self.lookback_period)
            features.price_volatility = float(recent_prices.std())
            
            # Distance from mean
            mean_price = float(recent_prices.mean())
            features.price_distance_from_mean = current_price - mean_price
            
            # Z-score (normalized distance)
            if features.price_volatility and features.price_volatility > 0:
                features.price_zscore = features.price_distance_from_mean / features.price_volatility
    
    def _extract_volume_features(
        self,
        features: MarketFeatures,
        ohlcv: pd.DataFrame,
        market: Market,
    ) -> None:
        """Extract volume-based features.
        
        Args:
            features: MarketFeatures to populate.
            ohlcv: OHLCV DataFrame.
            market: Market instance.
        """
        if "volume" not in ohlcv.columns or len(ohlcv) == 0:
            return
        
        volumes = ohlcv["volume"].dropna()
        
        if len(volumes) == 0:
            return
        
        # 24h volume (sum of last 288 5-min bars)
        if len(volumes) >= 288:
            features.volume_24h = float(volumes.tail(288).sum())
        else:
            features.volume_24h = float(volumes.sum())
        
        # Volume trend (recent vs. older)
        if len(volumes) >= 40:
            recent_vol = float(volumes.tail(20).mean())
            older_vol = float(volumes.iloc[-40:-20].mean())
            if older_vol > 0:
                features.volume_trend = (recent_vol - older_vol) / older_vol
        
        # Volume to liquidity ratio
        if market.liquidity and market.liquidity > 0:
            liquidity_float = float(market.liquidity)
            if features.volume_24h:
                features.volume_to_liquidity_ratio = features.volume_24h / liquidity_float
        
        # Volume spike detection (current vs average)
        if len(volumes) >= 20:
            avg_volume = float(volumes.tail(20).mean())
            current_volume = float(volumes.iloc[-1])
            if avg_volume > 0:
                features.volume_spike = current_volume / avg_volume
    
    def _extract_time_features(
        self,
        features: MarketFeatures,
        market: Market,
        reference_time: Optional[datetime] = None,
    ) -> None:
        """Extract time-based features.

        Args:
            features: MarketFeatures to populate.
            market: Market instance.
            reference_time: Reference time for calculations. Defaults to now.
                Pass the simulated timestamp in backtesting.
        """
        now = reference_time or datetime.now(timezone.utc)
        # Ensure now is timezone-aware (backtest may pass naive datetimes)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        
        # Time to close
        if market.end_date:
            end_date = market.end_date.replace(tzinfo=timezone.utc) if market.end_date.tzinfo is None else market.end_date
            time_to_close = end_date - now
            features.time_to_close_hours = time_to_close.total_seconds() / 3600
        
        # Time since created
        if market.created_at:
            created_at = market.created_at.replace(tzinfo=timezone.utc) if market.created_at.tzinfo is None else market.created_at
            time_since_created = now - created_at
            features.time_since_created_hours = time_since_created.total_seconds() / 3600
        
        # Time of day features
        features.hour_of_day = now.hour
        features.day_of_week = now.weekday()
        features.is_weekend = now.weekday() >= 5
    
    def _extract_market_features(
        self,
        features: MarketFeatures,
        market: Market,
    ) -> None:
        """Extract market-level features.
        
        Args:
            features: MarketFeatures to populate.
            market: Market instance.
        """
        features.category = market.category
        
        if market.liquidity:
            features.liquidity_usd = float(market.liquidity)
            
            # Classify liquidity tier
            if features.liquidity_usd >= 10000:
                features.liquidity_tier = "high"
            elif features.liquidity_usd >= 1000:
                features.liquidity_tier = "medium"
            else:
                features.liquidity_tier = "low"
        
        # Number of outcomes
        if hasattr(market, 'outcomes') and market.outcomes:
            features.num_outcomes = len(market.outcomes)
    
    def _extract_outcome_features(
        self,
        features: MarketFeatures,
        outcome: Outcome,
        market: Market,
        market_data: MarketData,
    ) -> None:
        """Extract outcome-specific features.
        
        Args:
            features: MarketFeatures to populate.
            outcome: Outcome instance.
            market: Market instance.
            market_data: MarketData instance.
        """
        current_price = float(outcome.price)
        
        # Find margin to second place
        if hasattr(market, 'outcomes') and market.outcomes:
            prices = []
            for other_outcome in market.outcomes:
                if other_outcome.id != outcome.id:
                    prices.append(float(other_outcome.price))
            
            if prices:
                second_best = max(prices)
                features.margin_to_second = current_price - second_best
                features.is_favorite = current_price > second_best
    
    def _extract_momentum_features(
        self,
        features: MarketFeatures,
        ohlcv: pd.DataFrame,
    ) -> None:
        """Extract momentum-based features.
        
        Args:
            features: MarketFeatures to populate.
            ohlcv: OHLCV DataFrame.
        """
        if "close" not in ohlcv.columns or len(ohlcv) < 10:
            return
        
        prices = ohlcv["close"].dropna()
        
        if len(prices) < 10:
            return
        
        # Momentum strength (average price change)
        # Use only non-zero diffs to avoid dilution from gap-filled bars
        # (forward-filled hours have identical close prices → diff = 0).
        if len(prices) >= 10:
            all_changes = prices.diff().dropna()
            nonzero_changes = all_changes[all_changes != 0]
            recent_real = nonzero_changes.tail(self.lookback_period)

            if len(recent_real) >= 3:
                features.momentum_strength = float(recent_real.mean())
            else:
                # Fallback: use raw tail if too few non-zero changes
                recent_changes = all_changes.tail(self.lookback_period)
                features.momentum_strength = float(recent_changes.mean())
                recent_real = recent_changes  # for consistency calc below

            # Momentum consistency (what % of changes are in same direction)
            if len(recent_real) > 0:
                positive_changes = (recent_real > 0).sum()
                negative_changes = (recent_real < 0).sum()
                total_changes = positive_changes + negative_changes

                if total_changes > 0:
                    features.momentum_consistency = max(positive_changes, negative_changes) / total_changes
