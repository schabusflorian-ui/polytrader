#!/usr/bin/env python3
"""
Calculate daily trader performance metrics.

Computes win rates, P&L, rankings, and composite scores for all tracked traders.
"""

import argparse
import os
import sys
import uuid
from datetime import datetime, date, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

# Add project root and src to path
_project_root = Path(__file__).resolve().parent.parent.parent
_src = _project_root / "src"
sys.path.insert(0, str(_project_root))
sys.path.insert(0, str(_src))

from sqlalchemy import create_engine, text
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def _get_engine():
    """Use DATABASE_URL from env if set (app DB); else SQLite at project root."""
    url = os.environ.get("DATABASE_URL")
    if url:
        return create_engine(url)
    db_path = _project_root / "polytrader.db"
    return create_engine(f"sqlite:///{db_path}")


def _is_postgres(engine) -> bool:
    return "postgresql" in (engine.url.drivername or "")


def calculate_composite_score(
    win_rate: float,
    total_pnl: float,
    sharpe_ratio: Optional[float],
    consistency_score: Optional[float],
    roi: Optional[float],
) -> float:
    """Calculate composite performance score (0-1).
    
    Weights:
    - Win rate: 25%
    - P&L (normalized): 20%
    - Sharpe ratio: 20%
    - Consistency: 20%
    - ROI: 15%
    
    Args:
        win_rate: Win rate (0-1)
        total_pnl: Total profit/loss
        sharpe_ratio: Sharpe ratio (can be None)
        consistency_score: Consistency score (0-1, can be None)
        roi: Return on investment (can be None)
        
    Returns:
        Composite score (0-1)
    """
    score = 0.0
    
    # Win rate component (0-25 points)
    score += win_rate * 0.25
    
    # P&L component (0-20 points) - normalized with sigmoid
    # Positive PnL up to $10k gets full points
    pnl_normalized = min(1.0, max(0.0, (total_pnl / 10000) + 0.5))
    score += pnl_normalized * 0.20
    
    # Sharpe ratio component (0-20 points)
    if sharpe_ratio is not None:
        sharpe_normalized = min(1.0, max(0.0, sharpe_ratio / 3.0))  # Sharpe of 3+ is excellent
        score += sharpe_normalized * 0.20
    
    # Consistency component (0-20 points)
    if consistency_score is not None:
        score += consistency_score * 0.20
    
    # ROI component (0-15 points)
    if roi is not None:
        roi_normalized = min(1.0, max(0.0, (roi / 100) + 0.5))  # 50% ROI gets full points
        score += roi_normalized * 0.15
    
    return min(1.0, max(0.0, score))


