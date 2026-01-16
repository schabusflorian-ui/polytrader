"""
Market discovery service.

Discovers and syncs markets from Gamma API to database.
"""

from __future__ import annotations

from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import Database, MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


class MarketDiscoveryService:
    """Service for discovering and syncing markets from Gamma API."""

    def __init__(self, database: Optional[Database] = None, gamma_client: Optional[GammaClient] = None) -> None:
        """Initialize market discovery service.

        Args:
            database: Database instance (uses global if None).
            gamma_client: Gamma API client (creates new if None).
        """
        self.database = database or get_database()
        self.gamma_client = gamma_client or GammaClient()

    def discover_markets(
        self,
        status: str = "open",
        category: Optional[str] = None,
        limit: int = 100,
        incremental: bool = True,
    ) -> int:
        """Discover markets from Gamma API and sync to database.

        Args:
            status: Market status filter ('open', 'closed', 'resolved').
            category: Category filter (optional).
            limit: Maximum number of markets to fetch.

        Returns:
            Number of markets discovered and synced.
        """
        logger.info(
            "market_discovery_started",
            status=status,
            category=category,
            limit=limit,
            incremental=incremental,
        )

        try:
            # If incremental, get list of existing market IDs to skip
            existing_market_ids: set[str] = set()
            if incremental:
                with self.database.session() as session:
                    market_repo = MarketRepository(session)
                    # Get all existing markets (category filter not needed for incremental check)
                    existing_markets = market_repo.list_open(limit=10000)
                    existing_market_ids = {m.id for m in existing_markets}

            # Fetch markets from Gamma API
            markets_data = self.gamma_client.get_markets(
                status=status,
                category=category,
                limit=limit,
            )

            synced_count = 0
            skipped_count = 0

            with self.database.session() as session:
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)

                for event_data in markets_data:
                    # Gamma API returns events, which contain markets
                    # Extract markets from event
                    event_markets = event_data.get("markets", [])
                    if not event_markets:
                        # If no markets in event, try treating the event itself as a market
                        event_markets = [event_data]
                    
                    for market_data in event_markets:
                        market_id = market_data.get("id") or market_data.get("event_id")
                        if not market_id:
                            continue
                        
                        # Skip if already exists in incremental mode
                        if incremental and market_id in existing_market_ids:
                            skipped_count += 1
                            continue
                        try:
                            # Parse market from API response
                            market = self.gamma_client.parse_market(market_data)

                            # Get or create market in database
                            db_market = market_repo.get_or_create(market)

                            # Fetch and sync outcomes
                            outcomes_data = self.gamma_client.get_market_outcomes(market.id)

                            for outcome_data in outcomes_data:
                                outcome = self.gamma_client.parse_outcome(outcome_data, market.id)
                                outcome_repo.get_or_create(outcome)

                            synced_count += 1
                            logger.debug("market_synced", market_id=market.id, question=market.question)

                        except Exception as e:
                            logger.error(
                                "market_sync_failed",
                                market_id=market_id,
                                error=str(e),
                                exc_info=True,
                            )
                            continue

            logger.info(
                "market_discovery_completed",
                synced_count=synced_count,
                skipped_count=skipped_count,
                total=len(markets_data),
            )
            return synced_count

        except Exception as e:
            logger.error("market_discovery_failed", error=str(e), exc_info=True)
            raise

    def sync_market(self, market_id: str) -> bool:
        """Sync a specific market by ID.

        Args:
            market_id: Market ID to sync.

        Returns:
            True if market was synced successfully.
        """
        logger.info("market_sync_started", market_id=market_id)

        try:
            # Fetch market details
            market_data = self.gamma_client.get_market(market_id)
            market = self.gamma_client.parse_market(market_data)

            # Fetch outcomes
            outcomes_data = self.gamma_client.get_market_outcomes(market_id)

            with self.database.session() as session:
                market_repo = MarketRepository(session)
                outcome_repo = OutcomeRepository(session)

                # Update or create market
                db_market = market_repo.get(market.id)
                if db_market:
                    market_repo.update(market)
                else:
                    market_repo.create(market)

                # Sync outcomes
                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                    db_outcome = outcome_repo.get(outcome.id)
                    if not db_outcome:
                        outcome_repo.create(outcome)
                    else:
                        # Update price if changed
                        if db_outcome.price != outcome.price:
                            outcome_repo.update_price(outcome.id, outcome.price)

            logger.info("market_sync_completed", market_id=market_id)
            return True

        except Exception as e:
            logger.error("market_sync_failed", market_id=market_id, error=str(e), exc_info=True)
            return False

    def update_market_prices(self, market_id: str) -> bool:
        """Update outcome prices for a market.

        Args:
            market_id: Market ID.

        Returns:
            True if prices were updated successfully.
        """
        logger.debug("updating_market_prices", market_id=market_id)

        try:
            outcomes_data = self.gamma_client.get_market_outcomes(market_id)

            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)

                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                    outcome_repo.update_price(outcome.id, outcome.price)

            logger.debug("market_prices_updated", market_id=market_id)
            return True

        except Exception as e:
            logger.error("price_update_failed", market_id=market_id, error=str(e), exc_info=True)
            return False

    def close(self) -> None:
        """Close API client connections."""
        self.gamma_client.close()
