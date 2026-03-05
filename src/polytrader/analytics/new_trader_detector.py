"""
New Trader Detection Service (MVP).

Polls for recent trades and detects new trader addresses for profiling.
This is the MVP implementation using polling - can be upgraded to WebSocket-based
real-time detection via Polygon RPC in a future iteration.

Workflow:
1. Poll recent trades every 30-60 seconds
2. Extract maker/taker addresses from trades
3. Detect new addresses (not seen before)
4. Queue significant traders for profiling
5. Profile via Polymarket API
6. Add to whale tracking if profitable

Integration points:
- Uses existing WhaleDiscovery for profiling
- Uses InsiderDetector for insider scoring
- Stores in wallet_trades and trader_profiles tables
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Set, Callable, Any
from collections import defaultdict

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.config import get_settings

logger = get_logger(__name__)


@dataclass
class DetectedTrade:
    """A trade detected from on-chain or API data."""
    
    tx_hash: str
    trader_address: str
    market_id: str
    outcome_id: str
    side: str  # 'buy' or 'sell'
    size_usd: Decimal
    price: float
    timestamp: datetime
    is_maker: bool = False  # True if this address is the maker
    counterparty: Optional[str] = None
    block_number: Optional[int] = None


@dataclass
class NewTraderCandidate:
    """A newly discovered trader candidate for profiling."""
    
    address: str
    discovered_at: datetime
    discovery_trade: DetectedTrade
    trade_count: int = 1
    total_volume: Decimal = Decimal("0")
    markets_traded: Set[str] = field(default_factory=set)
    
    # Set after profiling
    profiled: bool = False
    is_worth_tracking: bool = False
    win_rate: Optional[float] = None
    total_pnl: Optional[Decimal] = None


class NewTraderDetector:
    """
    MVP service for detecting and profiling new traders.
    
    Uses polling-based approach with existing infrastructure:
    - Polls for recent trades from subgraph/API
    - Tracks known addresses in memory + database
    - Profiles new significant traders via Polymarket API
    - Integrates with whale tracking and insider detection
    
    Configuration:
        poll_interval_seconds: How often to poll for new trades (default: 60)
        min_trade_size_usd: Minimum trade size to consider (default: 1000)
        high_value_threshold_usd: Threshold for immediate profiling (default: 10000)
        min_trades_for_profiling: Trades before profiling (default: 2)
        lookback_minutes: How far back to look on each poll (default: 30).
            Must exceed Goldsky subgraph indexing delay (~23 min).

    Example:
        ```python
        detector = NewTraderDetector(session)
        
        # Start the detection loop
        await detector.run()
        
        # Or process a single batch
        new_traders = await detector.poll_and_detect()
        ```
    """
    
    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        poll_interval_seconds: int = 60,
        min_trade_size_usd: Decimal = Decimal("500"),  # Top ~0.5% of trades
        high_value_threshold_usd: Decimal = Decimal("1000"),  # Immediate profiling for $1k+
        min_trades_for_profiling: int = 2,
        lookback_minutes: int = 90,
        database: Optional[Any] = None,  # Database object for session-per-operation
    ):
        """
        Initialize the new trader detector.

        Args:
            session: Database session (optional, prefer passing database instead)
            poll_interval_seconds: Polling interval
            min_trade_size_usd: Minimum trade size to consider
            high_value_threshold_usd: Threshold for immediate profiling
            min_trades_for_profiling: Min trades before profiling
            lookback_minutes: How far back to look on each poll
            database: Database object for session-per-operation (recommended)
        """
        self.session = session
        self._database = database
        self.poll_interval = poll_interval_seconds
        self.min_trade_size = min_trade_size_usd
        self.high_value_threshold = high_value_threshold_usd
        self.min_trades_for_profiling = min_trades_for_profiling
        self.lookback_minutes = lookback_minutes
        
        # Known addresses (loaded from DB on startup)
        self.known_addresses: Set[str] = set()
        
        # Pending profiling queue
        self.pending_candidates: Dict[str, NewTraderCandidate] = {}
        
        # Fresh wallet alerter (lazy loaded)
        self._alerter = None
        
        # Statistics
        self.stats = {
            'polls_completed': 0,
            'trades_processed': 0,
            'new_addresses_found': 0,
            'profiles_completed': 0,
            'traders_added_to_tracking': 0,
        }
        
        # Event callbacks
        self._on_new_trader_callbacks: List[Callable] = []
        self._on_profile_complete_callbacks: List[Callable] = []
        
        # Control
        self._running = False
        self._last_poll_time: Optional[datetime] = None
        self._consecutive_empty_polls = 0
        
        self.logger = logger
    
    async def initialize(self) -> None:
        """Initialize detector.

        Note: Pre-loading known addresses is disabled for production deployments
        to avoid initialization hangs on large tables. Addresses are learned
        dynamically as trades are processed.
        """
        # Skip pre-loading known addresses - causes initialization hangs on large tables
        # Addresses will be learned dynamically as trades come in
        self.logger.info(
            "new_trader_detector_initialized",
            known_addresses=len(self.known_addresses),
            poll_interval=self.poll_interval,
            min_trade_size=float(self.min_trade_size),
            preload_disabled=True,
            message="Starting with empty known_addresses - will learn dynamically"
        )
    
    async def _load_known_addresses(self) -> None:
        """Load known addresses from trader_profiles and wallet_trades tables."""
        try:
            # Set timeout for the session
            await self.session.execute(text("SET statement_timeout = '10s'"))

            # Load from trader_profiles (with limit)
            profiles_query = text("""
                SELECT DISTINCT trader_id FROM trader_profiles
                LIMIT 100000
            """)
            result = await self.session.execute(profiles_query)
            # Use async iteration instead of blocking fetchall()
            for row in result:
                self.known_addresses.add(row.trader_id.lower())

            # Set timeout for wallet_trades query (larger table)
            await self.session.execute(text("SET statement_timeout = '15s'"))

            # Load from wallet_trades (recent activity, limited)
            trades_query = text("""
                SELECT DISTINCT trader_address
                FROM wallet_trades
                WHERE timestamp > NOW() - INTERVAL '7 days'
                LIMIT 100000
            """)
            result = await self.session.execute(trades_query)
            # Use async iteration instead of blocking fetchall()
            for row in result:
                self.known_addresses.add(row.trader_address.lower())

            self.logger.info(
                "known_addresses_loaded",
                count=len(self.known_addresses)
            )

        except Exception as e:
            self.logger.warning(
                "load_known_addresses_partial_failure",
                error=str(e),
                message="Failed to load some known addresses - will learn dynamically"
            )
    
    async def run(self) -> None:
        """
        Run the detection loop continuously.
        
        Polls for trades, detects new addresses, and profiles candidates.
        """
        self._running = True
        self.logger.info("new_trader_detector_started", lookback_minutes=self.lookback_minutes)

        try:
            while self._running:
                try:
                    # Poll and detect new traders
                    await self.poll_and_detect()
                    
                    # Process pending profiling queue
                    await self.process_profiling_queue()
                    
                    # Update stats
                    self.stats['polls_completed'] += 1
                    self._last_poll_time = datetime.now(timezone.utc)

                    # Periodic heartbeat (every 50 polls ≈ every ~25 min at 30s interval)
                    if self.stats['polls_completed'] % 50 == 0:
                        self.logger.warning(
                            "detector_heartbeat",
                            polls_completed=self.stats['polls_completed'],
                            trades_processed=self.stats['trades_processed'],
                            new_addresses_found=self.stats['new_addresses_found'],
                            known_addresses=len(self.known_addresses),
                            consecutive_empty_polls=self._consecutive_empty_polls,
                        )
                    
                except Exception as e:
                    # Rollback shared session if available (best-effort).
                    # If the connection was killed by Railway proxy, rollback
                    # won't help — session-per-operation via _database avoids this.
                    if self.session is not None:
                        try:
                            await self.session.rollback()
                        except Exception:
                            pass
                    self.logger.error(
                        "detection_loop_error",
                        error=str(e),
                        polls_completed=self.stats['polls_completed']
                    )
                
                # Wait for next poll
                await asyncio.sleep(self.poll_interval)
                
        finally:
            self._running = False
            self.logger.info(
                "new_trader_detector_stopped",
                stats=self.stats
            )
    
    def stop(self) -> None:
        """Stop the detection loop."""
        self._running = False
    
    async def poll_and_detect(self) -> List[NewTraderCandidate]:
        """
        Poll for recent trades and detect new trader addresses.
        
        Returns:
            List of newly discovered trader candidates
        """
        # Fetch recent trades
        trades = await self._fetch_recent_trades()
        
        if not trades:
            return []
        
        new_candidates = []
        
        for trade in trades:
            self.stats['trades_processed'] += 1
            
            # Skip if below minimum size
            if trade.size_usd < self.min_trade_size:
                continue
            
            # Normalize address
            address = trade.trader_address.lower()
            
            # Check if new
            if address not in self.known_addresses:
                self.known_addresses.add(address)
                self.stats['new_addresses_found'] += 1
                
                # Create candidate
                candidate = NewTraderCandidate(
                    address=address,
                    discovered_at=datetime.now(timezone.utc),
                    discovery_trade=trade,
                    trade_count=1,
                    total_volume=trade.size_usd,
                    markets_traded={trade.market_id},
                )
                
                # Add to pending queue
                self.pending_candidates[address] = candidate
                new_candidates.append(candidate)
                
                # Log discovery
                self.logger.info(
                    "new_trader_discovered",
                    address=address[:10] + "...",
                    trade_size=float(trade.size_usd),
                    market_id=trade.market_id[:20] if trade.market_id else None,
                    side=trade.side,
                )
                
                # Save to database
                await self._save_wallet_trade(trade, is_first_trade=True)
                
                # Trigger callbacks
                for callback in self._on_new_trader_callbacks:
                    try:
                        await callback(candidate)
                    except Exception as e:
                        self.logger.error("callback_error", error=str(e))
                
                # Generate fresh wallet alert for all significant new trades
                # (downstream FreshWalletAlerter and SignalConverter apply their own filtering)
                await self._generate_alert(
                    address=address,
                    trade_size=trade.size_usd,
                    market_id=trade.market_id,
                    outcome_id=trade.outcome_id,
                    trade_price=trade.price,
                    trade_side=trade.side,
                    trade_timestamp=trade.timestamp,
                )

            else:
                # Known address - update candidate if pending
                if address in self.pending_candidates:
                    candidate = self.pending_candidates[address]
                    candidate.trade_count += 1
                    candidate.total_volume += trade.size_usd
                    candidate.markets_traded.add(trade.market_id)
                
                # Save trade anyway for tracking
                await self._save_wallet_trade(trade, is_first_trade=False)
        
        return new_candidates
    
    async def process_realtime_trade(self, parsed_trade: Any) -> Optional[NewTraderCandidate]:
        """
        Process a single trade from real-time WebSocket subscription.
        
        This method is called by the PolygonEventSubscriber for each
        OrderFilled event received via WebSocket.
        
        Args:
            parsed_trade: ParsedTrade from PolygonEventSubscriber
            
        Returns:
            NewTraderCandidate if a new trader was discovered, None otherwise
        """
        try:
            # Convert ParsedTrade to DetectedTrade for both maker and taker
            # Process both addresses from the trade
            new_candidate = None
            
            for address, is_maker in [(parsed_trade.maker, True), (parsed_trade.taker, False)]:
                # Skip zero addresses
                if not address or address == "0x" + "0" * 40:
                    continue
                
                # Normalize
                address = address.lower()
                
                # Determine side based on whether this address is buying or selling
                if parsed_trade.is_maker_giving_usdc():
                    # Maker gave USDC = maker is buyer
                    side = "buy" if is_maker else "sell"
                elif parsed_trade.is_taker_giving_usdc():
                    # Taker gave USDC = taker is buyer
                    side = "sell" if is_maker else "buy"
                else:
                    side = "unknown"
                
                # Create DetectedTrade
                trade = DetectedTrade(
                    tx_hash=parsed_trade.tx_hash,
                    trader_address=address,
                    market_id=parsed_trade.get_outcome_token_id(),  # Use token ID as market proxy
                    outcome_id=parsed_trade.get_outcome_token_id(),
                    side=side,
                    size_usd=parsed_trade.usd_value,
                    price=parsed_trade.price,
                    timestamp=parsed_trade.timestamp,
                    is_maker=is_maker,
                    counterparty=parsed_trade.taker if is_maker else parsed_trade.maker,
                    block_number=parsed_trade.block_number,
                )
                
                # Process the trade
                self.stats['trades_processed'] += 1
                
                # Skip if below minimum size
                if trade.size_usd < self.min_trade_size:
                    continue
                
                # Check if new address
                if address not in self.known_addresses:
                    self.known_addresses.add(address)
                    self.stats['new_addresses_found'] += 1
                    
                    # Create candidate
                    candidate = NewTraderCandidate(
                        address=address,
                        discovered_at=datetime.now(timezone.utc),
                        discovery_trade=trade,
                        trade_count=1,
                        total_volume=trade.size_usd,
                        markets_traded={trade.market_id},
                    )
                    
                    # Add to pending queue
                    self.pending_candidates[address] = candidate
                    
                    # Log discovery
                    self.logger.info(
                        "new_trader_discovered_realtime",
                        address=address[:10] + "...",
                        trade_size=float(trade.size_usd),
                        side=side,
                        tx_hash=trade.tx_hash[:20] + "..." if trade.tx_hash else None,
                        block=trade.block_number,
                    )
                    
                    # Save to database
                    await self._save_wallet_trade(trade, is_first_trade=True)
                    
                    # Trigger callbacks
                    for callback in self._on_new_trader_callbacks:
                        try:
                            result = callback(candidate)
                            if asyncio.iscoroutine(result):
                                await result
                        except Exception as e:
                            self.logger.error("callback_error", error=str(e))
                    
                    new_candidate = candidate

                    # Generate fresh wallet alert for all significant new trades
                    # (downstream FreshWalletAlerter and SignalConverter apply their own filtering)
                    await self._generate_alert(
                        address=address,
                        trade_size=trade.size_usd,
                        market_id=trade.market_id,
                        outcome_id=trade.outcome_id,
                        trade_price=trade.price,
                        trade_side=trade.side,
                        trade_timestamp=trade.timestamp,
                    )

                else:
                    # Known address - update candidate if pending
                    if address in self.pending_candidates:
                        candidate = self.pending_candidates[address]
                        candidate.trade_count += 1
                        candidate.total_volume += trade.size_usd
                        candidate.markets_traded.add(trade.market_id)
                    
                    # Save trade for tracking
                    await self._save_wallet_trade(trade, is_first_trade=False)
            
            return new_candidate
            
        except Exception as e:
            self.logger.error("process_realtime_trade_error", error=str(e))
            return None
    
    async def run_realtime(
        self,
        wss_url: Optional[str] = None,
        on_fallback: Optional[Callable[[], Any]] = None,
    ) -> None:
        """
        Run in real-time mode using Polygon WebSocket subscription.

        This replaces the polling loop with a WebSocket subscription
        to CTF Exchange OrderFilled events.

        Args:
            wss_url: Optional WebSocket URL override
            on_fallback: Optional callback when WebSocket fails and max retries reached.
                         Use this to switch to polling mode.
        """
        try:
            from polytrader.data.polygon.event_subscriber import (
                PolygonEventSubscriber,
                ParsedTrade,
            )
        except ImportError:
            self.logger.error("polygon_subscriber_not_available")
            raise ImportError(
                "Polygon event subscriber not available. "
                "Ensure web3>=7.0.0 is installed."
            )
        
        self._running = True
        self.logger.info("new_trader_detector_realtime_mode_started")

        # Create subscriber with fallback callback for graceful degradation
        subscriber = PolygonEventSubscriber(
            wss_url=wss_url,
            on_fallback=on_fallback,
        )
        
        # Define trade handler
        async def on_trade(trade: ParsedTrade):
            await self.process_realtime_trade(trade)
            # Periodically process profiling queue
            if self.stats['trades_processed'] % 10 == 0:
                await self.process_profiling_queue()
        
        # Define error handler
        async def on_error(e: Exception):
            self.logger.error("websocket_error", error=str(e))
        
        try:
            # Start background task for periodic profiling
            profiling_task = asyncio.create_task(self._periodic_profiling())
            
            # Run subscription (blocks until stopped)
            await subscriber.subscribe(on_trade=on_trade, on_error=on_error)
            
        except asyncio.CancelledError:
            self.logger.info("realtime_mode_cancelled")
        finally:
            subscriber.stop()
            self._running = False
            self.logger.info(
                "new_trader_detector_realtime_stopped",
                stats=self.stats
            )
    
    async def _periodic_profiling(self) -> None:
        """Background task for periodic profiling of candidates."""
        while self._running:
            try:
                await self.process_profiling_queue()
            except Exception as e:
                self.logger.error("periodic_profiling_error", error=str(e))
            await asyncio.sleep(30)  # Profile every 30 seconds
    
    async def _fetch_recent_trades(self) -> List[DetectedTrade]:
        """
        Fetch recent trades from available sources.
        
        Uses wallet_trades table for recent entries, or falls back to
        subgraph/API if needed.
        
        Returns:
            List of detected trades
        """
        cutoff_time = datetime.now(timezone.utc) - timedelta(minutes=self.lookback_minutes)

        # Option 1: Try to get from existing data collection
        # (assumes trades are being collected elsewhere)
        trades = await self._fetch_from_database(cutoff_time)

        if trades:
            self._consecutive_empty_polls = 0
            return trades

        # Option 2: Fetch directly from subgraph (if no recent data)
        trades = await self._fetch_from_subgraph(cutoff_time)

        if trades:
            self._consecutive_empty_polls = 0
        else:
            self._consecutive_empty_polls += 1
            if self._consecutive_empty_polls % 10 == 0:
                self.logger.warning(
                    "all_data_sources_empty",
                    consecutive_empty_polls=self._consecutive_empty_polls,
                    lookback_minutes=self.lookback_minutes,
                    message="Both database and subgraph returned zero trades. "
                            "Check data-collection service and Goldsky orderbook-subgraph availability.",
                )

        return trades
    
    async def _fetch_from_database(self, cutoff_time: datetime) -> List[DetectedTrade]:
        """Fetch recent trades from wallet_trades table.

        Uses session-per-operation to avoid shared session poisoning
        from Railway DB proxy connection timeouts.
        """
        query = text("""
            SELECT
                trader_address,
                market_id,
                outcome_id,
                side,
                size_usd,
                price,
                timestamp,
                source
            FROM wallet_trades
            WHERE timestamp >= :cutoff_time
            ORDER BY timestamp DESC
            LIMIT 1000
        """)

        try:
            if self._database is not None:
                async with self._database.async_session() as session:
                    result = await session.execute(query, {"cutoff_time": cutoff_time})
                    rows = result.fetchall()
            else:
                result = await self.session.execute(query, {"cutoff_time": cutoff_time})
                rows = result.fetchall()

            trades = []
            for row in rows:
                trades.append(DetectedTrade(
                    tx_hash=f"db_{row.timestamp.timestamp()}",  # Placeholder
                    trader_address=row.trader_address,
                    market_id=row.market_id,
                    outcome_id=row.outcome_id,
                    side=row.side,
                    size_usd=Decimal(str(row.size_usd)),
                    price=float(row.price),
                    timestamp=row.timestamp,
                ))

            return trades

        except Exception as e:
            self.logger.warning("database_fetch_failed", error=str(e))
            return []
    
    async def _fetch_from_subgraph(self, cutoff_time: datetime) -> List[DetectedTrade]:
        """
        Fetch recent trades from Polymarket subgraph.

        Uses query_order_filled_events to get all recent order fill events,
        then extracts maker/taker addresses for new trader detection.
        """
        # Import subgraph client lazily to avoid circular imports
        try:
            from polytrader.data.polymarket.subgraph_client import PolymarketSubgraphClient
        except ImportError:
            self.logger.warning("subgraph_client_not_available")
            return []

        try:
            client = PolymarketSubgraphClient()

            # Query recent order filled events (all addresses)
            events = await client.query_order_filled_events(
                since=cutoff_time,
                limit=500,  # Reasonable batch size for polling
            )

            if not events:
                self.logger.debug("no_subgraph_events", since=cutoff_time.isoformat())
                return []

            trades = []
            for event in events:
                try:
                    # Determine trade direction and pricing
                    # maker_asset_id == "0" means maker is giving USDC (buying)
                    is_maker_buying = event.maker_asset_id == "0"

                    # Scale amounts from wei (6 decimals for USDC)
                    maker_amount = event.maker_amount_filled / Decimal(1_000_000)
                    taker_amount = event.taker_amount_filled / Decimal(1_000_000)

                    if is_maker_buying:
                        # Maker buys tokens with USDC
                        size_usd = maker_amount
                        price = float(maker_amount / taker_amount) if taker_amount > 0 else 0
                        token_id = event.taker_asset_id
                    else:
                        # Maker sells tokens for USDC
                        size_usd = taker_amount
                        price = float(taker_amount / maker_amount) if maker_amount > 0 else 0
                        token_id = event.maker_asset_id

                    # Create trade for maker
                    maker_trade = DetectedTrade(
                        tx_hash=event.transaction_hash,
                        trader_address=event.maker,
                        market_id=token_id,
                        outcome_id=token_id,
                        side="buy" if is_maker_buying else "sell",
                        size_usd=size_usd,
                        price=price,
                        timestamp=event.timestamp,
                        is_maker=True,
                        counterparty=event.taker,
                    )
                    trades.append(maker_trade)

                    # Create trade for taker (opposite side)
                    taker_trade = DetectedTrade(
                        tx_hash=event.transaction_hash,
                        trader_address=event.taker,
                        market_id=token_id,
                        outcome_id=token_id,
                        side="sell" if is_maker_buying else "buy",
                        size_usd=size_usd,
                        price=price,
                        timestamp=event.timestamp,
                        is_maker=False,
                        counterparty=event.maker,
                    )
                    trades.append(taker_trade)

                except Exception as e:
                    self.logger.debug(
                        "trade_conversion_error",
                        event_id=event.id,
                        error=str(e)
                    )
                    continue

            self.logger.info(
                "subgraph_trades_fetched",
                events=len(events),
                trades=len(trades),
                since=cutoff_time.isoformat()
            )

            return trades

        except Exception as e:
            self.logger.warning(
                "subgraph_fetch_failed",
                error=str(e),
                since=cutoff_time.isoformat()
            )
            return []
    
    async def _save_wallet_trade(
        self,
        trade: DetectedTrade,
        is_first_trade: bool = False
    ) -> None:
        """Save a trade to the wallet_trades table.

        Uses session-per-operation to avoid concurrency issues when
        multiple WebSocket events are processed in parallel.
        """
        query = text("""
            INSERT INTO wallet_trades (
                trader_address,
                market_id,
                outcome_id,
                side,
                size_usd,
                price,
                timestamp,
                is_first_trade,
                is_first_market_trade,
                source
            ) VALUES (
                :trader_address,
                :market_id,
                :outcome_id,
                :side,
                :size_usd,
                :price,
                :timestamp,
                :is_first_trade,
                :is_first_market_trade,
                'detector'
            )
            ON CONFLICT DO NOTHING
        """)

        params = {
            "trader_address": trade.trader_address.lower(),
            "market_id": trade.market_id,
            "outcome_id": trade.outcome_id,
            "side": trade.side,
            "size_usd": float(trade.size_usd),
            "price": trade.price,
            "timestamp": trade.timestamp,
            "is_first_trade": is_first_trade,
            "is_first_market_trade": is_first_trade,  # Simplified
        }

        # Use session-per-operation if database is available (prevents concurrency issues)
        if self._database is not None:
            try:
                async with self._database.async_session() as session:
                    await session.execute(query, params)
                    # Commit happens automatically on context exit
            except Exception as e:
                self.logger.warning("save_wallet_trade_failed", error=str(e))
        else:
            # Fallback to shared session (legacy mode, not safe for concurrent WebSocket)
            try:
                await self.session.execute(query, params)
                await self.session.commit()
            except Exception as e:
                self.logger.warning("save_wallet_trade_failed", error=str(e))
                await self.session.rollback()
    
    async def process_profiling_queue(self) -> int:
        """
        Process pending candidates and profile them.

        Profiles candidates that meet the threshold:
        - At least min_trades_for_profiling trades, OR
        - Total volume >= high_value_threshold

        Returns:
            Number of profiles completed
        """
        profiles_completed = 0
        to_remove = []

        # Iterate over a copy to avoid "dictionary changed size during iteration"
        # when concurrent WebSocket events add new candidates
        for address, candidate in list(self.pending_candidates.items()):
            # Skip already profiled
            if candidate.profiled:
                to_remove.append(address)
                continue
            
            # Check if ready for profiling
            should_profile = (
                candidate.trade_count >= self.min_trades_for_profiling or
                candidate.total_volume >= self.high_value_threshold
            )
            
            if should_profile:
                success = await self._profile_candidate(candidate)
                if success:
                    profiles_completed += 1
                    self.stats['profiles_completed'] += 1
                    to_remove.append(address)
        
        # Clean up processed candidates
        for address in to_remove:
            if address in self.pending_candidates:
                del self.pending_candidates[address]
        
        return profiles_completed
    
    async def _profile_candidate(self, candidate: NewTraderCandidate) -> bool:
        """
        Profile a new trader candidate using Polymarket API.
        
        Args:
            candidate: The candidate to profile
            
        Returns:
            True if profiling succeeded
        """
        try:
            # Import data client lazily
            from polytrader.data.polymarket.data_client import DataClient
            
            data_client = DataClient()
            
            # Fetch positions from API
            positions = data_client.get_user_positions(
                user=candidate.address,
                limit=100,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )
            
            if not positions:
                self.logger.debug(
                    "no_positions_found",
                    address=candidate.address[:10] + "..."
                )
                candidate.profiled = True
                return True
            
            # Calculate metrics
            total_pnl = sum(p.get('cashPnl', 0) for p in positions)
            profitable = len([p for p in positions if p.get('cashPnl', 0) > 0])
            win_rate = profitable / len(positions) if positions else 0
            
            candidate.win_rate = win_rate
            candidate.total_pnl = Decimal(str(total_pnl))
            candidate.profiled = True
            
            # Determine if worth tracking
            # Criteria: win rate > 55% OR significant positive P&L
            candidate.is_worth_tracking = (
                win_rate > 0.55 or
                total_pnl > 1000 or
                candidate.total_volume > self.high_value_threshold
            )
            
            self.logger.info(
                "trader_profiled",
                address=candidate.address[:10] + "...",
                positions=len(positions),
                win_rate=f"{win_rate:.1%}",
                total_pnl=float(total_pnl),
                worth_tracking=candidate.is_worth_tracking,
            )
            
            # Save profile to database
            await self._save_trader_profile(candidate, positions)
            
            # Add to whale tracking if worth it
            if candidate.is_worth_tracking:
                await self._add_to_whale_tracking(candidate)
                self.stats['traders_added_to_tracking'] += 1
            
            # Trigger callbacks
            for callback in self._on_profile_complete_callbacks:
                try:
                    await callback(candidate)
                except Exception as e:
                    self.logger.error("profile_callback_error", error=str(e))
            
            return True
            
        except Exception as e:
            self.logger.error(
                "profile_candidate_failed",
                address=candidate.address[:10] + "...",
                error=str(e)
            )
            return False
    
    async def _save_trader_profile(
        self,
        candidate: NewTraderCandidate,
        positions: List[dict]
    ) -> None:
        """Save trader profile to database.

        Uses session-per-operation to avoid concurrency issues when
        multiple WebSocket events are processed in parallel.
        """
        total_volume = sum(p.get('currentValue', 0) for p in positions)
        total_pnl = sum(p.get('cashPnl', 0) for p in positions)
        win_rate = candidate.win_rate or 0

        # Determine tier
        if total_volume > 100000:
            tier = "whale"
        elif win_rate > 0.55 and total_pnl > 0:
            tier = "profitable"
        elif win_rate > 0.50:
            tier = "active"
        else:
            tier = "casual"

        query = text("""
            INSERT INTO trader_profiles (
                trader_id,
                total_trades,
                total_volume_traded,
                total_pnl,
                win_rate,
                avg_position_size,
                trader_tier,
                first_seen_timestamp,
                api_last_updated,
                updated_at
            ) VALUES (
                :trader_id,
                :total_trades,
                :total_volume,
                :total_pnl,
                :win_rate,
                :avg_position_size,
                :trader_tier,
                :first_seen,
                NOW(),
                NOW()
            )
            ON CONFLICT (trader_id) DO UPDATE SET
                total_trades = EXCLUDED.total_trades,
                total_volume_traded = EXCLUDED.total_volume_traded,
                total_pnl = EXCLUDED.total_pnl,
                win_rate = EXCLUDED.win_rate,
                avg_position_size = EXCLUDED.avg_position_size,
                trader_tier = EXCLUDED.trader_tier,
                api_last_updated = NOW(),
                updated_at = NOW()
        """)

        params = {
            "trader_id": candidate.address,
            "total_trades": len(positions),
            "total_volume": total_volume,
            "total_pnl": total_pnl,
            "win_rate": win_rate,
            "avg_position_size": total_volume / max(len(positions), 1),
            "trader_tier": tier,
            "first_seen": candidate.discovered_at,
        }

        # Use session-per-operation if database is available (prevents concurrency issues)
        if self._database is not None:
            try:
                async with self._database.async_session() as session:
                    await session.execute(query, params)
                    # Commit happens automatically on context exit
            except Exception as e:
                self.logger.error("save_trader_profile_failed", error=str(e))
        else:
            # Fallback to shared session (legacy mode, not safe for concurrent WebSocket)
            try:
                await self.session.execute(query, params)
                await self.session.commit()
            except Exception as e:
                self.logger.error("save_trader_profile_failed", error=str(e))
                await self.session.rollback()
    
    async def _add_to_whale_tracking(self, candidate: NewTraderCandidate) -> None:
        """Add a worth-tracking trader to whale curated list."""
        try:
            from polytrader.analytics.factors.curated_whales import add_discovered_whale, persist_discovered_whale

            _det_name = f"Auto-discovered ({candidate.win_rate:.0%} WR)" if candidate.win_rate else "Auto-discovered"
            add_discovered_whale(
                address=candidate.address,
                name=_det_name,
                source="new_trader_detector",
                notable_bets=[f"${float(candidate.total_volume):.0f} volume"],
                estimated_volume=float(candidate.total_volume),
            )
            if self._database is not None:
                async with self._database.async_session() as _persist_session:
                    await persist_discovered_whale(
                        session=_persist_session,
                        address=candidate.address,
                        name=_det_name,
                        source="new_trader_detector",
                        estimated_volume=float(candidate.total_volume),
                        metadata={"win_rate": candidate.win_rate, "trade_count": candidate.trade_count},
                    )
            
            self.logger.info(
                "trader_added_to_whale_tracking",
                address=candidate.address[:10] + "...",
                win_rate=candidate.win_rate,
                volume=float(candidate.total_volume),
            )
            
        except Exception as e:
            self.logger.warning(
                "add_to_whale_tracking_failed",
                address=candidate.address[:10] + "...",
                error=str(e)
            )
    
    # Event registration
    
    def on_new_trader(self, callback: Callable[[NewTraderCandidate], Any]) -> None:
        """Register callback for new trader discoveries."""
        self._on_new_trader_callbacks.append(callback)
    
    def on_profile_complete(self, callback: Callable[[NewTraderCandidate], Any]) -> None:
        """Register callback for completed profiles."""
        self._on_profile_complete_callbacks.append(callback)
    
    # Alert generation
    
    async def _get_alerter(self):
        """Get or create the fresh wallet alerter."""
        if self._alerter is None:
            try:
                from polytrader.analytics.fresh_wallet_alerter import FreshWalletAlerter
                self._alerter = FreshWalletAlerter(
                    self.session,
                    broadcast_alerts=True,
                    database=self._database,  # Pass database for session-per-operation
                )
            except Exception as e:
                self.logger.warning("alerter_init_failed", error=str(e))
        return self._alerter
    
    async def _get_cached_wallet_age(self, address: str) -> Optional[float]:
        """Look up cached wallet age from trader_profiles table.

        Phase 3 optimization: DB lookup (~2ms) instead of API call (~500ms).

        Args:
            address: Wallet address to look up

        Returns:
            Wallet age in hours if cached, None if not found
        """
        query = text("""
            SELECT first_seen_timestamp, wallet_age_hours
            FROM trader_profiles
            WHERE trader_id = :address
        """)

        try:
            # Use session-per-operation if database available
            if self._database is not None:
                async with self._database.async_session() as session:
                    result = await session.execute(query, {"address": address.lower()})
                    row = result.fetchone()
            else:
                result = await self.session.execute(query, {"address": address.lower()})
                row = result.fetchone()

            if row:
                # Prefer stored wallet_age_hours, fall back to calculated from first_seen
                if row.wallet_age_hours is not None:
                    return float(row.wallet_age_hours)
                elif row.first_seen_timestamp:
                    age_delta = datetime.now(timezone.utc) - row.first_seen_timestamp
                    return age_delta.total_seconds() / 3600.0
            return None

        except Exception as e:
            self.logger.warning("wallet_age_cache_lookup_failed", error=str(e))
            return None

    async def _generate_alert(
        self,
        address: str,
        trade_size: Decimal,
        market_id: Optional[str] = None,
        outcome_id: Optional[str] = None,
        trade_price: Optional[float] = None,
        trade_side: Optional[str] = None,
        trade_timestamp: Optional[datetime] = None,
    ) -> None:
        """Generate a fresh wallet alert for a new trader.

        Phase 3: Uses cached wallet age from DB (~2ms) instead of API call (~500ms).
        """
        try:
            # Look up cached wallet age first (Phase 3 optimization)
            cached_wallet_age = await self._get_cached_wallet_age(address)

            alerter = await self._get_alerter()
            if alerter:
                await alerter.evaluate_new_trader(
                    address=address,
                    first_trade_size=trade_size,
                    market_id=market_id,
                    outcome_id=outcome_id,
                    trade_price=trade_price,
                    trade_side=trade_side,
                    trade_timestamp=trade_timestamp,
                    cached_wallet_age_hours=cached_wallet_age,
                )
        except Exception as e:
            self.logger.warning("generate_alert_failed", error=str(e), address=address[:10])
    
    # Status and reporting
    
    def get_stats(self) -> Dict[str, Any]:
        """Get detector statistics."""
        return {
            **self.stats,
            'known_addresses': len(self.known_addresses),
            'pending_candidates': len(self.pending_candidates),
            'last_poll_time': self._last_poll_time.isoformat() if self._last_poll_time else None,
            'is_running': self._running,
        }
    
    def get_pending_candidates(self) -> List[NewTraderCandidate]:
        """Get list of candidates pending profiling."""
        return list(self.pending_candidates.values())
    
    async def get_recent_discoveries(
        self,
        hours: int = 24,
        limit: int = 100
    ) -> List[Dict]:
        """
        Get recently discovered traders from database.
        
        Args:
            hours: Hours of history to fetch
            limit: Maximum results
            
        Returns:
            List of discovery records
        """
        query = text("""
            SELECT 
                wt.trader_address,
                MIN(wt.timestamp) as first_seen,
                COUNT(*) as trade_count,
                SUM(wt.size_usd) as total_volume,
                MAX(wt.size_usd) as largest_trade,
                tp.win_rate,
                tp.total_pnl,
                tp.trader_tier
            FROM wallet_trades wt
            LEFT JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
            WHERE wt.is_first_trade = TRUE
              AND wt.timestamp > NOW() - make_interval(hours => :hours)
            GROUP BY wt.trader_address, tp.win_rate, tp.total_pnl, tp.trader_tier
            ORDER BY total_volume DESC
            LIMIT :limit
        """)
        
        try:
            params = {"hours": hours, "limit": limit}
            if self._database is not None:
                async with self._database.async_session() as session:
                    result = await session.execute(query, params)
                    rows = result.fetchall()
            elif self.session is not None:
                result = await self.session.execute(query, params)
                rows = result.fetchall()
            else:
                self.logger.warning("get_recent_discoveries_no_session")
                return []

            discoveries = []
            for row in rows:
                discoveries.append({
                    'address': row.trader_address,
                    'first_seen': row.first_seen.isoformat() if row.first_seen else None,
                    'trade_count': row.trade_count,
                    'total_volume': float(row.total_volume) if row.total_volume else 0,
                    'largest_trade': float(row.largest_trade) if row.largest_trade else 0,
                    'win_rate': float(row.win_rate) if row.win_rate else None,
                    'total_pnl': float(row.total_pnl) if row.total_pnl else None,
                    'tier': row.trader_tier,
                })

            return discoveries

        except Exception as e:
            self.logger.error("get_recent_discoveries_failed", error=str(e))
            return []


# Factory function
async def create_new_trader_detector(
    session: AsyncSession,
    **kwargs
) -> NewTraderDetector:
    """
    Create and initialize a new trader detector.
    
    Args:
        session: Database session
        **kwargs: Additional configuration options
        
    Returns:
        Initialized NewTraderDetector
    """
    detector = NewTraderDetector(session, **kwargs)
    await detector.initialize()
    return detector
