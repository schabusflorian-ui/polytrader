#!/usr/bin/env python3
"""
Phase 1: Live Data Collection with Quality Monitoring

This script:
1. Collects alternative data (news + social)
2. Applies quality filters in real-time
3. Generates quality-validated signals
4. Monitors and reports metrics

Run for 30-60 minutes to validate the quality system with real data.
"""

import asyncio
import time
from datetime import datetime, timedelta
from typing import Dict, Any

from sqlalchemy import text

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.intelligence.collector import IntelligenceCollector
from polytrader.data.storage.repositories import MarketRepository
from polytrader.data.alternative.alternative_data_service import AlternativeDataService
from polytrader.signals.polymarket.alternative_data_signals import AlternativeDataSignalGenerator

logger = get_logger(__name__)


class Phase1Monitor:
    """Monitor quality metrics during live data collection."""
    
    def __init__(self):
        self.settings = get_settings()
        self.database = get_database()
        self.collector = IntelligenceCollector(database=self.database)
        self.alt_data_service = AlternativeDataService(database=self.database)
        self.signal_generator = AlternativeDataSignalGenerator(database=self.database)
        
        self.start_time = datetime.utcnow()
        self.iteration = 0
        
    def print_banner(self, title: str):
        """Print formatted banner."""
        print(f"\n{'='*80}")
        print(f"  {title}")
        print(f"{'='*80}\n")
    
    def get_quality_stats(self) -> Dict[str, Any]:
        """Get quality statistics from the database."""
        with self.database.session() as session:
            # News quality distribution
            news_stats = session.execute(text("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN credibility_score >= 0.9 THEN 1 ELSE 0 END) as tier1,
                    SUM(CASE WHEN credibility_score >= 0.7 AND credibility_score < 0.9 THEN 1 ELSE 0 END) as tier2,
                    SUM(CASE WHEN credibility_score >= 0.5 AND credibility_score < 0.7 THEN 1 ELSE 0 END) as tier3,
                    SUM(CASE WHEN credibility_score < 0.5 THEN 1 ELSE 0 END) as tier4,
                    AVG(credibility_score) as avg_credibility,
                    COUNT(CASE WHEN collected_at > NOW() - INTERVAL '1 hour' THEN 1 END) as last_hour
                FROM news_events
            """)).fetchone()
            
            # Social quality distribution
            social_stats = session.execute(text("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN author_credibility_score >= 0.8 THEN 1 ELSE 0 END) as high_cred,
                    SUM(CASE WHEN author_credibility_score >= 0.5 AND author_credibility_score < 0.8 THEN 1 ELSE 0 END) as medium_cred,
                    SUM(CASE WHEN author_credibility_score >= 0.3 AND author_credibility_score < 0.5 THEN 1 ELSE 0 END) as low_cred,
                    SUM(CASE WHEN author_credibility_score < 0.3 THEN 1 ELSE 0 END) as very_low_cred,
                    AVG(author_credibility_score) as avg_credibility,
                    COUNT(CASE WHEN collected_at > NOW() - INTERVAL '1 hour' THEN 1 END) as last_hour,
                    SUM(CASE WHEN engagement_score >= 10 THEN 1 ELSE 0 END) as above_engagement_threshold
                FROM social_sentiment
            """)).fetchone()
            
            # Cross-validation potential
            cross_val_stats = session.execute(text("""
                SELECT 
                    m.id as market_id,
                    COUNT(DISTINCT ne.id) as news_count,
                    COUNT(DISTINCT ss.id) as social_count
                FROM markets m
                LEFT JOIN news_events ne ON ne.market_id = m.id AND ne.credibility_score >= 0.5
                LEFT JOIN social_sentiment ss ON ss.market_id = m.id 
                    AND ss.author_credibility_score >= 0.3 
                    AND ss.engagement_score >= 10
                WHERE m.status = 'open'
                GROUP BY m.id
                HAVING COUNT(DISTINCT ne.id) >= 2 AND COUNT(DISTINCT ss.id) >= 5
            """)).fetchall()
            
            return {
                'news': {
                    'total': news_stats.total if news_stats else 0,
                    'tier1': news_stats.tier1 if news_stats else 0,
                    'tier2': news_stats.tier2 if news_stats else 0,
                    'tier3': news_stats.tier3 if news_stats else 0,
                    'tier4': news_stats.tier4 if news_stats else 0,
                    'avg_credibility': float(news_stats.avg_credibility) if news_stats and news_stats.avg_credibility else 0.0,
                    'last_hour': news_stats.last_hour if news_stats else 0,
                },
                'social': {
                    'total': social_stats.total if social_stats else 0,
                    'high_cred': social_stats.high_cred if social_stats else 0,
                    'medium_cred': social_stats.medium_cred if social_stats else 0,
                    'low_cred': social_stats.low_cred if social_stats else 0,
                    'very_low_cred': social_stats.very_low_cred if social_stats else 0,
                    'avg_credibility': float(social_stats.avg_credibility) if social_stats and social_stats.avg_credibility else 0.0,
                    'last_hour': social_stats.last_hour if social_stats else 0,
                    'above_engagement_threshold': social_stats.above_engagement_threshold if social_stats else 0,
                },
                'cross_validated_markets': len(cross_val_stats),
            }
    
    def display_quality_report(self, stats: Dict[str, Any]):
        """Display formatted quality report."""
        self.print_banner(f"Quality Report - Iteration {self.iteration}")
        
        runtime = (datetime.utcnow() - self.start_time).total_seconds() / 60
        print(f"⏱️  Runtime: {runtime:.1f} minutes")
        print(f"🔄  Update: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}\n")
        
        # News Quality
        news = stats['news']
        print("📰 NEWS QUALITY DISTRIBUTION")
        print("-" * 80)
        if news['total'] > 0:
            print(f"   Total Articles: {news['total']} (Last hour: {news['last_hour']})")
            print(f"   Avg Credibility: {news['avg_credibility']:.3f}")
            print(f"   • Tier 1 (≥0.9): {news['tier1']:4d} ({news['tier1']/news['total']*100:5.1f}%) ✅ Reuters, Bloomberg")
            print(f"   • Tier 2 (≥0.7): {news['tier2']:4d} ({news['tier2']/news['total']*100:5.1f}%) ✅ NYTimes, Guardian")
            print(f"   • Tier 3 (≥0.5): {news['tier3']:4d} ({news['tier3']/news['total']*100:5.1f}%) ⚠️  MarketWatch")
            print(f"   • Tier 4 (<0.5): {news['tier4']:4d} ({news['tier4']/news['total']*100:5.1f}%) ❌ Filtered")
            
            qualified = news['tier1'] + news['tier2'] + news['tier3']
            print(f"\n   Qualified for signals: {qualified} ({qualified/news['total']*100:.1f}%)")
        else:
            print("   ⚠️  No news data collected yet")
        
        # Social Quality
        social = stats['social']
        print("\n💬 SOCIAL SENTIMENT QUALITY")
        print("-" * 80)
        if social['total'] > 0:
            print(f"   Total Posts: {social['total']} (Last hour: {social['last_hour']})")
            print(f"   Avg Credibility: {social['avg_credibility']:.3f}")
            print(f"   • High Cred (≥0.8):    {social['high_cred']:4d} ({social['high_cred']/social['total']*100:5.1f}%) ✅")
            print(f"   • Medium Cred (≥0.5):  {social['medium_cred']:4d} ({social['medium_cred']/social['total']*100:5.1f}%) ✅")
            print(f"   • Low Cred (≥0.3):     {social['low_cred']:4d} ({social['low_cred']/social['total']*100:5.1f}%) ⚠️")
            print(f"   • Very Low (<0.3):     {social['very_low_cred']:4d} ({social['very_low_cred']/social['total']*100:5.1f}%) ❌ Filtered")
            print(f"\n   Above engagement threshold (≥10): {social['above_engagement_threshold']} ({social['above_engagement_threshold']/social['total']*100:.1f}%)")
        else:
            print("   ⚠️  No social data collected yet")
        
        # Cross-Validation
        print("\n🔗 CROSS-VALIDATION STATUS")
        print("-" * 80)
        print(f"   Markets with validated data: {stats['cross_validated_markets']}")
        print(f"   (≥2 qualified news + ≥5 qualified social)")
        
        if stats['cross_validated_markets'] > 0:
            print(f"   ✅ Quality gates working - {stats['cross_validated_markets']} markets ready for signals")
        else:
            print("   ⏳ Collecting data... need more sources for cross-validation")
    
    async def collect_data_iteration(self) -> Dict[str, Any]:
        """Run one data collection iteration."""
        self.iteration += 1
        
        logger.info("starting_data_collection_iteration", iteration=self.iteration)
        
        try:
            # Run collection
            collection_stats = await self.collector.collect_all()
            
            logger.info(
                "collection_iteration_complete",
                iteration=self.iteration,
                stats=collection_stats
            )
            
            return collection_stats
        except Exception as e:
            logger.error(
                "collection_iteration_failed",
                iteration=self.iteration,
                error=str(e),
                exc_info=True
            )
            return {}
    
    async def run_phase1(self, duration_minutes: int = 60, update_interval_minutes: int = 2):
        """
        Run Phase 1 live data test.
        
        Args:
            duration_minutes: How long to run (default: 60 minutes)
            update_interval_minutes: How often to collect and report (default: 2 minutes)
        """
        self.print_banner("PHASE 1: LIVE DATA COLLECTION & QUALITY MONITORING")
        
        print(f"📊 Configuration:")
        print(f"   • Duration: {duration_minutes} minutes")
        print(f"   • Update Interval: {update_interval_minutes} minutes")
        print(f"   • Min News Credibility: {self.settings.alt_data_min_news_credibility}")
        print(f"   • Min Social Credibility: {self.settings.alt_data_min_social_credibility}")
        print(f"   • Min Engagement: {self.settings.alt_data_min_engagement}")
        print(f"   • Require Cross-Validation: {self.settings.alt_data_require_cross_validation}")
        print(f"\n🚀 Starting data collection...\n")
        
        end_time = datetime.utcnow() + timedelta(minutes=duration_minutes)
        
        while datetime.utcnow() < end_time:
            try:
                # Collect data
                collection_stats = await self.collect_data_iteration()
                
                # Get and display quality stats
                quality_stats = self.get_quality_stats()
                self.display_quality_report(quality_stats)
                
                # Calculate time remaining
                remaining = (end_time - datetime.utcnow()).total_seconds() / 60
                print(f"\n⏰ Time remaining: {remaining:.1f} minutes")
                print(f"💤 Next update in {update_interval_minutes} minutes...")
                
                # Wait for next iteration
                await asyncio.sleep(update_interval_minutes * 60)
                
            except KeyboardInterrupt:
                print("\n\n⚠️  Interrupted by user")
                break
            except Exception as e:
                logger.error("phase1_iteration_error", error=str(e), exc_info=True)
                print(f"\n❌ Error: {e}")
                print(f"Continuing in 30 seconds...")
                await asyncio.sleep(30)
        
        # Final report
        self.print_banner("PHASE 1 COMPLETE - FINAL REPORT")
        final_stats = self.get_quality_stats()
        self.display_quality_report(final_stats)
        
        total_runtime = (datetime.utcnow() - self.start_time).total_seconds() / 60
        print(f"\n✅ Phase 1 complete!")
        print(f"   Total runtime: {total_runtime:.1f} minutes")
        print(f"   Total iterations: {self.iteration}")
        print(f"\n📊 Ready for Phase 2: Paper Trading")
        print(f"   Run: python3 scripts/phase2_paper_trading.py")


async def main():
    """Main entry point."""
    monitor = Phase1Monitor()
    
    # Run for 60 minutes with 2-minute updates (30 iterations)
    # For testing, you can use shorter duration: duration_minutes=10, update_interval_minutes=1
    await monitor.run_phase1(
        duration_minutes=60,
        update_interval_minutes=2
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
