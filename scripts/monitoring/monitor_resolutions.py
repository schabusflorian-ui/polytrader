#!/usr/bin/env python3
"""
Resolution Monitoring Script for Agent 01.

Continuously monitors for newly resolved markets and updates
the resolution database and category priors.

Usage:
    python3 scripts/monitor_resolutions.py --interval 3600
"""

import sys
import time
import argparse
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.repositories.resolution_repository import ResolutionRepository
from polytrader.ml.category_priors import CategoryPriorCalculator
from polytrader.data.ingestion.gamma import GammaAPI

setup_logging()
logger = get_logger(__name__)


class ResolutionMonitor:
    """Monitor and track market resolutions."""
    
    def __init__(self, check_interval: int = 3600):
        """Initialize resolution monitor.
        
        Args:
            check_interval: Seconds between checks (default 1 hour).
        """
        self.check_interval = check_interval
        self.database = get_database()
        self.resolution_repo = ResolutionRepository(self.database)
        self.prior_calculator = CategoryPriorCalculator(self.database)
        self.gamma_api = GammaAPI()
        
        self.last_check_time = datetime.now(timezone.utc)
        self.total_resolutions_tracked = 0
    
    def check_for_new_resolutions(self) -> int:
        """Check for newly resolved markets.
        
        Returns:
            Number of new resolutions found.
        """
        logger.info("checking_for_new_resolutions", last_check=self.last_check_time)
        
        try:
            # Fetch closed markets from Gamma API
            closed_markets = self.gamma_api.get_markets(
                closed=True,
                limit=100,  # Check last 100 closed markets
            )
            
            new_resolutions = 0
            
            for market_data in closed_markets:
                market_id = market_data.get("condition_id") or market_data.get("id")
                
                if not market_id:
                    continue
                
                # Check if we've already tracked this resolution
                with self.database.session() as session:
                    from polytrader.data.storage.models import MarketModel
                    
                    market = session.query(MarketModel).filter(
                        MarketModel.id == market_id
                    ).first()
                    
                    if not market:
                        continue
                    
                    # Skip if already resolved
                    if market.resolved_outcome_id:
                        continue
                    
                    # Check if market has resolution data
                    winning_outcome_id = None
                    
                    # Look for winning outcome in market data
                    outcomes = market_data.get("outcomes", [])
                    for outcome_data in outcomes:
                        # Polymarket uses "resolved" field or checks if price = 1
                        if outcome_data.get("resolved") or outcome_data.get("price") == 1.0:
                            winning_outcome_id = outcome_data.get("id")
                            break
                    
                    if winning_outcome_id:
                        # Track the resolution
                        resolution_date = market_data.get("end_date_iso")
                        if resolution_date:
                            resolution_date = datetime.fromisoformat(resolution_date.replace("Z", "+00:00"))
                        else:
                            resolution_date = datetime.now(timezone.utc)
                        
                        success = self.resolution_repo.track_resolution(
                            market_id=market_id,
                            outcome_id=winning_outcome_id,
                            resolution_date=resolution_date,
                        )
                        
                        if success:
                            new_resolutions += 1
                            self.total_resolutions_tracked += 1
                            
                            logger.info(
                                "tracked_new_resolution",
                                market_id=market_id,
                                outcome_id=winning_outcome_id,
                                category=market.category,
                            )
            
            self.last_check_time = datetime.now(timezone.utc)
            
            logger.info(
                "resolution_check_complete",
                new_resolutions=new_resolutions,
                total_tracked=self.total_resolutions_tracked,
            )
            
            return new_resolutions
            
        except Exception as e:
            logger.error(
                "resolution_check_failed",
                error=str(e),
                exc_info=True,
            )
            return 0
    
    def update_category_priors(self) -> None:
        """Recalculate category priors after new resolutions."""
        try:
            # Clear prior cache to force recalculation
            self.prior_calculator.clear_cache()
            
            # Get all categories with resolutions
            priors = self.prior_calculator.get_all_priors(min_resolutions=10)
            
            logger.info(
                "updated_category_priors",
                categories=len(priors),
                priors={cat: f"{prior.prior_probability:.3f}" for cat, prior in priors.items()},
            )
            
        except Exception as e:
            logger.error(
                "prior_update_failed",
                error=str(e),
                exc_info=True,
            )
    
    def log_resolution_accuracy(self) -> None:
        """Log how accurate our probability estimates were for recent resolutions.
        
        This compares our strategy's probability estimates (if available)
        to actual outcomes for learning purposes.
        """
        try:
            # Get recent resolutions (last 24 hours)
            recent = self.resolution_repo.get_recent_resolutions(hours=24)
            
            if not recent:
                return
            
            # TODO: Compare strategy predictions to actual outcomes
            # This requires storing strategy predictions when signals are generated
            # For now, just log the resolutions
            
            logger.info(
                "recent_resolutions_summary",
                count=len(recent),
                categories=[m.category for m in recent[:5]],
            )
            
        except Exception as e:
            logger.error(
                "accuracy_logging_failed",
                error=str(e),
                exc_info=True,
            )
    
    def run(self) -> None:
        """Run the resolution monitor continuously."""
        print("\n" + "=" * 70)
        print("RESOLUTION MONITOR - Agent 01")
        print("=" * 70)
        print(f"\nCheck interval: {self.check_interval}s ({self.check_interval // 60} minutes)")
        print("\nMonitoring for newly resolved markets...")
        print("Press Ctrl+C to stop\n")
        print("=" * 70 + "\n")
        
        try:
            while True:
                timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                print(f"[{timestamp}] Checking for new resolutions...")
                
                # Check for new resolutions
                new_count = self.check_for_new_resolutions()
                
                if new_count > 0:
                    print(f"  ✅ Found {new_count} new resolution(s)")
                    
                    # Update category priors
                    print(f"  🔄 Updating category priors...")
                    self.update_category_priors()
                    
                    # Log accuracy
                    self.log_resolution_accuracy()
                else:
                    print(f"  ℹ️  No new resolutions")
                
                # Print statistics
                total_resolutions = self.resolution_repo.get_resolution_count()
                print(f"  📊 Total resolutions in database: {total_resolutions}")
                print(f"  📈 Resolutions tracked this session: {self.total_resolutions_tracked}")
                
                # Sleep until next check
                print(f"\n  💤 Sleeping {self.check_interval}s until next check...\n")
                time.sleep(self.check_interval)
                
        except KeyboardInterrupt:
            print("\n\n" + "=" * 70)
            print("RESOLUTION MONITOR STOPPED")
            print("=" * 70)
            print(f"\nTotal resolutions tracked: {self.total_resolutions_tracked}")
            print()


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Monitor and track market resolutions for Agent 01"
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=3600,
        help="Check interval in seconds (default: 3600 = 1 hour)",
    )
    
    args = parser.parse_args()
    
    monitor = ResolutionMonitor(check_interval=args.interval)
    monitor.run()


if __name__ == "__main__":
    main()
