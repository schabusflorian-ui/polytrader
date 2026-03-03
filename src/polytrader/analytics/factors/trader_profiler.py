"""
Trader Profiler Service.

Analyzes trader behavior to identify 'smart money', whales, and profitable traders.
This service profiles individual traders based on their trading history and calculates
metrics that feed into the factor analysis system.

Key Use Cases:
- Factor Analysis: smart_money_factor calculation
- Whale Tracking: Identify large traders for monitoring
- Copytrading: Find profitable traders to follow
- Risk Management: Track aggressive traders
- Statistics: Market participant analysis
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.data_client import DataClient

logger = get_logger(__name__)


@dataclass
class TraderProfile:
    """Profile of a single trader's behavior and performance."""
    
    trader_id: str
    
    # Trading metrics
    total_trades: int = 0
    profitable_trades: int = 0
    losing_trades: int = 0
    win_rate: Optional[float] = None
    
    # P&L metrics
    total_pnl: Decimal = Decimal("0")
    realized_pnl: Decimal = Decimal("0")
    unrealized_pnl: Decimal = Decimal("0")
    max_profit: Optional[Decimal] = None
    max_loss: Optional[Decimal] = None
    
    # Position sizing
    avg_position_size: Optional[Decimal] = None
    max_position_size: Optional[Decimal] = None
    total_volume_traded: Decimal = Decimal("0")
    
    # Behavioral metrics
    avg_hold_duration_hours: Optional[float] = None
    median_hold_duration_hours: Optional[float] = None
    trade_frequency_per_day: Optional[float] = None
    preferred_categories: List[str] = None
    
    # Classification
    trader_tier: Optional[str] = None  # 'whale', 'profitable', 'average', 'novice'
    risk_profile: Optional[str] = None  # 'conservative', 'moderate', 'aggressive'
    trading_style: Optional[str] = None  # 'scalper', 'day_trader', 'swing_trader', 'investor'
    
    # Timestamps
    first_trade_date: Optional[datetime] = None
    last_trade_date: Optional[datetime] = None


