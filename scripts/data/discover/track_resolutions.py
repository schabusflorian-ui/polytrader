#!/usr/bin/env python3
"""
Resolution tracker for Agent 01 (Value Hunter).

Monitors markets and records resolutions for probability calibration.
Run daily to build historical resolution database.

Usage:
    python scripts/track_resolutions.py
    
    # Check status
    python scripts/track_resolutions.py --status
"""

import argparse
import sys
from datetime import datetime, timezone

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import MarketStatus
from polytrader.data.polymarket import GammaClient
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database

logger = get_logger(__name__)


def check_resolutions():
    """Check for newly resolved markets and update database."""
    db = get_database()
    gamma_client = GammaClient()
    
    newly_resolved = []
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        # Get all markets that might be resolved
        all_markets = market_repo.list_open(limit=10000)
        
        logger.info("checking_resolutions", total_markets=len(all_markets))
        
        for market in all_markets:
            # Skip if already marked as resolved
            if market.resolved_outcome_id:
                continue
            
            # Check with Gamma API for resolution
            try:
                market_data = gamma_client.get_market(market.id)
                
                # Check if market is now resolved
                if market_data and market_data.status == MarketStatus.RESOLVED:
                    if market_data.resolved_outcome_id:
                        # Update market with resolution
                        market.status = MarketStatus.RESOLVED
                        market.resolved_outcome_id = market_data.resolved_outcome_id
                        market.resolution_date = datetime.now(timezone.utc)
                        
                        market_repo.update(market)
                        
                        # Mark winning outcome
                        winning_outcome = outcome_repo.get(market_data.resolved_outcome_id)
                        if winning_outcome:
                            winning_outcome.is_winning = True
                            outcome_repo.update(winning_outcome)
                        
                        newly_resolved.append({
                            "market_id": market.id,
                            "question": market.question,
                            "category": market.category,
                            "resolved_outcome": market_data.resolved_outcome_id,
                        })
                        
                        logger.info(
                            "market_resolved",
                            market_id=market.id,
                            question=market.question[:60],
                            category=market.category,
                        )
            
            except Exception as e:
                logger.warning(
                    "resolution_check_failed",
                    market_id=market.id,
                    error=str(e),
                )
                continue
        
        session.commit()
    
    return newly_resolved


def show_status():
    """Show resolution statistics."""
    db = get_database()
    
    with db.session() as session:
        market_repo = MarketRepository(session)
        
        all_markets = market_repo.list_open(limit=10000)
        
        resolved_count = sum(1 for m in all_markets if m.resolved_outcome_id)
        by_category = {}
        
        for market in all_markets:
            if market.resolved_outcome_id:
                cat = market.category or "Unknown"
                by_category[cat] = by_category.get(cat, 0) + 1
        
        print("=" * 70)
        print("RESOLUTION DATABASE STATUS")
        print("=" * 70)
        print(f"Total Markets: {len(all_markets)}")
        print(f"Resolved Markets: {resolved_count}")
        print(f"Unresolved Markets: {len(all_markets) - resolved_count}")
        print()
        
        # Agent 01 requirements
        print("Agent 01 Requirements:")
        print(f"  Minimum (basic calibration): 100 resolved markets")
        print(f"  Ideal (robust calibration): 500 resolved markets")
        print()
        
        if resolved_count >= 500:
            print(f"✅ Status: IDEAL ({resolved_count}/500) - Full value strategies enabled!")
        elif resolved_count >= 100:
            print(
                f"✅ Status: SUFFICIENT ({resolved_count}/100) - Basic value strategies enabled"
            )
        elif resolved_count > 0:
            print(
                f"⚠️  Status: INSUFFICIENT ({resolved_count}/100) - Need {100 - resolved_count} more"
            )
        else:
            print("❌ Status: NONE - Cannot calibrate probabilities yet")
        
        print("=" * 70)
        
        if by_category:
            print("\nResolved Markets by Category:")
            for cat, count in sorted(by_category.items(), key=lambda x: x[1], reverse=True):
                print(f"  {cat}: {count} markets")
            print("=" * 70)
        
        # Estimate timeline
        if resolved_count < 100:
            # Assume ~30 markets resolve per month (rough estimate)
            months_needed = max(1, (100 - resolved_count) / 30)
            print(f"\nEstimated Timeline to 100 resolutions: ~{months_needed:.1f} months")
        
        if resolved_count < 500:
            months_needed = max(1, (500 - resolved_count) / 30)
            print(f"Estimated Timeline to 500 resolutions: ~{months_needed:.1f} months")
        
        print("=" * 70)


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Track market resolutions for probability calibration"
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show resolution statistics without checking for new resolutions",
    )
    
    args = parser.parse_args()
    
    if args.status:
        show_status()
        return 0
    
    # Check for new resolutions
    print("Checking for newly resolved markets...")
    newly_resolved = check_resolutions()
    
    if newly_resolved:
        print(f"\n✅ Found {len(newly_resolved)} newly resolved markets:")
        for market in newly_resolved:
            print(f"  - {market['market_id']}: {market['question'][:60]}...")
            print(f"    Category: {market['category']}")
            print(f"    Resolved Outcome: {market['resolved_outcome']}")
        print()
    else:
        print("No newly resolved markets found.")
    
    # Show current status
    print()
    show_status()
    
    return 0


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        logger.error("resolution_tracker_error", error=str(e))
        sys.exit(1)
