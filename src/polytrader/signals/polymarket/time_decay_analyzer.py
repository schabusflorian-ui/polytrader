"""
Time Decay Analyzer for predicting convergence patterns.

Models how prices behave as markets approach expiry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.signals.polymarket.strategies.market_data import MarketData

logger = get_logger(__name__)


@dataclass
class ConvergenceModel:
    """Model for price convergence behavior."""
    
    market_id: str
    category: str
    
    # Convergence parameters
    convergence_rate: float  # Price change per hour expected
    half_life: timedelta  # Time for 50% convergence
    acceleration_threshold: timedelta  # When does convergence accelerate?
    
    # Volatility
    volatility: float
    volatility_decay: float  # How fast volatility decreases
    
    # Confidence
    model_confidence: float
    historical_fit: float  # How well does model fit past data?


@dataclass
class OptimalTiming:
    """Optimal entry/exit timing recommendation."""
    
    recommended_entry: datetime
    recommended_exit: datetime
    confidence: float
    
    # Reasoning
    entry_rationale: str
    expected_hold_time: timedelta
    expected_return: float
    
    # Alternatives
    early_entry_ev: float  # EV if enter now
    on_time_entry_ev: float  # EV if enter at recommended time
    late_entry_ev: float  # EV if enter near expiry


@dataclass
class TimingDecision:
    """Decision on whether to enter position now."""
    
    action: str  # "ENTER", "WAIT", "SKIP"
    confidence: float
    reason: str
    recommended_time: Optional[datetime] = None  # If WAIT, when to reconsider


@dataclass
class PricePath:
    """Expected price trajectory until expiry."""
    
    timestamps: list[datetime] = field(default_factory=list)
    mean_path: list[Decimal] = field(default_factory=list)
    lower_bound: list[Decimal] = field(default_factory=list)  # 25th percentile
    upper_bound: list[Decimal] = field(default_factory=list)  # 75th percentile
    volatility: list[float] = field(default_factory=list)


class TimeDecayAnalyzer:
    """Model price convergence patterns as markets approach expiry."""
    
    def __init__(self):
        """Initialize time decay analyzer."""
        # Category-specific convergence windows (earliest, latest)
        # Keys are matched via `if key in category.lower()` — use substrings.
        # Polymarket DB categories: Sports, Crypto, Pop-Culture, Business,
        # Science, Global Politics, US-current-affairs, Coronavirus, NBA Playoffs,
        # NFTs, Art, Tech, Space, Olympics, Chess, Poker, etc.
        self.category_windows = {
            "sports": (timedelta(hours=4), timedelta(hours=1)),       # Sports
            "nba": (timedelta(hours=4), timedelta(hours=1)),          # NBA Playoffs
            "playoff": (timedelta(hours=4), timedelta(hours=1)),      # *Playoffs
            "olympic": (timedelta(hours=4), timedelta(hours=1)),      # Olympics
            "chess": (timedelta(hours=4), timedelta(hours=1)),         # Chess
            "poker": (timedelta(hours=4), timedelta(hours=1)),         # Poker
            "crypto": (timedelta(hours=2), timedelta(minutes=15)),    # Crypto
            "nft": (timedelta(hours=2), timedelta(minutes=15)),       # NFTs
            "politics": (timedelta(days=7), timedelta(days=1)),       # Global Politics, Politics
            "current-affairs": (timedelta(days=7), timedelta(days=1)),# US-current-affairs
            "election": (timedelta(days=7), timedelta(days=1)),       # election markets
            "ukraine": (timedelta(days=7), timedelta(days=1)),        # Ukraine & Russia
            "russia": (timedelta(days=7), timedelta(days=1)),         # Ukraine & Russia
            "coronavirus": (timedelta(days=7), timedelta(days=1)),    # Coronavirus
            "science": (timedelta(days=7), timedelta(days=1)),
            "space": (timedelta(days=7), timedelta(days=1)),
            "entertainment": (timedelta(days=3), timedelta(hours=12)),
            "pop-culture": (timedelta(days=3), timedelta(hours=12)),  # Pop-Culture (hyphenated in DB)
            "culture": (timedelta(days=3), timedelta(hours=12)),      # fallback for culture variants
            "business": (timedelta(days=3), timedelta(hours=12)),
            "tech": (timedelta(days=3), timedelta(hours=12)),
            "art": (timedelta(days=3), timedelta(hours=12)),
            # Default shrunk from (2d, 6h) — most Polymarket markets resolve
            # within days, and WAIT=DROP until a re-queue mechanism exists.
            # Only Testing/test (89) and empty (2) categories hit this now.
            "default": (timedelta(hours=12), timedelta(hours=2)),
        }
    
    def calculate_convergence_rate(
        self,
        market: Market,
        market_data: Optional[MarketData] = None,
        as_of_time: Optional[datetime] = None,
    ) -> ConvergenceModel:
        """Calculate expected convergence rate for a market.
        
        Args:
            market: Market to analyze
            market_data: Historical market data
            as_of_time: Evaluate as of this time (for backtests); default utcnow()
        
        Returns:
            ConvergenceModel with convergence parameters
        """
        now = as_of_time or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        # Get category
        category = (market.category or "default").lower()

        # Time remaining
        if market.end_date:
            _end = market.end_date if market.end_date.tzinfo else market.end_date.replace(tzinfo=timezone.utc)
            time_remaining = _end - now
            hours_remaining = time_remaining.total_seconds() / 3600
        else:
            hours_remaining = 24  # Default assumption
        
        # Category-specific convergence rates
        if "sports" in category:
            # Sports converge quickly near event
            convergence_rate = 0.05 if hours_remaining < 2 else 0.01
            half_life = timedelta(hours=1)
            acceleration_threshold = timedelta(hours=2)
            volatility = 0.15
            volatility_decay = 0.5
        elif "crypto" in category:
            # Crypto is volatile until the end
            convergence_rate = 0.02
            half_life = timedelta(minutes=30)
            acceleration_threshold = timedelta(minutes=15)
            volatility = 0.25
            volatility_decay = 0.2
        elif "politics" in category or "election" in category:
            # Politics converge slowly
            convergence_rate = 0.005
            half_life = timedelta(days=2)
            acceleration_threshold = timedelta(days=1)
            volatility = 0.10
            volatility_decay = 0.7
        else:
            # Default moderate convergence
            convergence_rate = 0.01
            half_life = timedelta(hours=12)
            acceleration_threshold = timedelta(hours=6)
            volatility = 0.12
            volatility_decay = 0.6
        
        # Adjust for liquidity (more liquid = faster convergence)
        if market.liquidity:
            liquidity_float = float(market.liquidity)
            if liquidity_float > 50000:
                convergence_rate *= 1.5  # High liquidity = faster
            elif liquidity_float < 5000:
                convergence_rate *= 0.7  # Low liquidity = slower
        
        return ConvergenceModel(
            market_id=market.id,
            category=category,
            convergence_rate=convergence_rate,
            half_life=half_life,
            acceleration_threshold=acceleration_threshold,
            volatility=volatility,
            volatility_decay=volatility_decay,
            model_confidence=0.7,  # Moderate confidence
            historical_fit=0.6,
        )
    
    def estimate_optimal_entry_time(
        self,
        market: Market,
        signal_strength: float,
        market_data: Optional[MarketData] = None,
        as_of_time: Optional[datetime] = None,
    ) -> OptimalTiming:
        """Estimate optimal entry time for a position.
        
        Args:
            market: Market to trade
            signal_strength: Strength of trading signal (0-1)
            market_data: Market data
            as_of_time: Evaluate as of this time (for backtests); default utcnow()
        
        Returns:
            OptimalTiming recommendation
        """
        now = as_of_time or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        convergence_model = self.calculate_convergence_rate(market, market_data, as_of_time)

        # Get category-specific entry window
        category = (market.category or "default").lower()
        earliest_entry, latest_entry = self._get_entry_window(category)

        # Calculate time to close
        if market.end_date:
            _end = market.end_date if market.end_date.tzinfo else market.end_date.replace(tzinfo=timezone.utc)
            time_to_close = _end - now
        else:
            time_to_close = timedelta(days=1)  # Default

        # If we're already in the optimal window, enter now
        if time_to_close <= earliest_entry:
            recommended_entry = now
            entry_rationale = "Already in optimal entry window"
        else:
            # Wait until we enter the window
            _end = market.end_date if market.end_date.tzinfo else market.end_date.replace(tzinfo=timezone.utc) if market.end_date else None
            recommended_entry = _end - earliest_entry if _end else now + timedelta(hours=1)
            entry_rationale = f"Wait for optimal window ({earliest_entry} before expiry)"
        
        # Exit timing: before acceleration phase
        if market.end_date:
            recommended_exit = market.end_date - convergence_model.acceleration_threshold
        else:
            recommended_exit = recommended_entry + convergence_model.half_life
        
        # Expected hold time
        expected_hold_time = recommended_exit - recommended_entry
        
        # Expected return (simplified based on signal strength and convergence rate)
        expected_return = signal_strength * convergence_model.convergence_rate * expected_hold_time.total_seconds() / 3600
        
        # Calculate EV for different entry times
        early_entry_ev = expected_return * 0.7  # Penalized for capital tie-up
        on_time_entry_ev = expected_return  # Optimal
        late_entry_ev = expected_return * 0.8  # Risk of missing move
        
        confidence = min(0.9, convergence_model.model_confidence * signal_strength)
        
        return OptimalTiming(
            recommended_entry=recommended_entry,
            recommended_exit=recommended_exit,
            confidence=confidence,
            entry_rationale=entry_rationale,
            expected_hold_time=expected_hold_time,
            expected_return=expected_return,
            early_entry_ev=early_entry_ev,
            on_time_entry_ev=on_time_entry_ev,
            late_entry_ev=late_entry_ev,
        )
    
    def _get_entry_window(self, category: str) -> tuple[timedelta, timedelta]:
        """Get optimal entry window for category.
        
        Args:
            category: Market category
        
        Returns:
            (earliest_entry, latest_entry) relative to expiry
        """
        for key in self.category_windows:
            if key in category:
                return self.category_windows[key]
        return self.category_windows["default"]
    
    def predict_price_path(
        self,
        market: Market,
        current_price: Decimal,
        market_data: Optional[MarketData] = None,
    ) -> PricePath:
        """Predict expected price trajectory until expiry.
        
        Args:
            market: Market to model
            current_price: Current market price
            market_data: Historical data
        
        Returns:
            PricePath with expected trajectory
        """
        convergence_model = self.calculate_convergence_rate(market, market_data)
        
        # Generate timestamps (hourly until expiry)
        timestamps = []
        if market.end_date:
            current_time = datetime.now(timezone.utc)
            while current_time < market.end_date:
                timestamps.append(current_time)
                current_time += timedelta(hours=1)
        else:
            # Default 24 hours
            current_time = datetime.now(timezone.utc)
            for _ in range(24):
                timestamps.append(current_time)
                current_time += timedelta(hours=1)
        
        # Simple convergence model (converge toward 0.5 or maintain direction)
        mean_path = []
        lower_bound = []
        upper_bound = []
        volatility_path = []
        
        for i, ts in enumerate(timestamps):
            hours_elapsed = i
            
            # Simple mean reversion toward 0.5
            target_price = Decimal("0.5")
            convergence_factor = 1.0 - (1.0 / (1.0 + convergence_model.convergence_rate * hours_elapsed))
            expected_price = current_price + (target_price - current_price) * Decimal(str(convergence_factor))
            
            # Volatility decreases over time
            current_vol = convergence_model.volatility * (1.0 - convergence_model.volatility_decay * hours_elapsed / 24)
            
            mean_path.append(expected_price)
            lower_bound.append(expected_price * Decimal(str(1 - current_vol)))
            upper_bound.append(expected_price * Decimal(str(1 + current_vol)))
            volatility_path.append(current_vol)
        
        return PricePath(
            timestamps=timestamps,
            mean_path=mean_path,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            volatility=volatility_path,
        )
    
    def detect_acceleration_phase(
        self, market: Market, as_of_time: Optional[datetime] = None
    ) -> bool:
        """Check if market has entered final convergence phase.
        
        Args:
            market: Market to check
            as_of_time: Evaluate as of this time (for backtests); default utcnow()
        
        Returns:
            True if in acceleration phase
        """
        if not market.end_date:
            return False
        now = as_of_time or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        end_date = market.end_date
        if end_date.tzinfo is None:
            end_date = end_date.replace(tzinfo=timezone.utc)
        convergence_model = self.calculate_convergence_rate(market, as_of_time=now)
        time_to_close = end_date - now
        return time_to_close < convergence_model.acceleration_threshold