def calculate_trader_performance(
    recorded_date: Optional[date] = None,
    min_trades: int = 5,
    dry_run: bool = False,
) -> dict:
    """Calculate daily trader performance snapshots.
    
    Args:
        recorded_date: Date for performance snapshot (defaults to today)
        min_trades: Minimum trades required to include trader
        dry_run: If True, don't write to database
        
    Returns:
        Dictionary with calculation statistics
    """
    recorded_date = recorded_date or date.today()
    
    engine = _get_engine()
    use_postgres = _is_postgres(engine)
    
    stats = {
        "recorded_date": recorded_date.isoformat(),
        "traders_processed": 0,
        "traders_ranked": 0,
        "rising_stars": 0,
    }
    
    logger.info(f"Calculating trader performance for {recorded_date}")
    
    with engine.connect() as conn:
        # Get all traders with sufficient activity
        result = conn.execute(
            text("""
                SELECT 
                    trader_id,
                    total_trades,
                    profitable_trades,
                    losing_trades,
                    win_rate,
                    total_pnl,
                    realized_pnl,
                    total_volume_traded,
                    trader_tier
                FROM trader_profiles
                WHERE total_trades >= :min_trades
                ORDER BY total_pnl DESC
            """),
            {"min_trades": min_trades}
        )
        
        traders = result.fetchall()
        
        if not traders:
            logger.warning(f"No traders found with >= {min_trades} trades")
            return stats
        
        logger.info(f"Processing {len(traders)} traders")
        
        # Calculate performance metrics for each trader
        performance_records = []
        
        for trader in traders:
            trader_id = trader[0]
            total_trades = trader[1] or 0
            profitable_trades = trader[2] or 0
            losing_trades = trader[3] or 0
            win_rate = float(trader[4] or 0)
            total_pnl = float(trader[5] or 0)
            realized_pnl = float(trader[6] or 0)
            total_volume = float(trader[7] or 0)
            trader_tier = trader[8]
            
            # Calculate ROI
            roi = (realized_pnl / total_volume * 100) if total_volume > 0 else 0
            
            # Calculate Sharpe ratio (simplified - would need trade-level data for accurate calculation)
            # For now, use a proxy based on win rate and volatility estimate
            if total_trades >= 10:
                avg_pnl_per_trade = total_pnl / total_trades
                # Estimate volatility from win rate (higher win rate = lower volatility)
                estimated_vol = 1000 * (1 - win_rate)  # Rough estimate
                sharpe_ratio = (avg_pnl_per_trade / estimated_vol) if estimated_vol > 0 else 0
            else:
                sharpe_ratio = None
            
            # Calculate consistency score (based on win rate and number of trades)
            if total_trades >= 20:
                consistency_score = win_rate * min(1.0, total_trades / 50)
            else:
                consistency_score = None
            
            # Calculate composite score
            composite_score = calculate_composite_score(
                win_rate=win_rate,
                total_pnl=total_pnl,
                sharpe_ratio=sharpe_ratio,
                consistency_score=consistency_score,
                roi=roi,
            )
            
            performance_records.append({
                "trader_id": trader_id,
                "total_pnl": total_pnl,
                "win_rate": win_rate,
                "total_trades": total_trades,
                "total_volume": total_volume,
                "sharpe_ratio": sharpe_ratio,
                "consistency_score": consistency_score,
                "roi": roi,
                "composite_score": composite_score,
            })
            
            stats["traders_processed"] += 1
        
        # Rank traders by different metrics
        # Sort by each metric and assign ranks
        
        # P&L rank
        sorted_by_pnl = sorted(performance_records, key=lambda x: x["total_pnl"], reverse=True)
        for rank, record in enumerate(sorted_by_pnl, 1):
            record["pnl_rank"] = rank
        
        # Win rate rank
        sorted_by_winrate = sorted(performance_records, key=lambda x: x["win_rate"], reverse=True)
        for rank, record in enumerate(sorted_by_winrate, 1):
            record["winrate_rank"] = rank
        
        # ROI rank
        sorted_by_roi = sorted(performance_records, key=lambda x: x["roi"], reverse=True)
        for rank, record in enumerate(sorted_by_roi, 1):
            record["roi_rank"] = rank
        
        # Sharpe rank (only for those with sharpe_ratio)
        records_with_sharpe = [r for r in performance_records if r["sharpe_ratio"] is not None]
        sorted_by_sharpe = sorted(records_with_sharpe, key=lambda x: x["sharpe_ratio"], reverse=True)
        for rank, record in enumerate(sorted_by_sharpe, 1):
            record["sharpe_rank"] = rank
        
        # Consistency rank (only for those with consistency_score)
        records_with_consistency = [r for r in performance_records if r["consistency_score"] is not None]
        sorted_by_consistency = sorted(records_with_consistency, key=lambda x: x["consistency_score"], reverse=True)
        for rank, record in enumerate(sorted_by_consistency, 1):
            record["consistency_rank"] = rank
        
        # Volume rank
        sorted_by_volume = sorted(performance_records, key=lambda x: x["total_volume"], reverse=True)
        for rank, record in enumerate(sorted_by_volume, 1):
            record["volume_rank"] = rank
        
        # Composite rank
        sorted_by_composite = sorted(performance_records, key=lambda x: x["composite_score"], reverse=True)
        for rank, record in enumerate(sorted_by_composite, 1):
            record["composite_rank"] = rank
        
        # Get previous day's performance to calculate changes
        prev_date = date.fromordinal(recorded_date.toordinal() - 1)
        
        for record in performance_records:
            # Get previous performance
            prev_result = conn.execute(
                text("""
                    SELECT 
                        total_pnl,
                        win_rate,
                        composite_rank
                    FROM trader_performance_history
                    WHERE trader_address = :trader_id
                      AND recorded_date = :prev_date
                """),
                {"trader_id": record["trader_id"], "prev_date": prev_date}
            )
            prev_row = prev_result.fetchone()
            
            if prev_row:
                prev_pnl = float(prev_row[0])
                prev_winrate = float(prev_row[1])
                prev_rank = prev_row[2]
                
                record["pnl_change"] = record["total_pnl"] - prev_pnl
                record["winrate_change"] = record["win_rate"] - prev_winrate
                record["rank_change"] = prev_rank - record["composite_rank"]  # Positive = moved up
                
                if record["rank_change"] > 0:
                    stats["rising_stars"] += 1
            else:
                record["pnl_change"] = None
                record["winrate_change"] = None
                record["rank_change"] = None
        
        # Store performance snapshots
        if not dry_run:
            with engine.begin() as write_conn:
                for record in performance_records:
                    snapshot_id = str(uuid.uuid4())
                    params = {
                            "id": snapshot_id,
                            "recorded_date": recorded_date,
                            "trader_address": record["trader_id"],
                            "total_pnl": record["total_pnl"],
                            "win_rate": record["win_rate"],
                            "total_trades": record["total_trades"],
                            "total_volume": record["total_volume"],
                            "sharpe_ratio": record.get("sharpe_ratio"),
                            "consistency_score": record.get("consistency_score"),
                            "roi": record["roi"],
                            "composite_score": record["composite_score"],
                            "pnl_rank": record.get("pnl_rank"),
                            "winrate_rank": record.get("winrate_rank"),
                            "roi_rank": record.get("roi_rank"),
                            "sharpe_rank": record.get("sharpe_rank"),
                            "consistency_rank": record.get("consistency_rank"),
                            "volume_rank": record.get("volume_rank"),
                            "composite_rank": record["composite_rank"],
                            "pnl_change": record.get("pnl_change"),
                            "winrate_change": record.get("winrate_change"),
                            "rank_change": record.get("rank_change"),
                            "created_at": datetime.now(timezone.utc),
                    }
                    if use_postgres:
                        write_conn.execute(
                            text("""
                                INSERT INTO trader_performance_history
                                (id, recorded_date, trader_address,
                                 total_pnl, win_rate, total_trades, total_volume,
                                 sharpe_ratio, consistency_score, roi, composite_score,
                                 pnl_rank, winrate_rank, roi_rank, sharpe_rank,
                                 consistency_rank, volume_rank, composite_rank,
                                 pnl_change, winrate_change, rank_change, created_at)
                                VALUES
                                (:id, :recorded_date, :trader_address,
                                 :total_pnl, :win_rate, :total_trades, :total_volume,
                                 :sharpe_ratio, :consistency_score, :roi, :composite_score,
                                 :pnl_rank, :winrate_rank, :roi_rank, :sharpe_rank,
                                 :consistency_rank, :volume_rank, :composite_rank,
                                 :pnl_change, :winrate_change, :rank_change, :created_at)
                                ON CONFLICT (recorded_date, trader_address) DO UPDATE SET
                                    total_pnl = EXCLUDED.total_pnl,
                                    win_rate = EXCLUDED.win_rate,
                                    total_trades = EXCLUDED.total_trades,
                                    total_volume = EXCLUDED.total_volume,
                                    composite_score = EXCLUDED.composite_score,
                                    composite_rank = EXCLUDED.composite_rank,
                                    rank_change = EXCLUDED.rank_change,
                                    created_at = EXCLUDED.created_at
                            """),
                            params,
                        )
                    else:
                        write_conn.execute(
                            text("""
                                INSERT OR REPLACE INTO trader_performance_history
                                (id, recorded_date, trader_address,
                                 total_pnl, win_rate, total_trades, total_volume,
                                 sharpe_ratio, consistency_score, roi, composite_score,
                                 pnl_rank, winrate_rank, roi_rank, sharpe_rank,
                                 consistency_rank, volume_rank, composite_rank,
                                 pnl_change, winrate_change, rank_change, created_at)
                                VALUES
                                (:id, :recorded_date, :trader_address,
                                 :total_pnl, :win_rate, :total_trades, :total_volume,
                                 :sharpe_ratio, :consistency_score, :roi, :composite_score,
                                 :pnl_rank, :winrate_rank, :roi_rank, :sharpe_rank,
                                 :consistency_rank, :volume_rank, :composite_rank,
                                 :pnl_change, :winrate_change, :rank_change, :created_at)
                            """),
                            params,
                        )
                    stats["traders_ranked"] += 1
    
    engine.dispose()
    return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Calculate trader performance metrics")
    parser.add_argument(
        "--date",
        type=str,
        help="Date for performance snapshot (YYYY-MM-DD, defaults to today)",
    )
    parser.add_argument(
        "--min-trades",
        type=int,
        default=5,
        help="Minimum trades required to include trader (default: 5)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run - don't write to database",
    )
    
    args = parser.parse_args()
    
    # Parse date if provided
    if args.date:
        recorded_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    else:
        recorded_date = None
    
    logger.info("Starting trader performance calculation")
    logger.info(f"Dry run: {args.dry_run}")
    
    # Calculate performance
    stats = calculate_trader_performance(
        recorded_date=recorded_date,
        min_trades=args.min_trades,
        dry_run=args.dry_run,
    )
    
    # Print summary
    print("\n" + "="*70)
    print("TRADER PERFORMANCE CALCULATION SUMMARY")
    print("="*70)
    print(f"Date: {stats.get('recorded_date', 'N/A')}")
    print(f"Traders processed: {stats.get('traders_processed', 0)}")
    print(f"Traders ranked: {stats.get('traders_ranked', 0)}")
    print(f"Rising stars (rank improved): {stats.get('rising_stars', 0)}")
    print("="*70)
    
    sys.exit(0)


if __name__ == "__main__":
    main()
