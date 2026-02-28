#!/usr/bin/env python3
"""
Discover Historical Insider Trading Patterns.

This script identifies potential insider traders by analyzing:
1. Traders with abnormally high win rates on resolved markets
2. Category specialization (traders who only bet on specific topics)
3. Position timing relative to market resolution
4. Large position sizes relative to market liquidity

The goal is to characterize insider patterns to improve live detection.

Usage:
    python scripts/analysis/discover_historical_insiders.py
    python scripts/analysis/discover_historical_insiders.py --min-win-rate 0.75
    python scripts/analysis/discover_historical_insiders.py --output report.json
"""

import argparse
import asyncio
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import List, Dict, Optional

sys.path.insert(0, str(Path(__file__).parents[2]))

from sqlalchemy import text
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.analytics.factors.curated_whales import get_all_whale_addresses, KNOWN_WHALES

setup_logging()
logger = get_logger(__name__)


@dataclass
class InsiderCandidate:
    """Potential insider trader candidate."""
    
    address: str
    name: Optional[str]
    total_positions: int
    resolved_positions: int
    winning_positions: int
    win_rate: float
    total_pnl: float
    total_volume: float
    
    # Insider indicators
    category_concentration: float  # How concentrated bets are in one category
    primary_category: Optional[str]
    avg_position_size: float
    max_position_size: float
    
    # Suspicion score (0-1)
    suspicion_score: float
    suspicion_factors: List[str]


