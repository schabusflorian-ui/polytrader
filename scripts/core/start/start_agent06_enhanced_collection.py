#!/usr/bin/env python3
"""
Start Agent 6 Enhanced Collection

Starts real-time orderbook collection using RTDS (ultra-low latency)
with WebSocket fallback for Agent 6 market making strategies.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus
from polytrader.data.hybrid_data_feed import HybridDataFeed
from polytrader.data.storage import MarketRepository, get_database
from polytrader.revenue.liquidity_rewards import LiquidityRewardTracker
from polytrader.revenue.maker_rebates import MakerRebateTracker

logger = get_logger(__name__)


async def get_high_liquidity_markets(
    database,
    min_liquidity: Decimal,
    limit: int = 50,
) -> list[Market]:
    """Get high-liquidity markets for market making."""
    with database.session() as session:
        from polytrader.data.storage.models import MarketModel
        from sqlalchemy import desc
        
        # Query markets directly with liquidity filter
        markets = (
            session.query(MarketModel)
            .filter(MarketModel.status == "open")
            .filter(MarketModel.liquidity >= float(min_liquidity))
            .order_by(desc(MarketModel.liquidity))
            .limit(limit)
            .all()
        )

        # Convert to Pydantic models
        pydantic_markets = []
        for m in markets:
            try:
                market = Market(
                    id=m.id,
                    slug=m.slug,
                    question=m.question,
                    description=m.description,
                    category=m.category,
                    status=MarketStatus(m.status),
                    volume_total=Decimal(str(m.volume_total)) if m.volume_total else Decimal("0"),
                    volume_24h=Decimal(str(m.volume_24h)) if m.volume_24h else Decimal("0"),
                    liquidity=Decimal(str(m.liquidity)) if m.liquidity else Decimal("0"),
                    start_date=m.start_date,
                    end_date=m.end_date,
                    resolution_date=m.resolution_date,
                    resolved_outcome_id=m.resolved_outcome_id,
                    created_at=m.created_at,
                    updated_at=m.updated_at,
                )
                pydantic_markets.append(market)
            except Exception as e:
                logger.warning("market_conversion_failed", market_id=m.id, error=str(e))
                continue
        
        return pydantic_markets


async def start_enhanced_collection():
    """Start enhanced orderbook collection with RTDS."""
    logger.info("start_enhanced_collection_initiated")

    print("\n" + "=" * 80)
    print("AGENT 6 ENHANCED COLLECTION - STARTING")
    print("=" * 80)
    print(f"Date: {datetime.now(timezone.utc).isoformat()}")
    print("\nEnhancements:")
    print("  ✅ RTDS (Ultra-low latency < 10ms)")
    print("  ✅ WebSocket fallback (Reliability)")
    print("  ✅ Maker rebate tracking")
    print("  ✅ Liquidity reward optimization")

    # Initialize components
    database = get_database()
    data_feed = HybridDataFeed(
        use_rtds=True,
        validate_with_websocket=True,
        rtds_timeout_ms=50.0,
    )

    rebate_tracker = MakerRebateTracker(aggressiveness_factor=Decimal("0.8"))
    reward_tracker = LiquidityRewardTracker()

    try:
        # Initialize data feed
        print("\n📡 Initializing data feeds...")
        await data_feed.initialize()

        # Get markets to subscribe to
        print("\n🔍 Finding high-liquidity markets...")
        markets = await get_high_liquidity_markets(
            database,
            min_liquidity=Decimal("5000"),  # Lowered from 50000 to 5000
            limit=50,
        )

        if not markets:
            print("⚠️  No high-liquidity markets found.")
            print("   Please ensure markets are loaded in the database.")
            return

        print(f"✅ Found {len(markets)} markets to monitor")

        # Classify markets by rebate tier
        tier_counts = {"tier_1": 0, "tier_2": 0, "tier_3": 0}
        for market in markets:
            tier = rebate_tracker.classify_market_tier(market)
            tier_counts[tier] += 1

        print("\n💰 Market classification (rebate tiers):")
        print(f"   Tier 1 (5 bps): {tier_counts['tier_1']} markets")
        print(f"   Tier 2 (3 bps): {tier_counts['tier_2']} markets")
        print(f"   Tier 3 (1 bp):  {tier_counts['tier_3']} markets")

        # Subscribe to orderbooks
        print("\n📊 Subscribing to orderbook updates...")
        subscribed_count = 0

        for market in markets[:10]:  # Start with top 10 for testing
            for outcome in market.outcomes:
                await data_feed.subscribe_orderbook(market.id, outcome.id)
                subscribed_count += 1

        print(f"✅ Subscribed to {subscribed_count} orderbook streams")

        # Display statistics periodically
        print("\n" + "=" * 80)
        print("COLLECTION ACTIVE")
        print("=" * 80)
        print("Press Ctrl+C to stop\n")

        while True:
            await asyncio.sleep(30)  # Update every 30 seconds

            # Get feed statistics
            stats = data_feed.get_stats()

            print(f"\n[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Stats:")
            print(f"   RTDS: {'✅ Active' if stats['rtds_enabled'] else '❌ Disabled'}")

            if stats["rtds_enabled"]:
                print(f"   RTDS success rate: {stats['rtds_success_rate']:.1%}")
                print(f"   RTDS latency: {stats.get('rtds_latency_ms', 0):.1f}ms")
                print(f"   WebSocket fallbacks: {stats['websocket_fallback_count']}")

            rebate_stats = rebate_tracker.get_stats()
            print(f"   Total rebates earned: ${rebate_stats['total_rebates_earned']}")

            reward_stats = reward_tracker.get_stats()
            print(f"   Total rewards earned: ${reward_stats['total_rewards_earned']}")

    except KeyboardInterrupt:
        print("\n\n🛑 Stopping collection...")
        logger.info("enhanced_collection_stopped_by_user")

    except Exception as e:
        print(f"\n❌ Error during collection: {e}")
        logger.error("enhanced_collection_error", error=str(e), exc_info=True)

    finally:
        # Cleanup
        print("\n🧹 Cleaning up...")
        await data_feed.close()

        # Final statistics
        print("\n" + "=" * 80)
        print("FINAL STATISTICS")
        print("=" * 80)

        stats = data_feed.get_stats()
        print(f"\nData Feed:")
        print(f"   RTDS success rate: {stats.get('rtds_success_rate', 0):.1%}")
        print(f"   Total RTDS successes: {stats.get('rtds_success_count', 0)}")
        print(f"   Total fallbacks: {stats.get('websocket_fallback_count', 0)}")

        rebate_stats = rebate_tracker.get_stats()
        print(f"\nRebates:")
        print(f"   Total earned: ${rebate_stats['total_rebates_earned']}")
        print(f"   Markets traded: {rebate_stats['markets_traded']}")

        reward_stats = reward_tracker.get_stats()
        print(f"\nRewards:")
        print(f"   Total earned: ${reward_stats['total_rewards_earned']}")
        print(f"   Active programs: {reward_stats['active_programs']}")

        print("\n✅ Collection stopped gracefully")
        logger.info("enhanced_collection_completed")


if __name__ == "__main__":
    try:
        asyncio.run(start_enhanced_collection())
    except KeyboardInterrupt:
        print("\n🛑 Interrupted")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        logger.error("enhanced_collection_fatal", error=str(e), exc_info=True)
        exit(1)
