"""
Whale Performance Tracker.

Tracks large traders ("whales") and their historical performance to identify
"smart money" vs "dumb money". This enables following informed traders and
fading uninformed ones.

Key metrics per whale:
- Win rate (P&L per trade)
- Sharpe ratio
- Average return
- Market selection (categories they perform well in)
- Timing quality
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from collections import defaultdict
import statistics

from polytrader.core.logging import get_logger
from polytrader.core.types import SignalDirection

logger = get_logger(__name__)


@dataclass
class WhaleTrade:
    """Record of a single whale trade."""
    trade_id: str
    whale_address: str
    market_id: str
    outcome_id: str
    direction: SignalDirection  # LONG = buy, SHORT = sell
    size: Decimal  # USD value
    price: float  # Entry price
    timestamp: datetime
    
    # Filled when trade resolves
    exit_price: Optional[float] = None
    realized_pnl: Optional[Decimal] = None
    return_pct: Optional[float] = None
    was_profitable: Optional[bool] = None
    exit_timestamp: Optional[datetime] = None


@dataclass
class WhaleProfile:
    """Performance profile for a whale."""
    address: str
    
    # Performance metrics
    total_trades: int = 0
    resolved_trades: int = 0
    win_rate: float = 0.0
    avg_return: float = 0.0
    total_pnl: Decimal = Decimal("0")
    sharpe: float = 0.0
    
    # Volume metrics
    total_volume: Decimal = Decimal("0")
    avg_trade_size: Decimal = Decimal("0")
    
    # Category performance
    category_performance: dict[str, dict] = field(default_factory=dict)
    
    # Timing metrics
    timing_score: float = 0.5  # How early they enter vs market move
    
    # Classification
    is_smart_money: bool = False
    smart_money_score: float = 0.0  # 0-1, higher = smarter
    
    # Recent activity
    last_trade: Optional[datetime] = None
    active_positions: int = 0
    
    # Timestamps
    first_seen: Optional[datetime] = None
    last_updated: Optional[datetime] = None


@dataclass
class WhaleActivity:
    """Recent whale activity in a market."""
    market_id: str
    outcome_id: str
    
    # Aggregate activity
    smart_money_buy_volume: Decimal = Decimal("0")
    smart_money_sell_volume: Decimal = Decimal("0")
    dumb_money_buy_volume: Decimal = Decimal("0")
    dumb_money_sell_volume: Decimal = Decimal("0")
    
    # Net flows
    smart_money_flow: Decimal = Decimal("0")  # Positive = buying
    total_whale_flow: Decimal = Decimal("0")
    
    # Counts
    smart_buyer_count: int = 0
    smart_seller_count: int = 0
    whale_count: int = 0
    
    # Derived signals
    smart_money_consensus: float = 0.0  # -1 to 1 (selling to buying)
    flow_imbalance: float = 0.0  # -1 to 1


class WhaleTracker:
    """
    Tracks whale trading performance and generates smart money signals.
    
    This class maintains profiles for large traders and uses their historical
    performance to weight their current activity. The goal is to follow
    traders who have demonstrated edge and fade those who haven't.
    
    "Smart Money" criteria:
    - Win rate > 55%
    - Sharpe > 0.5
    - At least 20 resolved trades
    - Profitable over 90 days
    
    Example:
        ```python
        tracker = WhaleTracker()
        
        # Record a whale trade
        tracker.record_trade(
            whale_address="0x1234...",
            market_id="market_a",
            outcome_id="yes",
            direction=SignalDirection.LONG,
            size=Decimal("5000"),
            price=0.65,
        )
        
        # Later, record outcome
        tracker.record_outcome(
            trade_id=trade_id,
            exit_price=0.80,
        )
        
        # Get whale activity for a market
        activity = tracker.get_market_activity("market_a", "yes")
        print(f"Smart money flow: ${activity.smart_money_flow}")
        
        # Check if address is smart money
        is_smart = tracker.is_smart_money("0x1234...")
        ```
    """
    
    def __init__(
        self,
        min_trades_for_classification: int = 20,
        min_win_rate_for_smart: float = 0.55,
        min_sharpe_for_smart: float = 0.5,
        whale_threshold: Decimal = Decimal("1000"),  # Minimum trade size
        lookback_days: int = 90,
    ):
        """
        Initialize whale tracker.
        
        Args:
            min_trades_for_classification: Minimum trades to classify as smart/dumb.
            min_win_rate_for_smart: Minimum win rate for smart money.
            min_sharpe_for_smart: Minimum Sharpe for smart money.
            whale_threshold: Minimum trade size to be considered whale.
            lookback_days: Days of history to consider for performance.
        """
        self.min_trades = min_trades_for_classification
        self.min_win_rate = min_win_rate_for_smart
        self.min_sharpe = min_sharpe_for_smart
        self.whale_threshold = whale_threshold
        self.lookback_days = lookback_days
        
        # Storage
        self._trades: dict[str, WhaleTrade] = {}  # trade_id -> trade
        self._whale_trades: dict[str, list[str]] = defaultdict(list)  # address -> [trade_ids]
        self._market_trades: dict[str, list[str]] = defaultdict(list)  # market_id -> [trade_ids]
        
        # Profiles
        self._profiles: dict[str, WhaleProfile] = {}  # address -> profile
        
        # Cache
        self._market_activity_cache: dict[str, tuple[datetime, WhaleActivity]] = {}
        self._cache_ttl = timedelta(minutes=5)
    
    def record_trade(
        self,
        whale_address: str,
        market_id: str,
        outcome_id: str,
        direction: SignalDirection,
        size: Decimal,
        price: float,
        timestamp: Optional[datetime] = None,
    ) -> str:
        """
        Record a new whale trade.
        
        Args:
            whale_address: Trader's address.
            market_id: Market ID.
            outcome_id: Outcome ID.
            direction: LONG (buy) or SHORT (sell).
            size: Trade size in USD.
            price: Entry price.
            timestamp: Trade timestamp.
        
        Returns:
            Trade ID for future reference.
        """
        # Skip if below whale threshold
        if size < self.whale_threshold:
            return ""
        
        timestamp = timestamp or datetime.now(timezone.utc)
        trade_id = f"{whale_address}_{market_id}_{outcome_id}_{timestamp.timestamp()}"
        
        trade = WhaleTrade(
            trade_id=trade_id,
            whale_address=whale_address,
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            size=size,
            price=price,
            timestamp=timestamp,
        )
        
        self._trades[trade_id] = trade
        self._whale_trades[whale_address].append(trade_id)
        self._market_trades[f"{market_id}_{outcome_id}"].append(trade_id)
        
        # Ensure profile exists
        if whale_address not in self._profiles:
            self._profiles[whale_address] = WhaleProfile(
                address=whale_address,
                first_seen=timestamp,
            )
        
        profile = self._profiles[whale_address]
        profile.total_trades += 1
        profile.total_volume += size
        profile.last_trade = timestamp
        profile.active_positions += 1
        profile.last_updated = datetime.now(timezone.utc)
        
        # Invalidate market activity cache
        cache_key = f"{market_id}_{outcome_id}"
        if cache_key in self._market_activity_cache:
            del self._market_activity_cache[cache_key]
        
        logger.debug(
            "whale_trade_recorded",
            trade_id=trade_id,
            whale=whale_address[:10] + "...",
            market_id=market_id,
            direction=direction.value,
            size=float(size),
            price=price,
        )
        
        return trade_id
    
    def record_outcome(
        self,
        trade_id: str,
        exit_price: float,
        exit_timestamp: Optional[datetime] = None,
    ) -> bool:
        """
        Record the outcome of a trade.
        
        Args:
            trade_id: ID of the trade.
            exit_price: Final price when position closed.
            exit_timestamp: When position was closed.
        
        Returns:
            True if outcome recorded, False if trade not found.
        """
        if trade_id not in self._trades:
            return False
        
        trade = self._trades[trade_id]
        
        # Calculate P&L
        if trade.direction == SignalDirection.LONG:
            return_pct = (exit_price - trade.price) / trade.price
        else:
            return_pct = (trade.price - exit_price) / trade.price
        
        realized_pnl = trade.size * Decimal(str(return_pct))
        was_profitable = return_pct > 0
        
        trade.exit_price = exit_price
        trade.return_pct = return_pct
        trade.realized_pnl = realized_pnl
        trade.was_profitable = was_profitable
        trade.exit_timestamp = exit_timestamp or datetime.now(timezone.utc)
        
        # Update profile
        profile = self._profiles.get(trade.whale_address)
        if profile:
            profile.resolved_trades += 1
            profile.total_pnl += realized_pnl
            profile.active_positions = max(0, profile.active_positions - 1)
            profile.last_updated = datetime.now(timezone.utc)
            
            # Recalculate metrics
            self._recalculate_profile_metrics(trade.whale_address)
        
        logger.debug(
            "whale_outcome_recorded",
            trade_id=trade_id,
            return_pct=return_pct,
            was_profitable=was_profitable,
        )
        
        return True
    
    def _recalculate_profile_metrics(self, whale_address: str):
        """Recalculate performance metrics for a whale."""
        trade_ids = self._whale_trades.get(whale_address, [])
        trades = [self._trades[tid] for tid in trade_ids if tid in self._trades]
        
        # Filter to lookback period
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        recent_trades = [t for t in trades if t.timestamp >= cutoff]
        resolved = [t for t in recent_trades if t.return_pct is not None]
        
        profile = self._profiles.get(whale_address)
        if not profile:
            return
        
        if len(resolved) < 3:
            return  # Not enough data
        
        # Win rate
        wins = sum(1 for t in resolved if t.was_profitable)
        profile.win_rate = wins / len(resolved)
        
        # Average return
        returns = [t.return_pct for t in resolved]
        profile.avg_return = statistics.mean(returns)
        
        # Sharpe ratio
        if len(returns) > 1:
            try:
                avg_ret = statistics.mean(returns)
                std_ret = statistics.stdev(returns)
                profile.sharpe = (avg_ret / std_ret) * (252 ** 0.5) if std_ret > 0 else 0.0
            except (ValueError, ZeroDivisionError, TypeError) as e:
                logger.debug(f"Sharpe calculation skipped: {e}")
                profile.sharpe = 0.0
        
        # Average trade size
        if recent_trades:
            profile.avg_trade_size = statistics.mean([float(t.size) for t in recent_trades])
        
        # Calculate timing score (how early they enter relative to eventual move)
        # Higher score = better timing
        timing_scores = []
        for trade in resolved:
            if trade.direction == SignalDirection.LONG and trade.exit_price > trade.price:
                # Good long: How much of the move did they capture?
                move = trade.exit_price - trade.price
                # Assume they entered at price, max possible move would be to 1.0
                max_possible = 1.0 - trade.price
                timing_scores.append(move / max_possible if max_possible > 0 else 0.5)
            elif trade.direction == SignalDirection.SHORT and trade.exit_price < trade.price:
                move = trade.price - trade.exit_price
                max_possible = trade.price
                timing_scores.append(move / max_possible if max_possible > 0 else 0.5)
        
        if timing_scores:
            profile.timing_score = statistics.mean(timing_scores)
        
        # Smart money classification
        is_smart = (
            len(resolved) >= self.min_trades and
            profile.win_rate >= self.min_win_rate and
            profile.sharpe >= self.min_sharpe
        )
        profile.is_smart_money = is_smart
        
        # Smart money score (0-1)
        if len(resolved) >= self.min_trades:
            # Weighted combination of metrics
            win_rate_score = min(1.0, profile.win_rate / 0.70)  # 70% win rate = 1.0
            sharpe_score = min(1.0, max(0, profile.sharpe) / 1.5)  # Sharpe 1.5 = 1.0
            timing_score = profile.timing_score
            volume_score = min(1.0, float(profile.total_volume) / 50000)  # $50k total = 1.0
            
            profile.smart_money_score = (
                win_rate_score * 0.35 +
                sharpe_score * 0.30 +
                timing_score * 0.20 +
                volume_score * 0.15
            )
        else:
            profile.smart_money_score = 0.0
    
    def get_whale_profile(self, whale_address: str) -> Optional[WhaleProfile]:
        """Get performance profile for a whale."""
        return self._profiles.get(whale_address)
    
    def is_smart_money(self, whale_address: str) -> bool:
        """Check if an address is classified as smart money."""
        profile = self._profiles.get(whale_address)
        return profile.is_smart_money if profile else False
    
    def get_smart_money_score(self, whale_address: str) -> float:
        """Get smart money score for an address (0-1)."""
        profile = self._profiles.get(whale_address)
        return profile.smart_money_score if profile else 0.0
    
    def get_market_activity(
        self,
        market_id: str,
        outcome_id: str,
        lookback_hours: float = 24.0,
    ) -> WhaleActivity:
        """
        Get aggregated whale activity for a market.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            lookback_hours: Hours of activity to aggregate.
        
        Returns:
            WhaleActivity with smart money flows.
        """
        cache_key = f"{market_id}_{outcome_id}"
        
        # Check cache
        if cache_key in self._market_activity_cache:
            cached_time, cached_activity = self._market_activity_cache[cache_key]
            if datetime.now(timezone.utc) - cached_time < self._cache_ttl:
                return cached_activity
        
        # Calculate activity
        activity = WhaleActivity(market_id=market_id, outcome_id=outcome_id)
        
        trade_ids = self._market_trades.get(cache_key, [])
        cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
        seen_whales = set()
        
        for trade_id in trade_ids:
            trade = self._trades.get(trade_id)
            if not trade or trade.timestamp < cutoff:
                continue
            
            is_smart = self.is_smart_money(trade.whale_address)
            smart_score = self.get_smart_money_score(trade.whale_address)
            
            # Weight by smart money score
            weighted_size = trade.size * Decimal(str(max(0.1, smart_score)))
            
            if trade.direction == SignalDirection.LONG:
                if is_smart:
                    activity.smart_money_buy_volume += weighted_size
                    activity.smart_buyer_count += 1
                else:
                    activity.dumb_money_buy_volume += trade.size
            else:
                if is_smart:
                    activity.smart_money_sell_volume += weighted_size
                    activity.smart_seller_count += 1
                else:
                    activity.dumb_money_sell_volume += trade.size
            
            seen_whales.add(trade.whale_address)
        
        activity.whale_count = len(seen_whales)
        
        # Calculate net flows
        activity.smart_money_flow = activity.smart_money_buy_volume - activity.smart_money_sell_volume
        activity.total_whale_flow = (
            activity.smart_money_buy_volume + activity.dumb_money_buy_volume -
            activity.smart_money_sell_volume - activity.dumb_money_sell_volume
        )
        
        # Smart money consensus (-1 to 1)
        total_smart = activity.smart_money_buy_volume + activity.smart_money_sell_volume
        if total_smart > 0:
            activity.smart_money_consensus = float(activity.smart_money_flow / total_smart)
        
        # Flow imbalance
        total_flow = (
            activity.smart_money_buy_volume + activity.dumb_money_buy_volume +
            activity.smart_money_sell_volume + activity.dumb_money_sell_volume
        )
        if total_flow > 0:
            activity.flow_imbalance = float(activity.total_whale_flow / total_flow)
        
        # Cache result
        self._market_activity_cache[cache_key] = (datetime.now(timezone.utc), activity)
        
        return activity
    
    def get_top_smart_whales(self, limit: int = 10) -> list[WhaleProfile]:
        """Get top performing smart money whales."""
        smart_whales = [
            p for p in self._profiles.values()
            if p.is_smart_money and p.resolved_trades >= self.min_trades
        ]
        
        # Sort by smart money score
        smart_whales.sort(key=lambda p: p.smart_money_score, reverse=True)
        
        return smart_whales[:limit]
    
    def get_whale_positions_in_market(
        self,
        market_id: str,
        outcome_id: str,
    ) -> list[tuple[str, SignalDirection, Decimal, bool]]:
        """
        Get current whale positions in a market.
        
        Returns:
            List of (whale_address, direction, size, is_smart_money) tuples.
        """
        cache_key = f"{market_id}_{outcome_id}"
        trade_ids = self._market_trades.get(cache_key, [])
        
        positions = []
        for trade_id in trade_ids:
            trade = self._trades.get(trade_id)
            if not trade or trade.exit_price is not None:
                continue  # Only active positions
            
            is_smart = self.is_smart_money(trade.whale_address)
            positions.append((
                trade.whale_address,
                trade.direction,
                trade.size,
                is_smart,
            ))
        
        return positions
    
    def get_summary_report(self) -> str:
        """Generate human-readable summary report."""
        lines = [
            "=" * 70,
            "WHALE TRACKER REPORT",
            f"Generated: {datetime.now(timezone.utc).isoformat()}",
            "=" * 70,
            "",
            f"Total Whales Tracked: {len(self._profiles)}",
            f"Total Trades: {len(self._trades)}",
            "",
        ]
        
        # Smart money stats
        smart_whales = [p for p in self._profiles.values() if p.is_smart_money]
        lines.append(f"Smart Money Whales: {len(smart_whales)}")
        
        if smart_whales:
            avg_win_rate = statistics.mean([p.win_rate for p in smart_whales])
            avg_sharpe = statistics.mean([p.sharpe for p in smart_whales])
            lines.append(f"  Average Win Rate: {avg_win_rate:.1%}")
            lines.append(f"  Average Sharpe: {avg_sharpe:.2f}")
        
        # Top performers
        lines.append("")
        lines.append("TOP SMART MONEY WHALES:")
        lines.append("-" * 40)
        
        for whale in self.get_top_smart_whales(5):
            lines.append(f"  {whale.address[:10]}...")
            lines.append(f"    Score: {whale.smart_money_score:.2f}")
            lines.append(f"    Win Rate: {whale.win_rate:.1%}")
            lines.append(f"    Sharpe: {whale.sharpe:.2f}")
            lines.append(f"    Trades: {whale.resolved_trades}")
            lines.append("")
        
        lines.append("=" * 70)
        
        return "\n".join(lines)


# Singleton instance
_tracker: Optional[WhaleTracker] = None


def get_whale_tracker() -> WhaleTracker:
    """Get or create singleton whale tracker instance."""
    global _tracker
    if _tracker is None:
        _tracker = WhaleTracker()
    return _tracker