class HistoricalInsiderDiscovery:
    """Discover potential insider traders from historical data."""
    
    def __init__(
        self,
        min_win_rate: float = 0.65,
        min_positions: int = 5,
        min_volume: float = 1000,
    ):
        self.db = get_database()
        self.min_win_rate = min_win_rate
        self.min_positions = min_positions
        self.min_volume = min_volume
        
        self.candidates: List[InsiderCandidate] = []
    
    def get_whale_addresses_with_names(self) -> Dict[str, str]:
        """Get whale addresses mapped to their names."""
        addresses = {}
        for addr, info in KNOWN_WHALES.items():
            addresses[addr.lower()] = info.name
        return addresses
    
    async def analyze_trader(
        self,
        address: str,
        name: Optional[str] = None
    ) -> Optional[InsiderCandidate]:
        """
        Analyze a single trader for insider patterns.
        
        Returns InsiderCandidate if suspicious, None otherwise.
        """
        try:
            from polytrader.data.polymarket.data_client import DataClient
            
            client = DataClient()
            
            # Fetch positions
            positions = client.get_user_positions(
                user=address,
                limit=500,
                sort_by="CASHPNL",
                sort_direction="DESC"
            )
            
            if not positions or len(positions) < self.min_positions:
                return None
            
            # Calculate metrics
            total_pnl = Decimal("0")
            total_volume = Decimal("0")
            winning_count = 0
            resolved_count = 0
            category_counts = defaultdict(int)
            position_sizes = []
            
            for pos in positions:
                try:
                    bought = Decimal(str(pos.get("totalBought", 0) or 0))
                    sold = Decimal(str(pos.get("totalSold", 0) or 0))
                    cash_pnl = Decimal(str(pos.get("cashPnl", 0) or 0))
                    
                    volume = bought + sold
                    total_volume += volume
                    total_pnl += cash_pnl
                    position_sizes.append(float(volume))
                    
                    # Count wins/losses
                    if cash_pnl > 0:
                        winning_count += 1
                        resolved_count += 1
                    elif cash_pnl < 0:
                        resolved_count += 1
                    
                    # Track categories (from market question)
                    # The position data may include market info
                    market = pos.get("market", {})
                    if isinstance(market, dict):
                        category = market.get("category", "unknown")
                    else:
                        category = "unknown"
                    category_counts[category] += 1
                    
                except Exception as e:
                    continue
            
            if resolved_count < self.min_positions:
                return None
            
            if float(total_volume) < self.min_volume:
                return None
            
            # Calculate win rate
            win_rate = winning_count / resolved_count if resolved_count > 0 else 0
            
            if win_rate < self.min_win_rate:
                return None
            
            # Calculate category concentration
            total_category_positions = sum(category_counts.values())
            max_category_count = max(category_counts.values()) if category_counts else 0
            category_concentration = max_category_count / total_category_positions if total_category_positions > 0 else 0
            primary_category = max(category_counts, key=category_counts.get) if category_counts else None
            
            # Calculate position size metrics
            avg_position_size = sum(position_sizes) / len(position_sizes) if position_sizes else 0
            max_position_size = max(position_sizes) if position_sizes else 0
            
            # Calculate suspicion score
            suspicion_score, suspicion_factors = self.calculate_suspicion(
                win_rate=win_rate,
                category_concentration=category_concentration,
                avg_position_size=avg_position_size,
                total_pnl=float(total_pnl),
                total_positions=len(positions),
            )
            
            return InsiderCandidate(
                address=address,
                name=name,
                total_positions=len(positions),
                resolved_positions=resolved_count,
                winning_positions=winning_count,
                win_rate=win_rate,
                total_pnl=float(total_pnl),
                total_volume=float(total_volume),
                category_concentration=category_concentration,
                primary_category=primary_category,
                avg_position_size=avg_position_size,
                max_position_size=max_position_size,
                suspicion_score=suspicion_score,
                suspicion_factors=suspicion_factors,
            )
            
        except Exception as e:
            logger.error(f"Error analyzing {address[:10]}...: {e}")
            return None
    
    def calculate_suspicion(
        self,
        win_rate: float,
        category_concentration: float,
        avg_position_size: float,
        total_pnl: float,
        total_positions: int,
    ) -> tuple[float, List[str]]:
        """
        Calculate suspicion score based on multiple factors.
        
        Returns (score, list of factors that contributed).
        """
        score = 0.0
        factors = []
        
        # Factor 1: Win rate (0-0.3)
        # Normal win rate ~50-55%, suspicious if >65%
        if win_rate > 0.80:
            score += 0.3
            factors.append(f"Very high win rate ({win_rate:.1%})")
        elif win_rate > 0.70:
            score += 0.2
            factors.append(f"High win rate ({win_rate:.1%})")
        elif win_rate > 0.65:
            score += 0.1
            factors.append(f"Elevated win rate ({win_rate:.1%})")
        
        # Factor 2: Category concentration (0-0.25)
        # Insiders often specialize in one category they have info on
        if category_concentration > 0.8:
            score += 0.25
            factors.append(f"Highly concentrated in one category ({category_concentration:.1%})")
        elif category_concentration > 0.6:
            score += 0.15
            factors.append(f"Concentrated bets ({category_concentration:.1%})")
        
        # Factor 3: Position size (0-0.2)
        # Insiders often bet large when confident
        if avg_position_size > 10000:
            score += 0.2
            factors.append(f"Large average position size (${avg_position_size:,.0f})")
        elif avg_position_size > 5000:
            score += 0.1
            factors.append(f"Significant position sizes (${avg_position_size:,.0f})")
        
        # Factor 4: Profitability (0-0.15)
        # Sustained profitability is suspicious
        if total_pnl > 100000:
            score += 0.15
            factors.append(f"Very high total profit (${total_pnl:,.0f})")
        elif total_pnl > 50000:
            score += 0.1
            factors.append(f"High total profit (${total_pnl:,.0f})")
        elif total_pnl > 10000:
            score += 0.05
            factors.append(f"Profitable (${total_pnl:,.0f})")
        
        # Factor 5: Low position count but high win rate (0-0.1)
        # Having few bets but winning most is suspicious
        if total_positions < 20 and win_rate > 0.70:
            score += 0.1
            factors.append(f"Selective betting ({total_positions} positions)")
        
        return min(score, 1.0), factors
    
    async def discover_all(self, limit: Optional[int] = None) -> List[InsiderCandidate]:
        """
        Discover insider candidates from all known traders.
        """
        print("\n" + "=" * 70)
        print("HISTORICAL INSIDER DISCOVERY")
        print("=" * 70)
        print(f"Min win rate: {self.min_win_rate:.1%}")
        print(f"Min positions: {self.min_positions}")
        print(f"Min volume: ${self.min_volume:,.0f}")
        print("=" * 70)
        
        # Get whale addresses
        whale_map = self.get_whale_addresses_with_names()
        addresses = list(whale_map.keys())
        
        if limit:
            addresses = addresses[:limit]
        
        print(f"\nAnalyzing {len(addresses)} whale addresses...")
        
        candidates = []
        
        for i, address in enumerate(addresses, 1):
            name = whale_map.get(address)
            
            candidate = await self.analyze_trader(address, name)
            
            if candidate:
                candidates.append(candidate)
                print(f"  [{i}/{len(addresses)}] CANDIDATE: {name or address[:16]}... "
                      f"(WR: {candidate.win_rate:.1%}, Score: {candidate.suspicion_score:.2f})")
            else:
                if i % 20 == 0:
                    print(f"  [{i}/{len(addresses)}] Processed...")
            
            # Rate limiting
            await asyncio.sleep(0.5)
        
        # Sort by suspicion score
        candidates.sort(key=lambda c: c.suspicion_score, reverse=True)
        
        self.candidates = candidates
        return candidates
    
    def print_report(self):
        """Print summary report of discovered candidates."""
        
        print("\n" + "=" * 70)
        print("INSIDER CANDIDATE REPORT")
        print("=" * 70)
        
        if not self.candidates:
            print("No candidates found matching criteria.")
            return
        
        print(f"\nFound {len(self.candidates)} potential insider candidates:\n")
        
        for i, c in enumerate(self.candidates[:20], 1):  # Top 20
            print(f"{i}. {c.name or c.address[:20]}...")
            print(f"   Address: {c.address}")
            print(f"   Win Rate: {c.win_rate:.1%} ({c.winning_positions}/{c.resolved_positions})")
            print(f"   Total PnL: ${c.total_pnl:,.2f}")
            print(f"   Total Volume: ${c.total_volume:,.2f}")
            print(f"   Primary Category: {c.primary_category}")
            print(f"   Category Concentration: {c.category_concentration:.1%}")
            print(f"   Avg Position: ${c.avg_position_size:,.2f}")
            print(f"   SUSPICION SCORE: {c.suspicion_score:.2f}")
            print(f"   Factors: {', '.join(c.suspicion_factors)}")
            print()
        
        # Summary statistics
        print("-" * 70)
        print("SUMMARY STATISTICS")
        print("-" * 70)
        
        avg_win_rate = sum(c.win_rate for c in self.candidates) / len(self.candidates)
        avg_suspicion = sum(c.suspicion_score for c in self.candidates) / len(self.candidates)
        total_pnl = sum(c.total_pnl for c in self.candidates)
        
        high_suspicion = len([c for c in self.candidates if c.suspicion_score > 0.6])
        
        print(f"Average Win Rate: {avg_win_rate:.1%}")
        print(f"Average Suspicion Score: {avg_suspicion:.2f}")
        print(f"Total PnL of Candidates: ${total_pnl:,.2f}")
        print(f"High Suspicion (>0.6): {high_suspicion} traders")
        
        # Category breakdown
        print("\nCategory Specialization:")
        category_counts = defaultdict(int)
        for c in self.candidates:
            if c.primary_category:
                category_counts[c.primary_category] += 1
        
        for cat, count in sorted(category_counts.items(), key=lambda x: -x[1])[:10]:
            print(f"  {cat}: {count} traders")
        
        print("=" * 70)
    
    def save_report(self, output_path: str):
        """Save report to JSON file."""
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "criteria": {
                "min_win_rate": self.min_win_rate,
                "min_positions": self.min_positions,
                "min_volume": self.min_volume,
            },
            "candidates_count": len(self.candidates),
            "candidates": [asdict(c) for c in self.candidates],
        }
        
        with open(output_path, "w") as f:
            json.dump(report, f, indent=2)
        
        print(f"\nReport saved to: {output_path}")


async def main():
    parser = argparse.ArgumentParser(description="Discover historical insider patterns")
    parser.add_argument("--min-win-rate", type=float, default=0.65,
                        help="Minimum win rate to consider (default: 0.65)")
    parser.add_argument("--min-positions", type=int, default=5,
                        help="Minimum resolved positions (default: 5)")
    parser.add_argument("--min-volume", type=float, default=1000,
                        help="Minimum trading volume (default: 1000)")
    parser.add_argument("--limit", type=int, help="Limit number of addresses to analyze")
    parser.add_argument("--output", type=str, help="Output JSON file path")
    args = parser.parse_args()
    
    discovery = HistoricalInsiderDiscovery(
        min_win_rate=args.min_win_rate,
        min_positions=args.min_positions,
        min_volume=args.min_volume,
    )
    
    await discovery.discover_all(limit=args.limit)
    discovery.print_report()
    
    if args.output:
        discovery.save_report(args.output)


if __name__ == "__main__":
    asyncio.run(main())
