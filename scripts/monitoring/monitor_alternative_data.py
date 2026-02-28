#!/usr/bin/env python3
"""
Monitoring script for Alternative Data system.

Displays real-time metrics and statistics for news, sentiment,
and cross-platform data collection.
"""

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, text

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database

logger = get_logger(__name__)


class AlternativeDataMonitor:
    """Monitor alternative data collection."""
    
    def __init__(self):
        """Initialize monitor."""
        self.settings = get_settings()
        self.database = get_database()
    
    def get_news_metrics(self, hours: int = 24) -> dict:
        """Get news collection metrics."""
        try:
            with self.database.session() as session:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
                
                query = text("""
                    SELECT 
                        COUNT(*) as article_count,
                        COUNT(DISTINCT market_id) as markets_covered,
                        AVG(impact_score) as avg_impact,
                        SUM(CASE WHEN is_breaking THEN 1 ELSE 0 END) as breaking_count,
                        COUNT(DISTINCT source) as source_count,
                        MAX(collected_at) as latest_collection
                    FROM news_events
                    WHERE collected_at > :cutoff
                """)
                
                result = session.execute(query, {"cutoff": cutoff}).fetchone()
                
                return {
                    "article_count": int(result.article_count or 0),
                    "markets_covered": int(result.markets_covered or 0),
                    "avg_impact": float(result.avg_impact or 0),
                    "breaking_count": int(result.breaking_count or 0),
                    "source_count": int(result.source_count or 0),
                    "latest_collection": result.latest_collection,
                }
        except Exception as e:
            logger.error("news_metrics_failed", error=str(e))
            return {
                "article_count": 0,
                "markets_covered": 0,
                "avg_impact": 0,
                "breaking_count": 0,
                "source_count": 0,
                "latest_collection": None,
            }
    
    def get_sentiment_metrics(self, hours: int = 24) -> dict:
        """Get sentiment collection metrics."""
        try:
            with self.database.session() as session:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
                
                query = text("""
                    SELECT 
                        source,
                        COUNT(*) as post_count,
                        COUNT(DISTINCT market_id) as markets_covered,
                        AVG(sentiment_score) as avg_sentiment,
                        AVG(engagement_score) as avg_engagement,
                        SUM(CASE WHEN is_influential THEN 1 ELSE 0 END) as influential_count,
                        MAX(collected_at) as latest_collection
                    FROM social_sentiment
                    WHERE collected_at > :cutoff
                    GROUP BY source
                """)
                
                results = session.execute(query, {"cutoff": cutoff}).fetchall()
                
                return {
                    row.source: {
                        "post_count": int(row.post_count),
                        "markets_covered": int(row.markets_covered or 0),
                        "avg_sentiment": float(row.avg_sentiment or 0),
                        "avg_engagement": float(row.avg_engagement or 0),
                        "influential_count": int(row.influential_count or 0),
                        "latest_collection": row.latest_collection,
                    }
                    for row in results
                }
        except Exception as e:
            logger.error("sentiment_metrics_failed", error=str(e))
            return {}
    
    def get_cross_platform_metrics(self) -> dict:
        """Get cross-platform metrics."""
        try:
            with self.database.session() as session:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                
                query = text("""
                    SELECT 
                        cpm.platform,
                        COUNT(DISTINCT cpm.id) as matched_markets,
                        COUNT(cpp.id) as price_updates,
                        AVG(ABS(cpp.price_differential)) as avg_price_diff,
                        SUM(CASE WHEN ABS(cpp.price_differential) >= 0.05 THEN 1 ELSE 0 END) as arbitrage_opportunities,
                        MAX(cpp.timestamp) as latest_update
                    FROM cross_platform_markets cpm
                    LEFT JOIN cross_platform_prices cpp 
                        ON cpp.cross_platform_market_id = cpm.id
                        AND cpp.timestamp > :cutoff
                    GROUP BY cpm.platform
                """)
                
                results = session.execute(query, {"cutoff": cutoff}).fetchall()
                
                return {
                    row.platform: {
                        "matched_markets": int(row.matched_markets),
                        "price_updates": int(row.price_updates or 0),
                        "avg_price_diff": float(row.avg_price_diff or 0),
                        "arbitrage_opportunities": int(row.arbitrage_opportunities or 0),
                        "latest_update": row.latest_update,
                    }
                    for row in results
                }
        except Exception as e:
            logger.error("cross_platform_metrics_failed", error=str(e))
            return {}
    
    def get_trending_markets(self, limit: int = 10) -> list:
        """Get trending markets by mention count."""
        try:
            with self.database.session() as session:
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                
                query = text("""
                    SELECT 
                        m.question,
                        COUNT(DISTINCT ss.id) as mention_count,
                        AVG(ss.sentiment_score) as avg_sentiment,
                        SUM(ss.engagement_score) as total_engagement
                    FROM social_sentiment ss
                    JOIN markets m ON m.id = ss.market_id
                    WHERE ss.collected_at > :cutoff
                    GROUP BY m.id, m.question
                    HAVING COUNT(DISTINCT ss.id) >= 3
                    ORDER BY COUNT(DISTINCT ss.id) DESC
                    LIMIT :limit
                """)
                
                results = session.execute(query, {"cutoff": cutoff, "limit": limit}).fetchall()
                
                return [
                    {
                        "question": row.question,
                        "mention_count": int(row.mention_count),
                        "avg_sentiment": float(row.avg_sentiment or 0),
                        "total_engagement": float(row.total_engagement or 0),
                    }
                    for row in results
                ]
        except Exception as e:
            logger.error("trending_markets_failed", error=str(e))
            return []
    
    def display_dashboard(self):
        """Display monitoring dashboard."""
        print("\n" + "="*70)
        print("ALTERNATIVE DATA MONITORING DASHBOARD")
        print(f"Timestamp: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print("="*70)
        
        # Configuration status
        print("\n📊 Configuration Status:")
        print(f"  News Feeds: {'✓ Enabled' if self.settings.enable_news_feeds else '✗ Disabled'}")
        print(f"  Social Sentiment: {'✓ Enabled' if self.settings.enable_social_sentiment else '✗ Disabled'}")
        print(f"  Cross-Platform: {'✓ Enabled' if self.settings.enable_cross_platform else '✗ Disabled'}")
        
        # News metrics
        print("\n📰 News Collection (Last 24 Hours):")
        news_metrics = self.get_news_metrics(hours=24)
        print(f"  Articles Collected: {news_metrics['article_count']}")
        print(f"  Markets Covered: {news_metrics['markets_covered']}")
        print(f"  Breaking News: {news_metrics['breaking_count']}")
        print(f"  Avg Impact Score: {news_metrics['avg_impact']:.2f}")
        print(f"  Sources: {news_metrics['source_count']}")
        if news_metrics['latest_collection']:
            age = (datetime.now(timezone.utc) - news_metrics['latest_collection']).total_seconds() / 60
            print(f"  Latest Collection: {age:.0f} minutes ago")
        else:
            print(f"  Latest Collection: Never")
        
        # Sentiment metrics
        print("\n💬 Social Sentiment (Last 24 Hours):")
        sentiment_metrics = self.get_sentiment_metrics(hours=24)
        if sentiment_metrics:
            for source, metrics in sentiment_metrics.items():
                print(f"  {source.capitalize()}:")
                print(f"    Posts: {metrics['post_count']}")
                print(f"    Markets: {metrics['markets_covered']}")
                print(f"    Avg Sentiment: {metrics['avg_sentiment']:+.2f}")
                print(f"    Avg Engagement: {metrics['avg_engagement']:.2f}")
                print(f"    Influential: {metrics['influential_count']}")
                if metrics['latest_collection']:
                    age = (datetime.now(timezone.utc) - metrics['latest_collection']).total_seconds() / 60
                    print(f"    Latest: {age:.0f} minutes ago")
        else:
            print("  No data collected")
        
        # Cross-platform metrics
        print("\n🔄 Cross-Platform Data (Last 24 Hours):")
        cross_metrics = self.get_cross_platform_metrics()
        if cross_metrics:
            for platform, metrics in cross_metrics.items():
                print(f"  {platform.capitalize()}:")
                print(f"    Matched Markets: {metrics['matched_markets']}")
                print(f"    Price Updates: {metrics['price_updates']}")
                print(f"    Avg Price Diff: {metrics['avg_price_diff']:.2%}")
                print(f"    Arbitrage Opportunities: {metrics['arbitrage_opportunities']}")
                if metrics['latest_update']:
                    age = (datetime.now(timezone.utc) - metrics['latest_update']).total_seconds() / 60
                    print(f"    Latest: {age:.0f} minutes ago")
        else:
            print("  No data collected")
        
        # Trending markets
        print("\n🔥 Trending Markets (Last 24 Hours):")
        trending = self.get_trending_markets(limit=5)
        if trending:
            for i, market in enumerate(trending, 1):
                print(f"  {i}. {market['question'][:50]}...")
                print(f"     Mentions: {market['mention_count']} | "
                      f"Sentiment: {market['avg_sentiment']:+.2f} | "
                      f"Engagement: {market['total_engagement']:.0f}")
        else:
            print("  No trending markets")
        
        print("\n" + "="*70)
        print("\nRefresh: Run this script again to update metrics")
        print("Next Steps:")
        print("  - Check logs for errors")
        print("  - Verify API keys if collection is low")
        print("  - Adjust collection intervals in config")
        print("")


def main():
    """Run monitoring dashboard."""
    try:
        monitor = AlternativeDataMonitor()
        monitor.display_dashboard()
        return 0
    except Exception as e:
        print(f"\n❌ Monitoring failed: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit(main())
