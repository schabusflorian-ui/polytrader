"""
Whale Discovery Service.

Uses Polymarket API to discover and track whale traders by monitoring:
1. Large orders in our orderbook snapshots
2. Known whale addresses (curated list)
3. API position data for comprehensive profiling

This solves the "API limitation" - we CAN get user data, we just need to
discover the addresses first!
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Set

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.data.polymarket.data_client import DataClient
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, add_discovered_whale, persist_discovered_whale

logger = get_logger(__name__)


@dataclass
class WhaleAddress:
    """Discovered whale wallet address."""
    
    address: str
    discovery_method: str  # 'orderbook', 'curated', 'onchain', 'api'
    first_seen: datetime
    estimated_size: Decimal
    confidence: float  # 0-1


class WhaleDiscovery:
    """
    Service for discovering whale wallet addresses.
    
    Once we have addresses, we can use Polymarket's GET /positions API
    to track their complete trading history and performance.
    """
    
    def __init__(
        self,
        session: AsyncSession,
        gamma_client: Optional[GammaClient] = None,
        data_client: Optional[DataClient] = None
    ):
        """
        Initialize whale discovery service.
        
        Args:
            session: Database session
            gamma_client: Polymarket Gamma API client (market data)
            data_client: Polymarket Data API client (user positions)
        """
        self.session = session
        self.gamma_client = gamma_client or GammaClient()
        self.data_client = data_client or DataClient()
        self.logger = logger
        
        # Load curated whale addresses
        self.known_whales: Set[str] = set(get_all_whale_addresses())
    
    async def discover_whales_from_orderbook(
        self,
        size_threshold: Decimal = Decimal("5000"),  # Lowered from $10K to $5K
        lookback_hours: int = 24
    ) -> List[WhaleAddress]:
        """
        Discover whale addresses from large orders in orderbook.

        This is our PRIMARY discovery method since we collect orderbook data.

        Args:
            size_threshold: Minimum order size to qualify as whale (default: $5k, lowered from $10k)
            lookback_hours: Hours of history to analyze
            
        Returns:
            List of discovered whale addresses
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        
        # Find large orders from our orderbook snapshots
        # Note: This assumes orderbook data includes maker addresses
        # If not available, we'll need to adapt
        query = text("""
            SELECT DISTINCT
                maker_address,
                MAX(bid_size + ask_size) as max_order_size,
                COUNT(*) as order_count,
                MIN(timestamp) as first_seen
            FROM orderbook_snapshots
            WHERE timestamp >= :cutoff_time
              AND maker_address IS NOT NULL
              AND (bid_size + ask_size) >= :threshold
            GROUP BY maker_address
            ORDER BY max_order_size DESC
        """)
        
        try:
            result = await self.session.execute(query, {
                "cutoff_time": cutoff_time,
                "threshold": float(size_threshold)
            })
            
            whales = []
            for row in result.fetchall():
                whales.append(WhaleAddress(
                    address=row.maker_address,
                    discovery_method='orderbook',
                    first_seen=row.first_seen,
                    estimated_size=Decimal(str(row.max_order_size)),
                    confidence=0.8  # High confidence from our own data
                ))
            
            self.logger.info(
                "whales_discovered_from_orderbook",
                count=len(whales),
                threshold=float(size_threshold)
            )
            
            return whales
            
        except Exception as e:
            self.logger.error("orderbook_whale_discovery_failed", error=str(e))
            return []
    
    async def profile_whale_via_api(self, wallet_address: str) -> Optional[dict]:
        """
        Get comprehensive whale profile using Polymarket API.
        
        Uses GET /positions endpoint to get:
        - All current positions
        - Cash P&L (realized + unrealized)
        - Win rate
        - Average entry prices
        - Trade history
        
        Args:
            wallet_address: Ethereum address (0x-prefixed)
            
        Returns:
            Dict with whale profile data
        """
        try:
            # Call Polymarket Data API: GET /positions
            # Note: Need to implement this in GammaClient
            positions = await self._fetch_positions_from_api(wallet_address)
            
            if not positions:
                return None
            
            # Calculate aggregate metrics
            total_current_value = sum(p.get('currentValue', 0) for p in positions)
            total_cash_pnl = sum(p.get('cashPnl', 0) for p in positions)
            total_realized_pnl = sum(p.get('realizedPnl', 0) for p in positions)
            total_percent_pnl = sum(p.get('percentPnl', 0) for p in positions) / len(positions)
            
            # Calculate win rate
            profitable_positions = len([p for p in positions if p.get('cashPnl', 0) > 0])
            win_rate = profitable_positions / len(positions) if len(positions) > 0 else 0
            
            # Get market distribution
            markets = list(set(p.get('slug', '') for p in positions))
            
            profile = {
                'address': wallet_address,
                'total_positions': len(positions),
                'total_current_value': total_current_value,
                'total_cash_pnl': total_cash_pnl,
                'total_realized_pnl': total_realized_pnl,
                'avg_percent_pnl': total_percent_pnl,
                'win_rate': win_rate,
                'markets_traded': markets,
                'position_count_by_market': len(markets),
                'timestamp': datetime.now(timezone.utc)
            }
            
            self.logger.info(
                "whale_profiled_via_api",
                address=wallet_address[:10],  # Truncate for privacy
                pnl=total_cash_pnl,
                win_rate=win_rate
            )
            
            return profile
            
        except Exception as e:
            self.logger.error(
                "api_whale_profiling_failed",
                address=wallet_address[:10],
                error=str(e)
            )
            return None
    
    async def _fetch_positions_from_api(self, wallet_address: str) -> List[dict]:
        """
        Fetch positions from Polymarket Data API.
        
        Endpoint: GET /positions?user={wallet_address}
        
        Args:
            wallet_address: User address (0x-prefixed, 40 hex chars)
            
        Returns:
            List of position dicts from API
        """
        try:
            # Use the new get_user_positions() method from DataClient
            positions = self.data_client.get_user_positions(
                user=wallet_address,
                limit=500,  # Get up to 500 positions
                sort_by="CASHPNL",  # Sort by P&L
                sort_direction="DESC"
            )
            
            return positions
            
        except Exception as e:
            self.logger.error(
                "api_fetch_positions_failed",
                address=wallet_address[:10],
                error=str(e)
            )
            return []
    
    async def update_whale_profiles(self, whale_addresses: List[str]) -> int:
        """
        Update profiles for all known whales using API data.
        
        This should be run periodically (e.g., hourly) to keep
        whale profiles up to date.
        
        Args:
            whale_addresses: List of wallet addresses to update
            
        Returns:
            Number of profiles successfully updated
        """
        updated_count = 0
        
        for address in whale_addresses:
            try:
                profile = await self.profile_whale_via_api(address)
                
                if profile:
                    # Store in trader_profiles table
                    await self._save_whale_profile(address, profile)
                    updated_count += 1
                    
            except Exception as e:
                self.logger.error(
                    "whale_profile_update_failed",
                    address=address[:10],
                    error=str(e)
                )
        
        self.logger.info(
            "whale_profiles_updated",
            updated=updated_count,
            total=len(whale_addresses)
        )
        
        return updated_count
    
    async def _save_whale_profile(self, address: str, profile: dict) -> None:
        """Save whale profile to database.
        
        Args:
            address: Wallet address
            profile: Profile data from API
        """
        try:
            # Upsert into trader_profiles table
            query = text("""
                INSERT INTO trader_profiles (
                    trader_id,
                    total_trades,
                    total_volume_traded,
                    total_pnl,
                    realized_pnl,
                    win_rate,
                    avg_position_size,
                    trader_tier,
                    api_last_updated,
                    updated_at
                ) VALUES (
                    :trader_id,
                    :total_trades,
                    :total_volume,
                    :total_pnl,
                    :realized_pnl,
                    :win_rate,
                    :avg_position_size,
                    :trader_tier,
                    NOW(),
                    NOW()
                )
                ON CONFLICT (trader_id) DO UPDATE SET
                    total_trades = EXCLUDED.total_trades,
                    total_volume_traded = EXCLUDED.total_volume_traded,
                    total_pnl = EXCLUDED.total_pnl,
                    realized_pnl = EXCLUDED.realized_pnl,
                    win_rate = EXCLUDED.win_rate,
                    avg_position_size = EXCLUDED.avg_position_size,
                    trader_tier = EXCLUDED.trader_tier,
                    api_last_updated = NOW(),
                    updated_at = NOW()
            """)
            
            # Determine trader tier based on volume and performance
            total_volume = profile.get('total_current_value', 0)
            win_rate = profile.get('win_rate', 0)
            total_pnl = profile.get('total_cash_pnl', 0)
            
            if total_volume > 100000:
                tier = "whale"
            elif win_rate > 0.55 and total_pnl > 0:
                tier = "profitable"
            elif win_rate > 0.50:
                tier = "active"
            else:
                tier = "casual"
            
            await self.session.execute(query, {
                "trader_id": address,
                "total_trades": profile.get('total_positions', 0),
                "total_volume": total_volume,
                "total_pnl": total_pnl,
                "realized_pnl": profile.get('total_realized_pnl', 0),
                "win_rate": win_rate,
                "avg_position_size": total_volume / max(profile.get('total_positions', 1), 1),
                "trader_tier": tier
            })
            
            await self.session.commit()
            
            self.logger.info(
                "whale_profile_saved",
                address=address[:10],
                tier=tier,
                win_rate=win_rate
            )
            
        except Exception as e:
            self.logger.error(
                "save_whale_profile_failed",
                address=address[:10],
                error=str(e)
            )
            await self.session.rollback()
    
    def add_curated_whale(self, address: str) -> None:
        """
        Add a manually curated whale address.
        
        Use this for known whales from:
        - Polymarket leaderboards
        - Social media (Twitter, Discord)
        - Community intel
        - News articles about big bets
        
        Args:
            address: Ethereum address (0x-prefixed)
        """
        if self._is_valid_address(address):
            self.known_whales.add(address.lower())
            self.logger.info("curated_whale_added", address=address[:10])
        else:
            self.logger.warning("invalid_whale_address", address=address)
    
    def _is_valid_address(self, address: str) -> bool:
        """Validate Ethereum address format."""
        return (
            isinstance(address, str) and
            address.startswith('0x') and
            len(address) == 42 and
            all(c in '0123456789abcdefABCDEF' for c in address[2:])
        )


    async def discover_high_performers(
        self,
        min_positions: int = 20,
        min_win_rate: float = 0.60,
        min_pnl: float = 1000
    ) -> List[WhaleAddress]:
        """
        Discover high-performing traders from existing trader_profiles.
        
        This identifies traders who have been profiled and show exceptional performance.
        
        Args:
            min_positions: Minimum number of positions for statistical significance
            min_win_rate: Minimum win rate (0-1)
            min_pnl: Minimum total P&L
            
        Returns:
            List of high-performer addresses
        """
        query = text("""
            SELECT 
                trader_id,
                total_trades,
                win_rate,
                total_pnl,
                total_volume_traded,
                api_last_updated
            FROM trader_profiles
            WHERE total_trades >= :min_positions
              AND win_rate >= :min_win_rate
              AND total_pnl >= :min_pnl
              AND api_last_updated > NOW() - INTERVAL '7 days'
            ORDER BY total_pnl DESC
            LIMIT 100
        """)
        
        try:
            result = await self.session.execute(query, {
                "min_positions": min_positions,
                "min_win_rate": min_win_rate,
                "min_pnl": min_pnl
            })
            
            performers = []
            for row in result.fetchall():
                performers.append(WhaleAddress(
                    address=row.trader_id,
                    discovery_method='api_performance',
                    first_seen=row.api_last_updated,
                    estimated_size=Decimal(str(row.total_volume_traded)),
                    confidence=0.9  # High confidence from API data
                ))
                
                # Add to curated list (memory + DB)
                _hp_name = f"High Performer ({row.win_rate:.1%} WR)"
                add_discovered_whale(
                    address=row.trader_id,
                    name=_hp_name,
                    source="api_discovery",
                    notable_bets=[f"${row.total_pnl:.2f} P&L"],
                    estimated_volume=float(row.total_volume_traded)
                )
                await persist_discovered_whale(
                    session=self.session,
                    address=row.trader_id,
                    name=_hp_name,
                    source="api_discovery",
                    estimated_volume=float(row.total_volume_traded),
                    metadata={"pnl": float(row.total_pnl), "win_rate": float(row.win_rate)},
                )
            
            self.logger.info(
                "high_performers_discovered",
                count=len(performers),
                min_win_rate=min_win_rate
            )
            
            return performers
            
        except Exception as e:
            self.logger.error("high_performer_discovery_failed", error=str(e))
            return []
    
    async def get_all_known_whales(self) -> List[str]:
        """Get all known whale addresses from all sources.

        Returns:
            List of wallet addresses.
        """
        # Combine curated whales with discovered whales from database
        all_whales = set(self.known_whales)

        try:
            # Get whales from database
            query = text("""
                SELECT DISTINCT trader_id
                FROM trader_profiles
                WHERE trader_tier IN ('whale', 'profitable')
                  AND api_last_updated > NOW() - INTERVAL '30 days'
            """)

            result = await self.session.execute(query)
            for row in result.fetchall():
                all_whales.add(row.trader_id)

        except Exception as e:
            self.logger.error("get_known_whales_failed", error=str(e))

        return list(all_whales)

    async def discover_from_leaderboard(
        self,
        period: str = "30d",
        min_profit: float = 50000,  # Lowered from $100K to $50K
        min_roi: float = 0.05,  # Lowered from 10% to 5%
        top_n: int = 50,
        auto_add: bool = True,
    ) -> List[WhaleAddress]:
        """
        Proactively discover new whales from Polymarket leaderboard.

        This is the CORE proactive discovery feature. It periodically fetches
        the leaderboard and auto-adds top performers that meet our criteria.

        Selection Criteria (Polywhaler-informed):
        - Minimum profit threshold (default: $50K, lowered from $100K)
        - Minimum ROI threshold (default: 5%, lowered from 10%)
        - Must not already be in our curated list

        Args:
            period: Leaderboard period - "7d", "30d", "all" (default: "30d")
            min_profit: Minimum profit in USD to qualify (default: $50K)
            min_roi: Minimum ROI to qualify (default: 5%)
            top_n: Maximum number of new whales to add per run (default: 50)
            auto_add: Whether to auto-add to curated_whales (default: True)

        Returns:
            List of newly discovered whale addresses
        """
        discovered = []

        try:
            # Fetch leaderboard data
            leaderboard = self.data_client.get_leaderboard(
                period=period,
                sort_by="profit",
                limit=100,
            )

            if not leaderboard:
                self.logger.warning(
                    "leaderboard_fetch_empty",
                    period=period,
                    message="Leaderboard returned empty - API may not be available"
                )
                return []

            # Track existing whales to avoid duplicates
            existing = set(get_all_whale_addresses())

            # Process leaderboard entries
            new_whales_added = 0
            for entry in leaderboard:
                address = entry.get("address")
                if not address or not self._is_valid_address(address):
                    continue

                # Skip if already tracked
                address_lower = address.lower()
                if address_lower in existing:
                    continue

                profit = entry.get("profit", 0)
                volume = entry.get("volume", 0)
                roi = entry.get("roi", 0)
                username = entry.get("username", "Unknown")
                rank = entry.get("rank", 0)

                # Check qualification criteria
                if profit < min_profit:
                    continue

                if roi < min_roi and profit < min_profit * 2:
                    # Allow lower ROI only if profit is very high
                    continue

                # This trader qualifies!
                whale = WhaleAddress(
                    address=address,
                    discovery_method="leaderboard",
                    first_seen=datetime.now(timezone.utc),
                    estimated_size=Decimal(str(volume)),
                    confidence=0.95,  # High confidence from official leaderboard
                )
                discovered.append(whale)

                # Auto-add to curated whales if enabled
                if auto_add and new_whales_added < top_n:
                    # Determine smart money flag
                    is_smart_money = roi >= 0.25 or (profit > 500000 and roi >= 0.15)
                    smart_money_suffix = " ⚠️ SMART MONEY" if is_smart_money else ""

                    _whale_name = f"{username} ({period} #{rank}){smart_money_suffix}"
                    add_discovered_whale(
                        address=address,
                        name=_whale_name,
                        source="leaderboard_discovery",
                        notable_bets=[
                            f"Profit: ${profit:,.0f}",
                            f"Volume: ${volume:,.0f}",
                            f"ROI: {roi:.1%}",
                        ],
                        estimated_volume=float(volume),
                    )
                    await persist_discovered_whale(
                        session=self.session,
                        address=address,
                        name=_whale_name,
                        source="leaderboard_discovery",
                        estimated_volume=float(volume),
                        metadata={"profit": profit, "roi": roi, "rank": rank, "period": period},
                    )

                    self.logger.info(
                        "whale_auto_added_from_leaderboard",
                        address=address[:10] + "...",
                        username=username,
                        rank=rank,
                        profit=profit,
                        roi=roi,
                        is_smart_money=is_smart_money,
                    )

                    new_whales_added += 1
                    existing.add(address_lower)  # Prevent re-adding

            self.logger.info(
                "leaderboard_discovery_complete",
                period=period,
                checked=len(leaderboard),
                qualified=len(discovered),
                auto_added=new_whales_added,
            )

            return discovered

        except Exception as e:
            self.logger.error(
                "leaderboard_discovery_failed",
                period=period,
                error=str(e),
            )
            return []

    async def run_scheduled_discovery(self) -> dict:
        """
        Run a full scheduled whale discovery cycle.

        This is the entry point for scheduled tasks. It:
        1. Fetches 7d, 30d, and all-time leaderboards
        2. Discovers new whales from each
        3. Profiles newly discovered whales via API
        4. Returns summary of discovery

        Returns:
            Dict with discovery statistics
        """
        stats = {
            "run_at": datetime.now(timezone.utc).isoformat(),
            "7d_discovered": 0,
            "30d_discovered": 0,
            "all_time_discovered": 0,
            "profiles_updated": 0,
            "errors": [],
        }

        try:
            # Discover from each period (thresholds lowered for better coverage)
            for period, key in [("7d", "7d_discovered"), ("30d", "30d_discovered"), ("all", "all_time_discovered")]:
                try:
                    discovered = await self.discover_from_leaderboard(
                        period=period,
                        min_profit=25000 if period == "7d" else 50000,  # Lowered: 7d=$25K, 30d/all=$50K
                        min_roi=0.04 if period == "7d" else 0.05,  # Lowered: 7d=4%, 30d/all=5%
                        top_n=20,
                    )
                    stats[key] = len(discovered)
                except Exception as e:
                    stats["errors"].append(f"{period}: {str(e)}")
                    self.logger.error(
                        "scheduled_discovery_period_failed",
                        period=period,
                        error=str(e),
                    )

            # Update profiles for all known whales
            try:
                all_whales = await self.get_all_known_whales()
                stats["profiles_updated"] = await self.update_whale_profiles(all_whales)
            except Exception as e:
                stats["errors"].append(f"profile_update: {str(e)}")

            self.logger.info(
                "scheduled_discovery_complete",
                **stats,
            )

        except Exception as e:
            stats["errors"].append(f"fatal: {str(e)}")
            self.logger.error(
                "scheduled_discovery_fatal_error",
                error=str(e),
            )

        return stats