class TraderProfiler:
    """
    Service for profiling trader behavior and identifying smart money.
    
    This service analyzes historical trading data to:
    1. Calculate trader performance metrics (win rate, P&L, etc.)
    2. Classify traders into tiers (whale, profitable, average, novice)
    3. Identify trading styles and risk profiles
    4. Support factor analysis with trader behavior data
    
    NOTE: Due to Polymarket API limitations, we can only track traders who
    interact with OUR system. We don't have access to global Polymarket trader data.
    This means we're profiling our own trading activity, not external market participants.
    
    For factor analysis, we'll adapt by:
    - Using aggregate market metrics (liquidity, volume) as proxies
    - Focusing on orderbook analysis for "smart money" signals
    - Tracking our own strategy performance over time
    """
    
    def __init__(self, session: AsyncSession, data_client: Optional[DataClient] = None):
        """
        Initialize the TraderProfiler.
        
        Args:
            session: SQLAlchemy async session for database access
            data_client: Polymarket Data API client for fetching user positions
        """
        self.session = session
        self.data_client = data_client or DataClient()
        self.logger = logger
    
    def _anonymize_trader_id(self, raw_id: str) -> str:
        """
        Create anonymous hash of trader identifier.
        
        Args:
            raw_id: Raw trader identifier (e.g., wallet address, user ID)
            
        Returns:
            SHA256 hash of the identifier
        """
        return hashlib.sha256(raw_id.encode()).hexdigest()[:32]
    
    async def profile_trader(
        self,
        trader_id: str,
        lookback_days: int = 90
    ) -> TraderProfile:
        """
        Calculate comprehensive profile for a single trader.
        
        Args:
            trader_id: Trader identifier (will be anonymized)
            lookback_days: Days of history to analyze (default: 90)
            
        Returns:
            TraderProfile with all calculated metrics
        """
        anon_trader_id = self._anonymize_trader_id(trader_id)
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Query trader's trades from database
        query = text("""
            SELECT 
                COUNT(*) as total_trades,
                SUM(CASE WHEN (price - entry_price) * quantity > 0 THEN 1 ELSE 0 END) as profitable_trades,
                SUM((price - entry_price) * quantity) as total_pnl,
                AVG(quantity * price) as avg_position_size,
                MAX(quantity * price) as max_position_size,
                SUM(quantity * price) as total_volume,
                MIN(timestamp) as first_trade,
                MAX(timestamp) as last_trade
            FROM trades
            WHERE broker_trade_id = :trader_id
              AND timestamp >= :cutoff_date
        """)
        
        result = await self.session.execute(
            query,
            {"trader_id": trader_id, "cutoff_date": cutoff_date}
        )
        row = result.fetchone()
        
        if not row or row.total_trades == 0:
            self.logger.warning("no_trades_found", trader_id=anon_trader_id)
            return TraderProfile(trader_id=anon_trader_id)
        
        # Calculate metrics
        total_trades = row.total_trades or 0
        profitable_trades = row.profitable_trades or 0
        losing_trades = total_trades - profitable_trades
        win_rate = profitable_trades / total_trades if total_trades > 0 else None
        
        # Build profile
        profile = TraderProfile(
            trader_id=anon_trader_id,
            total_trades=total_trades,
            profitable_trades=profitable_trades,
            losing_trades=losing_trades,
            win_rate=win_rate,
            total_pnl=Decimal(str(row.total_pnl or 0)),
            avg_position_size=Decimal(str(row.avg_position_size or 0)),
            max_position_size=Decimal(str(row.max_position_size or 0)),
            total_volume_traded=Decimal(str(row.total_volume or 0)),
            first_trade_date=row.first_trade,
            last_trade_date=row.last_trade
        )
        
        # Calculate derived metrics
        profile.trader_tier = self._calculate_trader_tier(profile)
        profile.risk_profile = self._calculate_risk_profile(profile)
        profile.trading_style = self._calculate_trading_style(profile)
        
        return profile
    
    def _calculate_trader_tier(self, profile: TraderProfile) -> str:
        """
        Classify trader into tier based on volume and performance.
        
        Tiers:
        - whale: > $100k volume OR > $10k average position
        - profitable: Win rate > 55% and positive P&L
        - average: Win rate 45-55%
        - novice: Win rate < 45% or < 10 trades
        """
        if profile.total_volume_traded > 100000 or (profile.avg_position_size and profile.avg_position_size > 10000):
            return "whale"
        
        if profile.total_trades < 10:
            return "novice"
        
        if profile.win_rate and profile.win_rate > 0.55 and profile.total_pnl > 0:
            return "profitable"
        
        if profile.win_rate and 0.45 <= profile.win_rate <= 0.55:
            return "average"
        
        return "novice"
    
    def _calculate_risk_profile(self, profile: TraderProfile) -> str:
        """
        Classify trader's risk profile based on position sizing.
        
        Profiles:
        - aggressive: Large positions relative to total volume
        - moderate: Balanced position sizing
        - conservative: Small, careful positions
        """
        if not profile.avg_position_size or not profile.total_volume_traded:
            return "unknown"
        
        avg_pct = float(profile.avg_position_size) / float(profile.total_volume_traded)
        
        if avg_pct > 0.2:  # > 20% of volume in average position
            return "aggressive"
        elif avg_pct > 0.05:  # 5-20%
            return "moderate"
        else:
            return "conservative"
    
    def _calculate_trading_style(self, profile: TraderProfile) -> str:
        """
        Classify trading style based on frequency and hold duration.
        
        Styles:
        - scalper: Very high frequency, short holds
        - day_trader: Daily trades, intraday holds
        - swing_trader: Weekly frequency, multi-day holds
        - investor: Low frequency, long holds
        """
        if not profile.total_trades or not profile.first_trade_date or not profile.last_trade_date:
            return "unknown"
        
        days_active = (profile.last_trade_date - profile.first_trade_date).days
        if days_active == 0:
            days_active = 1
        
        trades_per_day = profile.total_trades / days_active
        
        if trades_per_day > 10:
            return "scalper"
        elif trades_per_day > 1:
            return "day_trader"
        elif trades_per_day > 0.2:  # > 1 trade per week
            return "swing_trader"
        else:
            return "investor"
    
    async def identify_whales(
        self,
        min_volume_threshold: Decimal = Decimal("100000"),
        limit: int = 100
    ) -> List[str]:
        """
        Identify whale traders (large volume traders).
        
        Args:
            min_volume_threshold: Minimum total volume to qualify as whale (default: $100k)
            limit: Maximum number of whales to return
            
        Returns:
            List of anonymized trader IDs
        """
        query = text("""
            SELECT trader_id
            FROM trader_profiles
            WHERE total_volume_traded >= :threshold
              AND trader_tier = 'whale'
            ORDER BY total_volume_traded DESC
            LIMIT :limit
        """)
        
        result = await self.session.execute(
            query,
            {"threshold": float(min_volume_threshold), "limit": limit}
        )
        
        return [row.trader_id for row in result.fetchall()]
    
    async def update_all_trader_profiles(self, lookback_days: int = 90) -> int:
        """
        Update profiles for all traders in the database.
        
        This is a batch operation that should be run periodically (e.g., daily)
        to keep trader profiles up to date.
        
        Args:
            lookback_days: Days of history to analyze
            
        Returns:
            Number of profiles updated
        """
        self.logger.info("updating_all_trader_profiles", lookback_days=lookback_days)
        
        # Get list of unique trader IDs from trades
        query = text("""
            SELECT DISTINCT broker_trade_id as trader_id
            FROM trades
            WHERE broker_trade_id IS NOT NULL
              AND timestamp >= :cutoff_date
        """)
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        result = await self.session.execute(query, {"cutoff_date": cutoff_date})
        
        trader_ids = [row.trader_id for row in result.fetchall()]
        updated_count = 0
        
        for trader_id in trader_ids:
            try:
                profile = await self.profile_trader(trader_id, lookback_days)
                await self._save_profile(profile)
                updated_count += 1
            except Exception as e:
                self.logger.error(
                    "profile_update_failed",
                    trader_id=profile.trader_id if profile else trader_id,
                    error=str(e)
                )
        
        await self.session.commit()
        
        self.logger.info(
            "trader_profiles_updated",
            count=updated_count,
            total_traders=len(trader_ids)
        )
        
        return updated_count
    
    async def _save_profile(self, profile: TraderProfile) -> None:
        """
        Save or update trader profile in database.
        
        Args:
            profile: TraderProfile to save
        """
        query = text("""
            INSERT INTO trader_profiles (
                trader_id, total_trades, profitable_trades, losing_trades, win_rate,
                total_pnl, realized_pnl, unrealized_pnl, max_profit, max_loss,
                avg_position_size, max_position_size, total_volume_traded,
                avg_hold_duration_hours, median_hold_duration_hours, trade_frequency_per_day,
                trader_tier, risk_profile, trading_style,
                first_trade_date, last_trade_date, updated_at
            ) VALUES (
                :trader_id, :total_trades, :profitable_trades, :losing_trades, :win_rate,
                :total_pnl, :realized_pnl, :unrealized_pnl, :max_profit, :max_loss,
                :avg_position_size, :max_position_size, :total_volume_traded,
                :avg_hold_duration_hours, :median_hold_duration_hours, :trade_frequency_per_day,
                :trader_tier, :risk_profile, :trading_style,
                :first_trade_date, :last_trade_date, NOW()
            )
            ON CONFLICT (trader_id) DO UPDATE SET
                total_trades = EXCLUDED.total_trades,
                profitable_trades = EXCLUDED.profitable_trades,
                losing_trades = EXCLUDED.losing_trades,
                win_rate = EXCLUDED.win_rate,
                total_pnl = EXCLUDED.total_pnl,
                realized_pnl = EXCLUDED.realized_pnl,
                unrealized_pnl = EXCLUDED.unrealized_pnl,
                max_profit = EXCLUDED.max_profit,
                max_loss = EXCLUDED.max_loss,
                avg_position_size = EXCLUDED.avg_position_size,
                max_position_size = EXCLUDED.max_position_size,
                total_volume_traded = GREATEST(EXCLUDED.total_volume_traded, trader_profiles.total_volume_traded),
                avg_hold_duration_hours = EXCLUDED.avg_hold_duration_hours,
                median_hold_duration_hours = EXCLUDED.median_hold_duration_hours,
                trade_frequency_per_day = EXCLUDED.trade_frequency_per_day,
                trader_tier = CASE
                    WHEN trader_profiles.trader_tier = 'whale' THEN 'whale'
                    ELSE EXCLUDED.trader_tier
                END,
                risk_profile = EXCLUDED.risk_profile,
                trading_style = EXCLUDED.trading_style,
                first_trade_date = EXCLUDED.first_trade_date,
                last_trade_date = EXCLUDED.last_trade_date,
                updated_at = NOW()
        """)
        
        await self.session.execute(query, {
            "trader_id": profile.trader_id,
            "total_trades": profile.total_trades,
            "profitable_trades": profile.profitable_trades,
            "losing_trades": profile.losing_trades,
            "win_rate": profile.win_rate,
            "total_pnl": float(profile.total_pnl),
            "realized_pnl": float(profile.realized_pnl),
            "unrealized_pnl": float(profile.unrealized_pnl),
            "max_profit": float(profile.max_profit) if profile.max_profit else None,
            "max_loss": float(profile.max_loss) if profile.max_loss else None,
            "avg_position_size": float(profile.avg_position_size) if profile.avg_position_size else None,
            "max_position_size": float(profile.max_position_size) if profile.max_position_size else None,
            "total_volume_traded": float(profile.total_volume_traded),
            "avg_hold_duration_hours": profile.avg_hold_duration_hours,
            "median_hold_duration_hours": profile.median_hold_duration_hours,
            "trade_frequency_per_day": profile.trade_frequency_per_day,
            "trader_tier": profile.trader_tier,
            "risk_profile": profile.risk_profile,
            "trading_style": profile.trading_style,
            "first_trade_date": profile.first_trade_date,
            "last_trade_date": profile.last_trade_date
        })
    
    async def get_profile(self, trader_id: str) -> Optional[TraderProfile]:
        """
        Get existing trader profile from database.
        
        Args:
            trader_id: Anonymized trader ID
            
        Returns:
            TraderProfile if found, None otherwise
        """
        query = text("""
            SELECT *
            FROM trader_profiles
            WHERE trader_id = :trader_id
        """)
        
        result = await self.session.execute(query, {"trader_id": trader_id})
        row = result.fetchone()
        
        if not row:
            return None
        
        return TraderProfile(
            trader_id=row.trader_id,
            total_trades=row.total_trades,
            profitable_trades=row.profitable_trades,
            losing_trades=row.losing_trades,
            win_rate=float(row.win_rate) if row.win_rate else None,
            total_pnl=Decimal(str(row.total_pnl)),
            realized_pnl=Decimal(str(row.realized_pnl)),
            unrealized_pnl=Decimal(str(row.unrealized_pnl)),
            max_profit=Decimal(str(row.max_profit)) if row.max_profit else None,
            max_loss=Decimal(str(row.max_loss)) if row.max_loss else None,
            avg_position_size=Decimal(str(row.avg_position_size)) if row.avg_position_size else None,
            max_position_size=Decimal(str(row.max_position_size)) if row.max_position_size else None,
            total_volume_traded=Decimal(str(row.total_volume_traded)),
            avg_hold_duration_hours=float(row.avg_hold_duration_hours) if row.avg_hold_duration_hours else None,
            median_hold_duration_hours=float(row.median_hold_duration_hours) if row.median_hold_duration_hours else None,
            trade_frequency_per_day=float(row.trade_frequency_per_day) if row.trade_frequency_per_day else None,
            trader_tier=row.trader_tier,
            risk_profile=row.risk_profile,
            trading_style=row.trading_style,
            first_trade_date=row.first_trade_date,
            last_trade_date=row.last_trade_date
        )
    
    async def profile_trader_from_api(
        self,
        wallet_address: str
    ) -> Optional[TraderProfile]:
        """
        Profile a trader using real Polymarket API position data.
        
        This method leverages the Polymarket Data API /positions endpoint to get
        comprehensive trader performance data including:
        - All current positions
        - Real cash P&L (realized + unrealized)
        - Actual win rate from position outcomes
        - Position sizes and entry prices
        - Market preferences
        
        Args:
            wallet_address: Ethereum wallet address (0x-prefixed, 40 hex chars)
            
        Returns:
            TraderProfile with metrics calculated from API data, or None if no data
        """
        try:
            # Fetch ALL positions via pagination (API caps at 500 per call).
            # Sort by CURRENT value (not CASHPNL) to avoid biasing which
            # positions we see first — we need all of them for accurate win_rate.
            positions = []
            offset = 0
            page_size = 500
            while offset <= 10000:  # API max offset is 10000
                page = self.data_client.get_user_positions(
                    user=wallet_address,
                    limit=page_size,
                    offset=offset,
                    sort_by="CURRENT",
                    sort_direction="DESC",
                )
                if not page:
                    break
                positions.extend(page)
                if len(page) < page_size:
                    break  # Last page
                offset += page_size

            if not positions:
                self.logger.info(
                    "no_positions_found_for_trader",
                    address=wallet_address[:10]
                )
                return None
            
            # Calculate metrics from API position data
            total_positions = len(positions)
            
            # P&L metrics
            total_cash_pnl = sum(Decimal(str(p.get('cashPnl', 0))) for p in positions)
            total_realized_pnl = sum(Decimal(str(p.get('realizedPnl', 0))) for p in positions)
            unrealized_pnl = total_cash_pnl - total_realized_pnl
            
            # Win rate calculation
            profitable_positions = len([p for p in positions if p.get('cashPnl', 0) > 0])
            losing_positions = total_positions - profitable_positions
            win_rate = profitable_positions / total_positions if total_positions > 0 else 0
            
            # Position sizing
            position_sizes = [Decimal(str(p.get('currentValue', 0))) for p in positions]
            avg_position_size = sum(position_sizes) / len(position_sizes) if position_sizes else Decimal("0")
            max_position_size = max(position_sizes) if position_sizes else Decimal("0")
            
            # Volume calculation
            total_volume = sum(Decimal(str(p.get('totalBought', 0))) for p in positions)
            
            # P&L extremes
            pnl_values = [Decimal(str(p.get('cashPnl', 0))) for p in positions]
            max_profit = max(pnl_values) if pnl_values else Decimal("0")
            max_loss = min(pnl_values) if pnl_values else Decimal("0")
            
            # Category preferences
            categories = [p.get('category', 'Unknown') for p in positions if p.get('category')]
            preferred_categories = list(set(categories))[:5]  # Top 5 categories
            
            # Classify trader tier based on real data
            if total_volume > 100000:
                tier = "whale"
            elif win_rate > 0.55 and total_cash_pnl > 0:
                tier = "profitable"
            elif win_rate > 0.50:
                tier = "active"
            else:
                tier = "casual"
            
            # Classify risk profile based on position sizing
            if max_position_size > avg_position_size * 5:
                risk_profile = "aggressive"
            elif max_position_size > avg_position_size * 2:
                risk_profile = "moderate"
            else:
                risk_profile = "conservative"
            
            # Create profile
            profile = TraderProfile(
                trader_id=wallet_address,
                total_trades=total_positions,
                profitable_trades=profitable_positions,
                losing_trades=losing_positions,
                win_rate=win_rate,
                total_pnl=total_cash_pnl,
                realized_pnl=total_realized_pnl,
                unrealized_pnl=unrealized_pnl,
                max_profit=max_profit,
                max_loss=max_loss,
                avg_position_size=avg_position_size,
                max_position_size=max_position_size,
                total_volume_traded=total_volume,
                preferred_categories=preferred_categories,
                trader_tier=tier,
                risk_profile=risk_profile,
                trading_style="api_derived",  # Can't determine style from positions alone
                first_trade_date=None,  # Not available from positions API
                last_trade_date=datetime.now(timezone.utc)  # Approximate with current time
            )
            
            self.logger.info(
                "trader_profiled_from_api",
                address=wallet_address[:10],
                positions=total_positions,
                win_rate=win_rate,
                pnl=float(total_cash_pnl),
                tier=tier
            )
            
            # Save to database
            await self._save_profile(profile)
            
            return profile
            
        except Exception as e:
            self.logger.error(
                "api_trader_profiling_failed",
                address=wallet_address[:10],
                error=str(e)
            )
            return None
    
    async def batch_profile_from_api(
        self,
        wallet_addresses: List[str],
        max_concurrent: int = 5
    ) -> Dict[str, Optional[TraderProfile]]:
        """
        Profile multiple traders from API in batch.
        
        Args:
            wallet_addresses: List of wallet addresses to profile
            max_concurrent: Maximum concurrent API calls (rate limiting)
            
        Returns:
            Dictionary mapping addresses to profiles
        """
        import asyncio
        
        profiles = {}
        
        # Process in batches to avoid rate limiting
        for i in range(0, len(wallet_addresses), max_concurrent):
            batch = wallet_addresses[i:i + max_concurrent]
            
            # Profile batch concurrently
            tasks = [self.profile_trader_from_api(addr) for addr in batch]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Store results
            for addr, result in zip(batch, results):
                if isinstance(result, Exception):
                    self.logger.error(
                        "batch_profile_error",
                        address=addr[:10],
                        error=str(result)
                    )
                    profiles[addr] = None
                else:
                    profiles[addr] = result
            
            # Rate limiting delay between batches
            if i + max_concurrent < len(wallet_addresses):
                await asyncio.sleep(1)  # 1 second delay between batches
        
        self.logger.info(
            "batch_profiling_complete",
            total=len(wallet_addresses),
            successful=len([p for p in profiles.values() if p is not None])
        )
        
        return profiles
