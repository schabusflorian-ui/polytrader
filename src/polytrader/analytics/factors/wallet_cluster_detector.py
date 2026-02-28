"""
Wallet Cluster Detector.

Detects coordinated trading patterns from multiple wallets that may be
controlled by the same entity. This is a key indicator of organized
insider trading or market manipulation.

Detection Signals:
1. Funding from same source address (USDC deposits)
2. Synchronized trading (trades within minutes on same market)
3. Similar position sizes (within 10% of each other)
4. Sequential wallet creation dates
5. Shared behavioral fingerprints (same markets, timing patterns)

The French Whale used 4 wallets to disguise $85M in positions.
Cluster analysis revealed they were the same entity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set, Tuple
from enum import Enum
from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ClusterType(str, Enum):
    """Types of wallet clusters."""
    FUNDING_LINKED = "funding_linked"
    TIMING_SYNCHRONIZED = "timing_synchronized"
    BEHAVIOR_SIMILAR = "behavior_similar"
    MIXED = "mixed"


@dataclass
class WalletCluster:
    """A detected cluster of coordinated wallets."""
    
    cluster_id: str
    member_addresses: List[str]
    member_count: int
    primary_address: Optional[str]  # Suspected main wallet
    
    # Cluster characteristics
    cluster_type: ClusterType
    confidence: Decimal
    
    # Detection signals
    shared_funding_source: bool = False
    funding_source_address: Optional[str] = None
    synchronized_trades_count: int = 0
    similar_position_sizes: bool = False
    similar_market_selection: bool = False
    
    # Aggregate metrics
    total_volume_usd: Decimal = Decimal("0")
    total_pnl_usd: Decimal = Decimal("0")
    combined_win_rate: Decimal = Decimal("0")
    avg_member_age_hours: Decimal = Decimal("0")
    
    # Flags
    flagged_for_review: bool = False
    is_insider_cluster: bool = False
    insider_score: Decimal = Decimal("0")
    
    # Timestamps
    first_detected: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity: Optional[datetime] = None


@dataclass
class ClusterMember:
    """A member of a wallet cluster."""
    
    address: str
    cluster_id: str
    membership_confidence: Decimal
    is_primary_member: bool = False
    role: str = "unknown"  # leader, follower, funder, unknown
    
    # Activity stats
    trades_within_cluster: int = 0
    volume_within_cluster: Decimal = Decimal("0")


class WalletClusterDetector:
    """
    Detector for coordinated trading patterns across multiple wallets.
    
    Uses multiple signals to identify wallet groups controlled by the
    same entity, which often indicates organized insider trading.
    """
    
    # Detection thresholds
    SYNC_WINDOW_MINUTES = 5  # Trades within 5 mins = synchronized
    SIZE_SIMILARITY_THRESHOLD = Decimal("0.10")  # Within 10% = similar size
    MIN_SYNC_TRADES_FOR_CLUSTER = 3  # Minimum synchronized trades
    MIN_CLUSTER_SIZE = 2  # Minimum wallets for a cluster
    MARKET_OVERLAP_THRESHOLD = Decimal("0.50")  # 50% same markets = similar behavior
    
    # Scoring weights
    WEIGHTS = {
        "funding_linked": 0.35,
        "timing_synchronized": 0.30,
        "size_similarity": 0.15,
        "market_overlap": 0.15,
        "creation_timing": 0.05,
    }
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the wallet cluster detector.
        
        Args:
            session: Database session
        """
        self.session = session
        self.logger = logger
    
    async def detect_clusters(
        self,
        lookback_days: int = 30
    ) -> List[WalletCluster]:
        """
        Detect wallet clusters from recent trading activity.
        
        Args:
            lookback_days: Days of history to analyze
            
        Returns:
            List of detected clusters
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        try:
            # Step 1: Find synchronized trading pairs
            sync_pairs = await self._find_synchronized_trading_pairs(cutoff_time)
            
            # Step 2: Find funding-linked wallets
            funding_links = await self._find_funding_linked_wallets()
            
            # Step 3: Find behaviorally similar wallets
            behavior_pairs = await self._find_behavior_similar_wallets(cutoff_time)
            
            # Step 4: Merge all signals into clusters
            clusters = self._merge_into_clusters(
                sync_pairs, funding_links, behavior_pairs
            )
            
            # Step 5: Calculate cluster metrics and scores
            enriched_clusters = []
            for cluster in clusters:
                enriched = await self._enrich_cluster(cluster)
                if enriched.confidence >= Decimal("0.5"):
                    await self._save_cluster(enriched)
                    enriched_clusters.append(enriched)
            
            self.logger.info(
                "cluster_detection_complete",
                lookback_days=lookback_days,
                clusters_detected=len(enriched_clusters)
            )
            
            return enriched_clusters
            
        except Exception as e:
            self.logger.error("cluster_detection_failed", error=str(e))
            return []
    
    async def check_wallet_for_clusters(
        self,
        wallet_address: str
    ) -> List[WalletCluster]:
        """
        Check if a specific wallet belongs to any clusters.
        
        Args:
            wallet_address: Wallet to check
            
        Returns:
            List of clusters the wallet belongs to
        """
        query = text("""
            SELECT 
                wc.*
            FROM wallet_clusters wc
            JOIN cluster_memberships cm ON wc.cluster_id = cm.cluster_id
            WHERE cm.trader_address = :address
            ORDER BY wc.confidence DESC
        """)
        
        try:
            result = await self.session.execute(query, {"address": wallet_address})
            
            clusters = []
            for row in result.fetchall():
                clusters.append(WalletCluster(
                    cluster_id=row.cluster_id,
                    member_addresses=row.member_addresses,
                    member_count=row.member_count,
                    primary_address=row.primary_address,
                    cluster_type=ClusterType(row.cluster_type),
                    confidence=Decimal(str(row.confidence)),
                    shared_funding_source=row.shared_funding_source,
                    funding_source_address=row.funding_source_address,
                    synchronized_trades_count=row.synchronized_trades_count,
                    total_volume_usd=Decimal(str(row.total_volume_usd or 0)),
                    total_pnl_usd=Decimal(str(row.total_pnl_usd or 0)),
                    combined_win_rate=Decimal(str(row.combined_win_rate or 0)),
                    is_insider_cluster=row.is_insider_cluster,
                    insider_score=Decimal(str(row.insider_score or 0))
                ))
            
            return clusters
            
        except Exception as e:
            self.logger.error(
                "check_wallet_clusters_failed",
                address=wallet_address[:10],
                error=str(e)
            )
            return []
    
    async def _find_synchronized_trading_pairs(
        self,
        cutoff_time: datetime
    ) -> List[Tuple[str, str, int, Decimal]]:
        """
        Find pairs of wallets trading in sync.
        
        Args:
            cutoff_time: Start of analysis window
            
        Returns:
            List of (wallet1, wallet2, sync_count, avg_time_diff) tuples
        """
        # Find trades within SYNC_WINDOW_MINUTES of each other on same market/outcome
        query = text("""
            WITH trade_pairs AS (
                SELECT 
                    t1.trader_address as wallet1,
                    t2.trader_address as wallet2,
                    t1.market_id,
                    t1.outcome_id,
                    t1.side,
                    ABS(EXTRACT(EPOCH FROM (t1.timestamp - t2.timestamp))) / 60 as time_diff_minutes
                FROM wallet_trades t1
                JOIN wallet_trades t2 ON 
                    t1.market_id = t2.market_id
                    AND t1.outcome_id = t2.outcome_id
                    AND t1.side = t2.side
                    AND t1.trader_address < t2.trader_address  -- Avoid duplicates
                    AND ABS(EXTRACT(EPOCH FROM (t1.timestamp - t2.timestamp))) / 60 <= :sync_window
                WHERE t1.timestamp >= :cutoff_time
                  AND t2.timestamp >= :cutoff_time
            )
            SELECT 
                wallet1,
                wallet2,
                COUNT(*) as sync_count,
                AVG(time_diff_minutes) as avg_time_diff
            FROM trade_pairs
            GROUP BY wallet1, wallet2
            HAVING COUNT(*) >= :min_syncs
            ORDER BY sync_count DESC
            LIMIT 100
        """)
        
        pairs = []
        
        try:
            result = await self.session.execute(query, {
                "cutoff_time": cutoff_time,
                "sync_window": self.SYNC_WINDOW_MINUTES,
                "min_syncs": self.MIN_SYNC_TRADES_FOR_CLUSTER
            })
            
            for row in result.fetchall():
                pairs.append((
                    row.wallet1,
                    row.wallet2,
                    row.sync_count,
                    Decimal(str(row.avg_time_diff))
                ))
            
            self.logger.info(
                "synchronized_pairs_found",
                count=len(pairs)
            )
            
        except Exception as e:
            self.logger.error("find_synchronized_pairs_failed", error=str(e))
        
        return pairs
    
    async def _find_funding_linked_wallets(self) -> List[Tuple[str, str, str]]:
        """
        Find wallets funded from the same source.
        
        Returns:
            List of (wallet1, wallet2, funding_source) tuples
        """
        # Query wallets with same funding source
        query = text("""
            SELECT 
                t1.trader_id as wallet1,
                t2.trader_id as wallet2,
                t1.funding_source_address as funding_source
            FROM trader_profiles t1
            JOIN trader_profiles t2 ON 
                t1.funding_source_address = t2.funding_source_address
                AND t1.trader_id < t2.trader_id  -- Avoid duplicates
            WHERE t1.funding_source_address IS NOT NULL
              AND t1.funding_source_address != ''
            ORDER BY t1.funding_source_address
            LIMIT 100
        """)
        
        pairs = []
        
        try:
            result = await self.session.execute(query)
            
            for row in result.fetchall():
                pairs.append((
                    row.wallet1,
                    row.wallet2,
                    row.funding_source
                ))
            
            self.logger.info(
                "funding_linked_pairs_found",
                count=len(pairs)
            )
            
        except Exception as e:
            self.logger.error("find_funding_linked_failed", error=str(e))
        
        return pairs
    
    async def _find_behavior_similar_wallets(
        self,
        cutoff_time: datetime
    ) -> List[Tuple[str, str, Decimal]]:
        """
        Find wallets with similar trading behavior.
        
        Similar behavior indicators:
        - Trade same markets
        - Similar position sizes
        - Similar timing patterns
        
        Args:
            cutoff_time: Start of analysis window
            
        Returns:
            List of (wallet1, wallet2, similarity_score) tuples
        """
        # Find wallets trading same markets with similar sizes
        query = text("""
            WITH wallet_markets AS (
                SELECT 
                    trader_address,
                    market_id,
                    COUNT(*) as trade_count,
                    AVG(size_usd) as avg_size
                FROM wallet_trades
                WHERE timestamp >= :cutoff_time
                GROUP BY trader_address, market_id
            ),
            wallet_pairs AS (
                SELECT 
                    w1.trader_address as wallet1,
                    w2.trader_address as wallet2,
                    COUNT(*) as shared_markets,
                    AVG(ABS(w1.avg_size - w2.avg_size) / GREATEST(w1.avg_size, w2.avg_size)) as size_diff_pct
                FROM wallet_markets w1
                JOIN wallet_markets w2 ON 
                    w1.market_id = w2.market_id
                    AND w1.trader_address < w2.trader_address
                GROUP BY w1.trader_address, w2.trader_address
                HAVING COUNT(*) >= 3  -- At least 3 shared markets
            )
            SELECT 
                wallet1,
                wallet2,
                shared_markets,
                size_diff_pct,
                1.0 - COALESCE(size_diff_pct, 0.5) as similarity_score
            FROM wallet_pairs
            WHERE size_diff_pct <= :size_threshold
            ORDER BY shared_markets DESC, size_diff_pct ASC
            LIMIT 100
        """)
        
        pairs = []
        
        try:
            result = await self.session.execute(query, {
                "cutoff_time": cutoff_time,
                "size_threshold": float(self.SIZE_SIMILARITY_THRESHOLD * 2)
            })
            
            for row in result.fetchall():
                pairs.append((
                    row.wallet1,
                    row.wallet2,
                    Decimal(str(row.similarity_score))
                ))
            
            self.logger.info(
                "behavior_similar_pairs_found",
                count=len(pairs)
            )
            
        except Exception as e:
            self.logger.error("find_behavior_similar_failed", error=str(e))
        
        return pairs
    
    def _merge_into_clusters(
        self,
        sync_pairs: List[Tuple],
        funding_links: List[Tuple],
        behavior_pairs: List[Tuple]
    ) -> List[WalletCluster]:
        """
        Merge all detected pairs into clusters using Union-Find.
        
        Args:
            sync_pairs: Synchronized trading pairs
            funding_links: Funding-linked pairs
            behavior_pairs: Behaviorally similar pairs
            
        Returns:
            List of WalletCluster objects
        """
        # Union-Find data structure
        parent: Dict[str, str] = {}
        rank: Dict[str, int] = {}
        
        def find(x: str) -> str:
            if x not in parent:
                parent[x] = x
                rank[x] = 0
            if parent[x] != x:
                parent[x] = find(parent[x])  # Path compression
            return parent[x]
        
        def union(x: str, y: str) -> None:
            px, py = find(x), find(y)
            if px == py:
                return
            if rank[px] < rank[py]:
                px, py = py, px
            parent[py] = px
            if rank[px] == rank[py]:
                rank[px] += 1
        
        # Track signals for each pair
        pair_signals: Dict[Tuple[str, str], Dict] = defaultdict(lambda: {
            "sync_count": 0,
            "sync_time_diff": Decimal("0"),
            "funding_linked": False,
            "funding_source": None,
            "behavior_similarity": Decimal("0")
        })
        
        # Process synchronized pairs
        for wallet1, wallet2, sync_count, avg_time_diff in sync_pairs:
            union(wallet1, wallet2)
            key = (min(wallet1, wallet2), max(wallet1, wallet2))
            pair_signals[key]["sync_count"] = sync_count
            pair_signals[key]["sync_time_diff"] = avg_time_diff
        
        # Process funding links
        for wallet1, wallet2, funding_source in funding_links:
            union(wallet1, wallet2)
            key = (min(wallet1, wallet2), max(wallet1, wallet2))
            pair_signals[key]["funding_linked"] = True
            pair_signals[key]["funding_source"] = funding_source
        
        # Process behavior pairs
        for wallet1, wallet2, similarity in behavior_pairs:
            union(wallet1, wallet2)
            key = (min(wallet1, wallet2), max(wallet1, wallet2))
            pair_signals[key]["behavior_similarity"] = similarity
        
        # Group by root to form clusters
        clusters_dict: Dict[str, Set[str]] = defaultdict(set)
        for wallet in parent.keys():
            root = find(wallet)
            clusters_dict[root].add(wallet)
        
        # Create cluster objects
        clusters = []
        for i, (root, members) in enumerate(clusters_dict.items()):
            if len(members) < self.MIN_CLUSTER_SIZE:
                continue
            
            member_list = list(members)
            
            # Aggregate signals
            has_funding_link = False
            funding_source = None
            total_syncs = 0
            max_similarity = Decimal("0")
            
            for j, w1 in enumerate(member_list):
                for w2 in member_list[j+1:]:
                    key = (min(w1, w2), max(w1, w2))
                    if key in pair_signals:
                        signals = pair_signals[key]
                        if signals["funding_linked"]:
                            has_funding_link = True
                            funding_source = signals["funding_source"]
                        total_syncs += signals["sync_count"]
                        if signals["behavior_similarity"] > max_similarity:
                            max_similarity = signals["behavior_similarity"]
            
            # Determine cluster type
            if has_funding_link and total_syncs > 0:
                cluster_type = ClusterType.MIXED
            elif has_funding_link:
                cluster_type = ClusterType.FUNDING_LINKED
            elif total_syncs > 0:
                cluster_type = ClusterType.TIMING_SYNCHRONIZED
            else:
                cluster_type = ClusterType.BEHAVIOR_SIMILAR
            
            # Calculate initial confidence
            confidence = Decimal("0")
            if has_funding_link:
                confidence += Decimal(str(self.WEIGHTS["funding_linked"]))
            if total_syncs >= self.MIN_SYNC_TRADES_FOR_CLUSTER:
                confidence += Decimal(str(self.WEIGHTS["timing_synchronized"]))
            if max_similarity > Decimal("0.5"):
                confidence += Decimal(str(self.WEIGHTS["market_overlap"]))
            
            cluster_id = f"cluster_{i+1}_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
            
            clusters.append(WalletCluster(
                cluster_id=cluster_id,
                member_addresses=member_list,
                member_count=len(member_list),
                primary_address=root,
                cluster_type=cluster_type,
                confidence=confidence,
                shared_funding_source=has_funding_link,
                funding_source_address=funding_source,
                synchronized_trades_count=total_syncs
            ))
        
        return clusters
    
    async def _enrich_cluster(self, cluster: WalletCluster) -> WalletCluster:
        """
        Enrich cluster with additional metrics.
        
        Args:
            cluster: Cluster to enrich
            
        Returns:
            Enriched WalletCluster
        """
        # Get aggregate metrics for all members (parameterized to prevent SQL injection)
        member_params = {f"addr_{i}": addr for i, addr in enumerate(cluster.member_addresses)}
        placeholders = ", ".join(f":addr_{i}" for i in range(len(cluster.member_addresses)))

        query = text(f"""
            SELECT
                SUM(total_volume_traded) as total_volume,
                SUM(total_pnl) as total_pnl,
                AVG(win_rate) as avg_win_rate,
                AVG(wallet_age_hours) as avg_age,
                COUNT(CASE WHEN is_fresh_wallet THEN 1 END) as fresh_count
            FROM trader_profiles
            WHERE trader_id IN ({placeholders})
        """)
        
        try:
            result = await self.session.execute(query, member_params)
            row = result.fetchone()

            if row:
                cluster.total_volume_usd = Decimal(str(row.total_volume or 0))
                cluster.total_pnl_usd = Decimal(str(row.total_pnl or 0))
                cluster.combined_win_rate = Decimal(str(row.avg_win_rate or 0))
                cluster.avg_member_age_hours = Decimal(str(row.avg_age or 0))

                # Boost confidence if cluster has fresh wallets
                fresh_ratio = (row.fresh_count or 0) / cluster.member_count
                if fresh_ratio > 0.5:
                    cluster.confidence += Decimal("0.1")

                # Check if this looks like an insider cluster
                if (cluster.combined_win_rate > Decimal("0.70") and
                    cluster.total_pnl_usd > Decimal("10000")):
                    cluster.is_insider_cluster = True
                    cluster.insider_score = min(
                        Decimal("1.0"),
                        cluster.confidence + (cluster.combined_win_rate - Decimal("0.50"))
                    )
                    cluster.flagged_for_review = True

            # Get last activity (reuse parameterized placeholders)
            activity_query = text(f"""
                SELECT MAX(timestamp) as last_trade
                FROM wallet_trades
                WHERE trader_address IN ({placeholders})
            """)

            activity_result = await self.session.execute(activity_query, member_params)
            activity_row = activity_result.fetchone()
            if activity_row and activity_row.last_trade:
                cluster.last_activity = activity_row.last_trade
            
        except Exception as e:
            self.logger.error(
                "enrich_cluster_failed",
                cluster_id=cluster.cluster_id,
                error=str(e)
            )
        
        return cluster
    
    async def _save_cluster(self, cluster: WalletCluster) -> None:
        """
        Save cluster to database.
        
        Args:
            cluster: Cluster to save
        """
        # Save cluster
        cluster_query = text("""
            INSERT INTO wallet_clusters (
                cluster_id,
                member_addresses,
                member_count,
                primary_address,
                cluster_type,
                confidence,
                shared_funding_source,
                funding_source_address,
                synchronized_trades_count,
                similar_position_sizes,
                similar_market_selection,
                total_volume_usd,
                total_pnl_usd,
                combined_win_rate,
                avg_member_age_hours,
                flagged_for_review,
                is_insider_cluster,
                insider_score,
                first_detected,
                last_activity
            ) VALUES (
                :cluster_id,
                :member_addresses,
                :member_count,
                :primary_address,
                :cluster_type,
                :confidence,
                :shared_funding_source,
                :funding_source_address,
                :synchronized_trades_count,
                :similar_position_sizes,
                :similar_market_selection,
                :total_volume_usd,
                :total_pnl_usd,
                :combined_win_rate,
                :avg_member_age_hours,
                :flagged_for_review,
                :is_insider_cluster,
                :insider_score,
                :first_detected,
                :last_activity
            )
            ON CONFLICT (cluster_id) DO UPDATE SET
                member_addresses = EXCLUDED.member_addresses,
                member_count = EXCLUDED.member_count,
                confidence = EXCLUDED.confidence,
                synchronized_trades_count = EXCLUDED.synchronized_trades_count,
                total_volume_usd = EXCLUDED.total_volume_usd,
                total_pnl_usd = EXCLUDED.total_pnl_usd,
                combined_win_rate = EXCLUDED.combined_win_rate,
                is_insider_cluster = EXCLUDED.is_insider_cluster,
                insider_score = EXCLUDED.insider_score,
                last_activity = EXCLUDED.last_activity,
                updated_at = NOW()
        """)
        
        try:
            await self.session.execute(cluster_query, {
                "cluster_id": cluster.cluster_id,
                "member_addresses": cluster.member_addresses,
                "member_count": cluster.member_count,
                "primary_address": cluster.primary_address,
                "cluster_type": cluster.cluster_type.value,
                "confidence": float(cluster.confidence),
                "shared_funding_source": cluster.shared_funding_source,
                "funding_source_address": cluster.funding_source_address,
                "synchronized_trades_count": cluster.synchronized_trades_count,
                "similar_position_sizes": cluster.similar_position_sizes,
                "similar_market_selection": cluster.similar_market_selection,
                "total_volume_usd": float(cluster.total_volume_usd),
                "total_pnl_usd": float(cluster.total_pnl_usd),
                "combined_win_rate": float(cluster.combined_win_rate),
                "avg_member_age_hours": float(cluster.avg_member_age_hours),
                "flagged_for_review": cluster.flagged_for_review,
                "is_insider_cluster": cluster.is_insider_cluster,
                "insider_score": float(cluster.insider_score),
                "first_detected": cluster.first_detected,
                "last_activity": cluster.last_activity
            })
            
            # Save memberships
            for address in cluster.member_addresses:
                membership_query = text("""
                    INSERT INTO cluster_memberships (
                        cluster_id,
                        trader_address,
                        membership_confidence,
                        is_primary_member,
                        role
                    ) VALUES (
                        :cluster_id,
                        :trader_address,
                        :confidence,
                        :is_primary,
                        :role
                    )
                    ON CONFLICT (cluster_id, trader_address) DO UPDATE SET
                        membership_confidence = EXCLUDED.membership_confidence,
                        added_at = NOW()
                """)
                
                await self.session.execute(membership_query, {
                    "cluster_id": cluster.cluster_id,
                    "trader_address": address,
                    "confidence": float(cluster.confidence),
                    "is_primary": address == cluster.primary_address,
                    "role": "leader" if address == cluster.primary_address else "follower"
                })
            
            await self.session.commit()
            
            self.logger.info(
                "cluster_saved",
                cluster_id=cluster.cluster_id,
                members=cluster.member_count,
                confidence=float(cluster.confidence)
            )
            
        except Exception as e:
            self.logger.error(
                "save_cluster_failed",
                cluster_id=cluster.cluster_id,
                error=str(e)
            )
            await self.session.rollback()
    
    async def get_cluster_aggregate_position(
        self,
        cluster_id: str,
        market_id: str
    ) -> Dict:
        """
        Get the aggregate position of a cluster in a market.
        
        This reveals the TRUE exposure that coordinated wallets have.
        
        Args:
            cluster_id: Cluster ID
            market_id: Market ID
            
        Returns:
            Dict with aggregate position info
        """
        query = text("""
            SELECT 
                SUM(CASE WHEN wt.side = 'buy' THEN wt.size_usd ELSE -wt.size_usd END) as net_position,
                SUM(wt.size_usd) as total_volume,
                COUNT(*) as trade_count,
                COUNT(DISTINCT cm.trader_address) as unique_members_active
            FROM cluster_memberships cm
            JOIN wallet_trades wt ON cm.trader_address = wt.trader_address
            WHERE cm.cluster_id = :cluster_id
              AND wt.market_id = :market_id
        """)
        
        try:
            result = await self.session.execute(query, {
                "cluster_id": cluster_id,
                "market_id": market_id
            })
            row = result.fetchone()
            
            if row:
                return {
                    "cluster_id": cluster_id,
                    "market_id": market_id,
                    "net_position_usd": float(row.net_position or 0),
                    "total_volume_usd": float(row.total_volume or 0),
                    "trade_count": row.trade_count,
                    "unique_members_active": row.unique_members_active
                }
            
        except Exception as e:
            self.logger.error("get_cluster_position_failed", error=str(e))
        
        return {
            "cluster_id": cluster_id,
            "market_id": market_id,
            "net_position_usd": 0,
            "total_volume_usd": 0,
            "trade_count": 0,
            "unique_members_active": 0
        }
