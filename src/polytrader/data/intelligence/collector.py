"""
Intelligence Collector - Continuous data collection for all markets.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.intelligence.models import WhaleActivity
from polytrader.data.polymarket import CLOBClient, GammaClient
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
    OutcomeRepository,
    get_database,
)

logger = get_logger(__name__)


class IntelligenceCollector:
    """Collects comprehensive data for all tracked markets."""

    def __init__(self, database: Optional[Database] = None):
        """Initialize intelligence collector.

        Args:
            database: Database instance (uses global if None).
        """
        self.settings = get_settings()
        self.database = database or get_database()
        self.gamma_client = GammaClient()
        self.clob_client = CLOBClient()

        # Track collection statistics
        self._stats = {
            "markets_collected": 0,
            "ohlcv_bars_collected": 0,
            "orderbook_snapshots_collected": 0,
            "orderbook_not_found": 0,
            "errors": 0,
            "last_collection": None,
        }

        logger.info("intelligence_collector_initialized")

    async def collect_all(self) -> dict[str, Any]:
        """Collect data for all markets based on tiered strategy.

        Returns:
            Dictionary with collection statistics.
        """
        logger.info("collecting_data_for_all_markets")

        stats = {
            "markets_collected": 0,
            "high_value": 0,
            "medium_value": 0,
            "low_value": 0,
            "errors": 0,
        }

        try:
            # Get all open markets - extract IDs and liquidity inside session
            # to avoid DetachedInstanceError when session closes
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                markets = market_repo.list_open(limit=10000)
                total_markets = len(markets)
                # Extract (id, liquidity) tuples inside session context
                # Filter out condition IDs (0x...) - only numeric IDs work with Gamma API
                market_data = [
                    (m.id, float(m.liquidity) if m.liquidity else 0.0)
                    for m in markets
                    if not str(m.id).startswith("0x")
                ]

            filtered_count = total_markets - len(market_data)
            if filtered_count > 0:
                logger.debug(
                    "filtered_condition_ids",
                    total=total_markets,
                    valid=len(market_data),
                    filtered=filtered_count,
                )

            # Categorize by liquidity tier (now using extracted data)
            high_value = []
            medium_value = []
            low_value = []

            for market_id, liquidity in market_data:
                if liquidity >= self.settings.high_value_market_threshold:
                    high_value.append(market_id)
                elif liquidity >= self.settings.medium_value_market_threshold:
                    medium_value.append(market_id)
                else:
                    low_value.append(market_id)

            # Collect data based on tier (simplified for now)
            # In production, this would respect collection intervals
            for market_id in high_value[:50]:  # Limit for performance
                await self._collect_market_data(market_id)
                stats["high_value"] += 1
                stats["markets_collected"] += 1

            for market_id in medium_value[:30]:
                await self._collect_market_data(market_id)
                stats["medium_value"] += 1
                stats["markets_collected"] += 1

            for market_id in low_value[:20]:
                await self._collect_market_data(market_id)
                stats["low_value"] += 1
                stats["markets_collected"] += 1

            self._stats["markets_collected"] += stats["markets_collected"]
            self._stats["last_collection"] = datetime.now(timezone.utc)

            logger.info(
                "collection_completed",
                total=stats["markets_collected"],
                high_value=stats["high_value"],
                medium_value=stats["medium_value"],
                low_value=stats["low_value"],
                orderbook_not_found=self._stats.get("orderbook_not_found", 0),
            )

        except Exception as e:
            logger.error("collection_failed", error=str(e), exc_info=True)
            stats["errors"] += 1
            self._stats["errors"] += 1

        return stats

    async def _collect_market_data(self, market_id: str) -> None:
        """Collect data for a specific market.

        Args:
            market_id: Market ID to collect data for.
        """
        try:
            # Collect latest outcome prices
            await self._collect_outcome_prices(market_id)

            # Collect orderbook snapshot
            await self._collect_orderbook(market_id)

            # Collect recent OHLCV data (last 24 hours)
            await self._collect_ohlcv(market_id)
            
            # Collect whale activity (if enabled)
            if self.settings.whale_tracking_enabled:
                await self._collect_whale_activity(market_id)

        except Exception as e:
            logger.warning(
                "market_collection_failed", market_id=market_id, error=str(e)
            )
            self._stats["errors"] += 1

    async def _collect_outcome_prices(self, market_id: str) -> None:
        """Collect latest outcome prices.

        Args:
            market_id: Market ID.
        """
        try:
            outcomes_data = self.gamma_client.get_market_outcomes(market_id)

            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)

                for outcome_data in outcomes_data:
                    outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                    # Use atomic upsert to avoid race conditions
                    outcome_repo.upsert(outcome)

        except Exception as e:
            logger.debug("outcome_price_collection_failed", market_id=market_id)
            raise

    async def _collect_orderbook(self, market_id: str) -> None:
        """Collect orderbook snapshot.

        Args:
            market_id: Market ID (DB or wire; resolved to DB id before write).
        """
        try:
            with self.database.session() as session:
                market_repo = MarketRepository(session)
                db_market_id = market_repo.resolve_to_db_market_id(market_id)
            if not db_market_id:
                return
            market_id = db_market_id
            # Get market outcomes with CLOB token IDs - extract data inside session
            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                outcomes = outcome_repo.get_by_market(market_id)
                if not outcomes:
                    return
                # Extract needed data inside session to avoid DetachedInstanceError
                primary_outcome_id = outcomes[0].id
                primary_clob_token_id = outcomes[0].clob_token_id

            # Need CLOB token ID for API call
            if not primary_clob_token_id:
                logger.debug("orderbook_no_clob_token", market_id=market_id)
                return

            try:
                # get_orderbook returns OrderbookSnapshot or None when no book (404)
                snapshot = self.clob_client.get_orderbook(
                    market_id=market_id,
                    outcome_id=primary_clob_token_id,
                )
                if snapshot is None:
                    self._stats["orderbook_not_found"] += 1
                    logger.debug(
                        "orderbook_not_found_skipped",
                        market_id=market_id,
                        token_id=primary_clob_token_id[:24] + "..." if primary_clob_token_id and len(str(primary_clob_token_id)) > 24 else primary_clob_token_id,
                    )
                    return

                # Update snapshot with DB outcome ID for storage (FK constraint)
                snapshot = snapshot.model_copy(update={"market_id": market_id, "outcome_id": primary_outcome_id})

                # Store if we have any orderbook data
                if snapshot.bids or snapshot.asks:
                    with self.database.session() as session:
                        orderbook_repo = OrderbookSnapshotRepository(session)
                        orderbook_repo.create(snapshot)
                        self._stats["orderbook_snapshots_collected"] += 1

            except Exception as e:
                logger.debug("orderbook_collection_skipped", market_id=market_id, error=str(e))

        except Exception as e:
            logger.debug("orderbook_collection_failed", market_id=market_id, error=str(e))
            raise

    async def _collect_ohlcv(self, market_id: str) -> None:
        """Collect recent OHLCV data.

        Args:
            market_id: Market ID.
        """
        try:
            # Get market outcomes - extract data inside session
            with self.database.session() as session:
                outcome_repo = OutcomeRepository(session)
                outcomes = outcome_repo.get_by_market(market_id)
                if not outcomes:
                    return
                # Extract needed data inside session to avoid DetachedInstanceError
                primary_outcome_id = outcomes[0].id

            # Fetch last 24 hours of hourly data
            end_time = int(datetime.now(timezone.utc).timestamp())
            start_time = int((datetime.now(timezone.utc) - timedelta(hours=24)).timestamp())

            try:
                ohlcv_data = self.gamma_client.get_ohlcv(
                    outcome_id=primary_outcome_id,
                    start_time=start_time,
                    end_time=end_time,
                    interval="1h",
                )

                # Store OHLCV bars
                with self.database.session() as session:
                    ohlcv_repo = OHLCVBarRepository(session)

                    for bar_data in ohlcv_data:
                        try:
                            bar = self.gamma_client.parse_ohlcv_bar(bar_data)
                            ohlcv_repo.upsert(bar)
                            self._stats["ohlcv_bars_collected"] += 1
                        except (ValueError, KeyError, TypeError) as e:
                            logger.debug(
                                "ohlcv_bar_parse_failed",
                                market_id=market_id,
                                error=str(e)
                            )
                            continue

            except Exception as e:
                logger.debug("ohlcv_collection_skipped", market_id=market_id)

        except Exception as e:
            logger.debug("ohlcv_collection_failed", market_id=market_id)
            raise
    
    async def _collect_whale_activity(self, market_id: str) -> Optional[WhaleActivity]:
        """Collect whale activity data for a market.
        
        Args:
            market_id: Market ID
            
        Returns:
            WhaleActivity data or None if no whale activity found
        """
        try:
            from sqlalchemy import text
            
            # Query whale positions for this market from snapshots (per-row schema from migration 026d)
            query = text("""
                SELECT
                    COUNT(DISTINCT wps.whale_address) as whale_count,
                    SUM(wps.position_value_usd) as total_volume,
                    AVG(wps.position_value_usd / NULLIF(tp.total_volume_traded, 0)) as avg_conviction
                FROM whale_position_snapshots wps
                JOIN trader_profiles tp ON tp.trader_id = wps.whale_address
                WHERE tp.trader_tier = 'whale'
                  AND wps.snapshot_timestamp > NOW() - INTERVAL '24 hours'
                  AND wps.position_value_usd > 1000
            """)
            
            async with self.database.async_session() as session:
                result = await session.execute(query)
                row = result.fetchone()

                if not row or row.whale_count == 0:
                    return None

                # Determine whale direction from flow
                # This is simplified - would need more sophisticated analysis
                flow_query = text("""
                    SELECT
                        SUM(CASE WHEN wps.unrealized_pnl > 0 THEN wps.position_value_usd ELSE 0 END) as buy_volume,
                        SUM(CASE WHEN wps.unrealized_pnl < 0 THEN wps.position_value_usd ELSE 0 END) as sell_volume
                    FROM whale_position_snapshots wps
                    JOIN trader_profiles tp ON tp.trader_id = wps.whale_address
                    WHERE tp.trader_tier = 'whale'
                      AND wps.snapshot_timestamp > NOW() - INTERVAL '24 hours'
                """)

                flow_result = await session.execute(flow_query)
                flow_row = flow_result.fetchone()
                
                buy_vol = float(flow_row.buy_volume or 0)
                sell_vol = float(flow_row.sell_volume or 0)
                net_flow = Decimal(str(buy_vol - sell_vol))
                
                # Determine direction
                whale_direction = None
                if buy_vol > sell_vol * 1.5:
                    whale_direction = "BUY"
                elif sell_vol > buy_vol * 1.5:
                    whale_direction = "SELL"
                elif abs(buy_vol - sell_vol) > 1000:
                    whale_direction = "MIXED"
                
                return WhaleActivity(
                    active_whale_count=int(row.whale_count),
                    total_whale_volume=Decimal(str(row.total_volume or 0)),
                    net_whale_flow_24h=net_flow,
                    whale_direction=whale_direction,
                    top_whale_conviction=float(row.avg_conviction or 0) if row.avg_conviction else None,
                    timestamp=datetime.now(timezone.utc)
                )
                
        except Exception as e:
            logger.debug("whale_activity_collection_failed", market_id=market_id, error=str(e))
            return None

    async def _collect_alternative_data(self, markets: list) -> dict:
        """
        Collect alternative data for markets.
        
        Callers must pass domain Market instances or materialized data; do not pass ORM from a closed session (M-043).

        Args:
            markets: List of Market objects (domain or materialized)
        
        Returns:
            Dictionary with collection statistics
        """
        stats = {
            "news_collected": 0,
            "sentiment_collected": 0,
            "cross_platform_collected": 0,
        }
        
        # Collect news if enabled
        if self.settings.enable_news_feeds:
            try:
                news_count = await self._collect_news_data(markets)
                stats["news_collected"] = news_count
            except Exception as e:
                logger.error("news_collection_failed", error=str(e))
        
        # Collect social sentiment if enabled
        if self.settings.enable_social_sentiment:
            try:
                sentiment_count = await self._collect_social_sentiment(markets)
                stats["sentiment_collected"] = sentiment_count
            except Exception as e:
                logger.error("sentiment_collection_failed", error=str(e))
        
        # Collect cross-platform data if enabled
        if self.settings.enable_cross_platform:
            try:
                cross_count = await self._collect_cross_platform_data(markets)
                stats["cross_platform_collected"] = cross_count
            except Exception as e:
                logger.error("cross_platform_collection_failed", error=str(e))
        
        return stats
    
    async def _collect_news_data(self, markets: list) -> int:
        """
        Collect news for high-value markets.
        
        Callers must pass domain Market instances or materialized data; do not pass ORM from a closed session (M-043).

        Args:
            markets: List of Market objects (domain or materialized)
        
        Returns:
            Number of news articles collected
        """
        from polytrader.data.alternative.news_collector import NewsCollector
        from polytrader.data.alternative.sentiment_engine import SentimentEngine
        from polytrader.data.alternative.market_matcher import MarketMatcher
        from polytrader.data.storage.repositories.news_repository import NewsRepository
        
        # Initialize collectors
        sentiment_engine = SentimentEngine(model_name=self.settings.sentiment_model)
        market_matcher = MarketMatcher(min_confidence=self.settings.sentiment_min_confidence)
        news_collector = NewsCollector(
            sentiment_engine=sentiment_engine,
            market_matcher=market_matcher,
            newsapi_key=self.settings.news_api_key,
        )
        
        # Collect news for high-value markets only
        high_value_markets = [m for m in markets if float(m.liquidity or 0) >= self.settings.high_value_market_threshold]
        
        count = 0
        for market in high_value_markets[:20]:  # Limit to top 20
            articles = await news_collector.collect_news_for_market(market, hours=24)
            
            # Store in database
            with self.database.session() as session:
                news_repo = NewsRepository(session)
                for article in articles:
                    try:
                        news_repo.create(
                            market_id=market.id,
                            title=article.title,
                            url=article.url,
                            source=article.source,
                            published_at=article.published_at,
                            description=article.description,
                            sentiment_score=article.sentiment.score if article.sentiment else None,
                            sentiment_label=article.sentiment.label if article.sentiment else None,
                            confidence=article.sentiment.confidence if article.sentiment else None,
                            is_breaking=article.is_breaking,
                            impact_score=article.impact_score,
                            author=article.author,
                            raw_content=article.raw_content,
                        )
                        count += 1
                    except Exception as e:
                        logger.debug("news_article_store_failed", error=str(e))
                        continue
                
                session.commit()
        
        await news_collector.close()
        logger.info("news_collection_completed", count=count)
        return count
    
    async def _collect_social_sentiment(self, markets: list) -> int:
        """
        Collect social sentiment for markets.
        
        Callers must pass domain Market instances or materialized data; do not pass ORM from a closed session (M-043).

        Args:
            markets: List of Market objects (domain or materialized)
        
        Returns:
            Number of sentiment records collected
        """
        from polytrader.data.alternative.reddit_collector import RedditCollector
        from polytrader.data.alternative.sentiment_engine import SentimentEngine
        from polytrader.data.alternative.market_matcher import MarketMatcher
        from polytrader.data.storage.repositories.social_sentiment_repository import SocialSentimentRepository
        
        # Initialize collectors
        sentiment_engine = SentimentEngine(model_name=self.settings.sentiment_model)
        market_matcher = MarketMatcher(min_confidence=self.settings.sentiment_min_confidence)
        reddit_collector = RedditCollector(
            client_id=self.settings.reddit_client_id,
            client_secret=self.settings.reddit_client_secret,
            sentiment_engine=sentiment_engine,
            market_matcher=market_matcher,
        )
        
        count = 0
        for subreddit in self.settings.reddit_subreddits:
            posts = reddit_collector.collect_posts(subreddit=subreddit, limit=100, time_filter="day")
            
            # Match posts to markets
            posts_with_markets = reddit_collector.match_posts_to_markets(posts, markets)
            
            # Store in database
            with self.database.session() as session:
                sentiment_repo = SocialSentimentRepository(session)
                for post in posts_with_markets:
                    if not post.matched_markets:
                        continue
                    
                    # Store for each matched market
                    for match in post.matched_markets:
                        try:
                            sentiment_repo.create(
                                source="reddit",
                                post_id=post.post_id,
                                timestamp=post.posted_at,
                                market_id=match.market_id,
                                subreddit=post.subreddit,
                                content=post.selftext,
                                title=post.title,
                                url=post.permalink,
                                sentiment_score=post.sentiment.score if post.sentiment else None,
                                sentiment_label=post.sentiment.label if post.sentiment else None,
                                confidence=post.sentiment.confidence if post.sentiment else None,
                                engagement_score=post.engagement_score,
                                comment_count=post.num_comments,
                                author=post.author,
                                author_karma=post.author_karma,
                                is_influential=post.is_influential,
                                has_rockets=post.has_rockets,
                                mentions_buy=post.mentions_buy,
                                mentions_sell=post.mentions_sell,
                                is_dd=post.is_dd,
                                is_yolo=post.is_yolo,
                            )
                            count += 1
                        except Exception as e:
                            logger.debug("sentiment_store_failed", error=str(e))
                            continue
                
                session.commit()
        
        logger.info("sentiment_collection_completed", count=count)
        return count
    
    async def _collect_cross_platform_data(self, markets: list) -> int:
        """
        Collect cross-platform market data.
        
        Callers must pass domain Market instances or materialized data; do not pass ORM from a closed session (M-043).

        Args:
            markets: List of Market objects (domain or materialized)
        
        Returns:
            Number of price records collected
        """
        from polytrader.data.alternative.kalshi_client import KalshiClient
        from polytrader.data.alternative.cross_platform_matcher import CrossPlatformMatcher
        
        # Initialize clients
        kalshi_client = KalshiClient()
        matcher = CrossPlatformMatcher(min_similarity=0.7)
        
        # Get Kalshi markets
        kalshi_markets = await kalshi_client.get_markets(status="open", limit=200)
        
        # Match to Polymarket markets
        matches = matcher.match_markets(markets, kalshi_markets, platform="kalshi")
        
        logger.info("cross_platform_markets_matched", count=len(matches))
        
        # For now, just return match count
        # In production, would store prices and detect arbitrage
        await kalshi_client.close()
        
        return len(matches)
    
    def get_stats(self) -> dict:
        """Get collection statistics.

        Returns:
            Dictionary with statistics.
        """
        return self._stats.copy()
