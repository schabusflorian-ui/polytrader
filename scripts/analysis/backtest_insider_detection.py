#!/usr/bin/env python3
"""
Backtest Insider Detection Patterns.

This script validates insider detection patterns against historical resolved markets
to measure accuracy and expected edge.

Approach:
1. Identify all resolved markets in database
2. For each market, find wallets that entered early with large positions
3. Classify those wallets retroactively as "insider" or "lucky"
4. Calculate hit rate and expected edge
5. Tune detection thresholds based on historical performance

Target Metrics:
- Detection accuracy: >80% of flagged wallets should be profitable
- Expected edge: >5% per trade after fees
- False positive rate: <20%

Usage:
    python scripts/analysis/backtest_insider_detection.py [--days 90] [--min-trade 5000]
"""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from polytrader.core.logging import get_logger
from polytrader.core.config import settings

logger = get_logger(__name__)


@dataclass
class InsiderCandidate:
    """A candidate insider wallet from historical data."""
    
    trader_address: str
    market_id: str
    market_question: str
    
    # Entry characteristics
    entry_timestamp: datetime
    entry_price: Decimal
    entry_size_usd: Decimal
    wallet_age_hours: Optional[Decimal]
    was_first_trade: bool
    
    # Market characteristics
    market_volume_at_entry: Optional[Decimal]
    market_liquidity_at_entry: Optional[Decimal]
    position_pct_of_liquidity: Optional[Decimal]
    
    # Resolution characteristics
    resolution_timestamp: datetime
    resolution_price: Decimal
    hours_before_resolution: Decimal
    
    # Outcome
    was_profitable: bool
    pnl_usd: Decimal
    return_pct: Decimal


@dataclass
class BacktestResult:
    """Results from insider detection backtest."""
    
    # Candidates
    total_candidates: int
    fresh_wallet_candidates: int
    large_bet_candidates: int
    early_entry_candidates: int
    
    # Accuracy
    profitable_count: int
    losing_count: int
    accuracy: float
    
    # Returns
    total_pnl: Decimal
    avg_pnl: Decimal
    avg_return_pct: float
    max_win: Decimal
    max_loss: Decimal
    
    # Edge estimation
    expected_edge: float
    sharpe_estimate: float
    
    # Thresholds tested
    trade_threshold: Decimal
    age_threshold_hours: int
    
    # Timing
    analysis_date: datetime


class InsiderBacktester:
    """
    Backtester for insider detection patterns.
    
    Analyzes historical data to validate detection accuracy.
    """
    
    def __init__(self, session: AsyncSession):
        """Initialize backtester.
        
        Args:
            session: Database session
        """
        self.session = session
        self.logger = logger
    
    async def run_backtest(
        self,
        lookback_days: int = 90,
        min_trade_usd: Decimal = Decimal("5000"),
        max_wallet_age_hours: int = 168,  # 7 days
        min_hours_before_resolution: int = 24,
        max_hours_before_resolution: int = 168,  # 7 days
    ) -> BacktestResult:
        """
        Run backtest of insider detection patterns.
        
        Args:
            lookback_days: Days of historical data to analyze
            min_trade_usd: Minimum trade size to consider
            max_wallet_age_hours: Maximum wallet age for "fresh" classification
            min_hours_before_resolution: Minimum hours before resolution
            max_hours_before_resolution: Maximum hours before resolution
            
        Returns:
            BacktestResult with accuracy metrics
        """
        self.logger.info(
            "starting_insider_backtest",
            lookback_days=lookback_days,
            min_trade_usd=float(min_trade_usd),
            max_wallet_age_hours=max_wallet_age_hours
        )
        
        # Step 1: Get resolved markets
        resolved_markets = await self._get_resolved_markets(lookback_days)
        self.logger.info(f"Found {len(resolved_markets)} resolved markets")
        
        # Step 2: Find insider candidates for each market
        candidates: List[InsiderCandidate] = []
        
        for market in resolved_markets:
            market_candidates = await self._find_insider_candidates(
                market_id=market["id"],
                resolution_timestamp=market["resolution_date"],
                winning_outcome=market["winning_outcome"],
                min_trade_usd=min_trade_usd,
                max_wallet_age_hours=max_wallet_age_hours,
                min_hours_before=min_hours_before_resolution,
                max_hours_before=max_hours_before_resolution
            )
            candidates.extend(market_candidates)
        
        self.logger.info(f"Found {len(candidates)} insider candidates")
        
        # Step 3: Calculate metrics
        result = self._calculate_metrics(
            candidates=candidates,
            trade_threshold=min_trade_usd,
            age_threshold=max_wallet_age_hours
        )
        
        # Step 4: Log results
        self._log_results(result)
        
        # Step 5: Save results to database
        await self._save_backtest_results(result, candidates)
        
        return result
    
    async def _get_resolved_markets(self, lookback_days: int) -> List[Dict]:
        """Get all resolved markets in the lookback period."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        query = text("""
            SELECT 
                m.id,
                m.question,
                m.category,
                m.resolution_date,
                m.volume_total,
                o.id as winning_outcome,
                o.name as winning_outcome_name
            FROM markets m
            JOIN outcomes o ON o.market_id = m.id AND o.is_winning = TRUE
            WHERE m.status = 'resolved'
              AND m.resolution_date >= :cutoff
              AND m.resolution_date <= NOW()
            ORDER BY m.resolution_date DESC
        """)
        
        result = await self.session.execute(query, {"cutoff": cutoff})
        
        markets = []
        for row in result.fetchall():
            markets.append({
                "id": row.id,
                "question": row.question,
                "category": row.category,
                "resolution_date": row.resolution_date,
                "volume_total": row.volume_total,
                "winning_outcome": row.winning_outcome,
                "winning_outcome_name": row.winning_outcome_name
            })
        
        return markets
    
    async def _find_insider_candidates(
        self,
        market_id: str,
        resolution_timestamp: datetime,
        winning_outcome: str,
        min_trade_usd: Decimal,
        max_wallet_age_hours: int,
        min_hours_before: int,
        max_hours_before: int
    ) -> List[InsiderCandidate]:
        """Find insider candidates for a specific market."""
        
        # Calculate time window
        min_entry_time = resolution_timestamp - timedelta(hours=max_hours_before)
        max_entry_time = resolution_timestamp - timedelta(hours=min_hours_before)
        
        # Query for large trades by fresh wallets in the time window
        query = text("""
            SELECT 
                wt.trader_address,
                wt.market_id,
                wt.outcome_id,
                wt.side,
                wt.size_usd,
                wt.price,
                wt.timestamp,
                wt.is_first_trade,
                wt.market_volume_24h,
                wt.market_liquidity,
                wt.position_pct_of_liquidity,
                tp.wallet_age_hours,
                tp.first_seen_timestamp,
                m.question
            FROM wallet_trades wt
            LEFT JOIN trader_profiles tp ON wt.trader_address = tp.trader_id
            JOIN markets m ON wt.market_id = m.id
            WHERE wt.market_id = :market_id
              AND wt.size_usd >= :min_trade
              AND wt.timestamp >= :min_time
              AND wt.timestamp <= :max_time
              AND wt.side = 'buy'
            ORDER BY wt.size_usd DESC
        """)
        
        candidates = []
        
        try:
            result = await self.session.execute(query, {
                "market_id": market_id,
                "min_trade": float(min_trade_usd),
                "min_time": min_entry_time,
                "max_time": max_entry_time
            })
            
            for row in result.fetchall():
                # Calculate if wallet was fresh at time of trade
                wallet_age = row.wallet_age_hours
                if wallet_age is None and row.first_seen_timestamp:
                    # Calculate age at time of trade
                    age_delta = row.timestamp - row.first_seen_timestamp
                    wallet_age = Decimal(str(age_delta.total_seconds() / 3600))
                
                was_fresh = wallet_age is not None and wallet_age <= max_wallet_age_hours
                
                # Check if trade was on winning outcome
                was_on_winner = row.outcome_id == winning_outcome
                
                # Calculate P&L
                entry_price = Decimal(str(row.price))
                resolution_price = Decimal("1.0") if was_on_winner else Decimal("0.0")
                position_size = Decimal(str(row.size_usd))
                
                # Simplified P&L: (resolution_price - entry_price) * shares
                # shares = position_size / entry_price
                if entry_price > 0:
                    shares = position_size / entry_price
                    pnl = (resolution_price - entry_price) * shares
                    return_pct = float((resolution_price - entry_price) / entry_price)
                else:
                    pnl = Decimal("0")
                    return_pct = 0.0
                
                hours_before = Decimal(str(
                    (resolution_timestamp - row.timestamp).total_seconds() / 3600
                ))
                
                candidates.append(InsiderCandidate(
                    trader_address=row.trader_address,
                    market_id=row.market_id,
                    market_question=row.question or "",
                    entry_timestamp=row.timestamp,
                    entry_price=entry_price,
                    entry_size_usd=position_size,
                    wallet_age_hours=wallet_age,
                    was_first_trade=row.is_first_trade or False,
                    market_volume_at_entry=Decimal(str(row.market_volume_24h or 0)),
                    market_liquidity_at_entry=Decimal(str(row.market_liquidity or 0)),
                    position_pct_of_liquidity=Decimal(str(row.position_pct_of_liquidity or 0)),
                    resolution_timestamp=resolution_timestamp,
                    resolution_price=resolution_price,
                    hours_before_resolution=hours_before,
                    was_profitable=pnl > 0,
                    pnl_usd=pnl,
                    return_pct=return_pct
                ))
                
        except Exception as e:
            self.logger.error(
                "find_insider_candidates_failed",
                market_id=market_id[:10] if market_id else "unknown",
                error=str(e)
            )
        
        return candidates
    
    def _calculate_metrics(
        self,
        candidates: List[InsiderCandidate],
        trade_threshold: Decimal,
        age_threshold: int
    ) -> BacktestResult:
        """Calculate backtest metrics from candidates."""
        
        if not candidates:
            return BacktestResult(
                total_candidates=0,
                fresh_wallet_candidates=0,
                large_bet_candidates=0,
                early_entry_candidates=0,
                profitable_count=0,
                losing_count=0,
                accuracy=0.0,
                total_pnl=Decimal("0"),
                avg_pnl=Decimal("0"),
                avg_return_pct=0.0,
                max_win=Decimal("0"),
                max_loss=Decimal("0"),
                expected_edge=0.0,
                sharpe_estimate=0.0,
                trade_threshold=trade_threshold,
                age_threshold_hours=age_threshold,
                analysis_date=datetime.now(timezone.utc)
            )
        
        # Count by category
        fresh_count = sum(1 for c in candidates if c.wallet_age_hours and c.wallet_age_hours < age_threshold)
        large_bet_count = sum(1 for c in candidates if c.entry_size_usd >= trade_threshold)
        early_count = sum(1 for c in candidates if c.hours_before_resolution >= 24)
        
        # Calculate accuracy
        profitable = [c for c in candidates if c.was_profitable]
        losing = [c for c in candidates if not c.was_profitable]
        
        accuracy = len(profitable) / len(candidates) if candidates else 0
        
        # Calculate returns
        total_pnl = sum(c.pnl_usd for c in candidates)
        avg_pnl = total_pnl / len(candidates) if candidates else Decimal("0")
        
        returns = [c.return_pct for c in candidates]
        avg_return = sum(returns) / len(returns) if returns else 0
        
        max_win = max(c.pnl_usd for c in candidates) if candidates else Decimal("0")
        max_loss = min(c.pnl_usd for c in candidates) if candidates else Decimal("0")
        
        # Calculate expected edge
        # edge = (win_rate * avg_win) - (loss_rate * avg_loss)
        avg_win_return = sum(c.return_pct for c in profitable) / len(profitable) if profitable else 0
        avg_loss_return = abs(sum(c.return_pct for c in losing) / len(losing)) if losing else 0
        
        win_rate = len(profitable) / len(candidates) if candidates else 0
        loss_rate = 1 - win_rate
        
        expected_edge = (win_rate * avg_win_return) - (loss_rate * avg_loss_return)
        
        # Estimate Sharpe (simplified)
        if returns:
            import statistics
            try:
                std_dev = statistics.stdev(returns) if len(returns) > 1 else 0.1
                sharpe = (avg_return / std_dev) if std_dev > 0 else 0
            except:
                sharpe = 0
        else:
            sharpe = 0
        
        return BacktestResult(
            total_candidates=len(candidates),
            fresh_wallet_candidates=fresh_count,
            large_bet_candidates=large_bet_count,
            early_entry_candidates=early_count,
            profitable_count=len(profitable),
            losing_count=len(losing),
            accuracy=accuracy,
            total_pnl=total_pnl,
            avg_pnl=avg_pnl,
            avg_return_pct=avg_return,
            max_win=max_win,
            max_loss=max_loss,
            expected_edge=expected_edge,
            sharpe_estimate=sharpe,
            trade_threshold=trade_threshold,
            age_threshold_hours=age_threshold,
            analysis_date=datetime.now(timezone.utc)
        )
    
    def _log_results(self, result: BacktestResult) -> None:
        """Log backtest results."""
        self.logger.info("=" * 60)
        self.logger.info("INSIDER DETECTION BACKTEST RESULTS")
        self.logger.info("=" * 60)
        
        self.logger.info(f"Total Candidates: {result.total_candidates}")
        self.logger.info(f"  - Fresh wallet: {result.fresh_wallet_candidates}")
        self.logger.info(f"  - Large bet (>=${result.trade_threshold}): {result.large_bet_candidates}")
        self.logger.info(f"  - Early entry (>24h before): {result.early_entry_candidates}")
        
        self.logger.info("")
        self.logger.info("ACCURACY:")
        self.logger.info(f"  - Profitable: {result.profitable_count}")
        self.logger.info(f"  - Losing: {result.losing_count}")
        self.logger.info(f"  - Accuracy: {result.accuracy:.1%}")
        target_accuracy = 0.80
        status = "PASS" if result.accuracy >= target_accuracy else "FAIL"
        self.logger.info(f"  - Target (80%): {status}")
        
        self.logger.info("")
        self.logger.info("RETURNS:")
        self.logger.info(f"  - Total P&L: ${result.total_pnl:,.2f}")
        self.logger.info(f"  - Avg P&L: ${result.avg_pnl:,.2f}")
        self.logger.info(f"  - Avg Return: {result.avg_return_pct:.1%}")
        self.logger.info(f"  - Max Win: ${result.max_win:,.2f}")
        self.logger.info(f"  - Max Loss: ${result.max_loss:,.2f}")
        
        self.logger.info("")
        self.logger.info("EDGE ESTIMATION:")
        self.logger.info(f"  - Expected Edge: {result.expected_edge:.2%}")
        self.logger.info(f"  - Sharpe Estimate: {result.sharpe_estimate:.2f}")
        target_edge = 0.05
        edge_status = "PASS" if result.expected_edge >= target_edge else "FAIL"
        self.logger.info(f"  - Target (5%): {edge_status}")
        
        self.logger.info("=" * 60)
    
    async def _save_backtest_results(
        self,
        result: BacktestResult,
        candidates: List[InsiderCandidate]
    ) -> None:
        """Save backtest results to database for tracking."""
        # This would save to a backtest_results table
        # For now, just log completion
        self.logger.info(
            "backtest_complete",
            candidates=result.total_candidates,
            accuracy=result.accuracy,
            expected_edge=result.expected_edge
        )
    
    async def analyze_threshold_sensitivity(
        self,
        lookback_days: int = 90
    ) -> Dict:
        """
        Analyze sensitivity of detection accuracy to different thresholds.
        
        Tests different combinations of:
        - Trade size thresholds ($1k, $5k, $10k, $25k)
        - Wallet age thresholds (24h, 72h, 168h)
        - Time before resolution (24h-72h, 24h-168h, 72h-168h)
        
        Returns:
            Dict with sensitivity analysis results
        """
        trade_thresholds = [Decimal("1000"), Decimal("5000"), Decimal("10000"), Decimal("25000")]
        age_thresholds = [24, 72, 168]
        time_windows = [(24, 72), (24, 168), (72, 168)]
        
        results = []
        
        for trade_thresh in trade_thresholds:
            for age_thresh in age_thresholds:
                for min_hours, max_hours in time_windows:
                    result = await self.run_backtest(
                        lookback_days=lookback_days,
                        min_trade_usd=trade_thresh,
                        max_wallet_age_hours=age_thresh,
                        min_hours_before_resolution=min_hours,
                        max_hours_before_resolution=max_hours
                    )
                    
                    results.append({
                        "trade_threshold": float(trade_thresh),
                        "age_threshold": age_thresh,
                        "time_window": f"{min_hours}h-{max_hours}h",
                        "candidates": result.total_candidates,
                        "accuracy": result.accuracy,
                        "expected_edge": result.expected_edge,
                        "sharpe": result.sharpe_estimate
                    })
        
        # Find optimal configuration
        best = max(results, key=lambda x: x["accuracy"] * x["expected_edge"])
        
        self.logger.info("")
        self.logger.info("OPTIMAL CONFIGURATION:")
        self.logger.info(f"  - Trade threshold: ${best['trade_threshold']:,.0f}")
        self.logger.info(f"  - Age threshold: {best['age_threshold']}h")
        self.logger.info(f"  - Time window: {best['time_window']}")
        self.logger.info(f"  - Accuracy: {best['accuracy']:.1%}")
        self.logger.info(f"  - Expected Edge: {best['expected_edge']:.2%}")
        
        return {
            "all_results": results,
            "optimal": best
        }


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Backtest insider detection patterns")
    parser.add_argument("--days", type=int, default=90, help="Days of history to analyze")
    parser.add_argument("--min-trade", type=float, default=5000, help="Minimum trade size in USD")
    parser.add_argument("--max-age", type=int, default=168, help="Maximum wallet age in hours")
    parser.add_argument("--sensitivity", action="store_true", help="Run sensitivity analysis")
    
    args = parser.parse_args()
    
    # Create database connection
    engine = create_async_engine(settings.database_url)
    async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with async_session() as session:
        backtester = InsiderBacktester(session)
        
        if args.sensitivity:
            # Run sensitivity analysis
            await backtester.analyze_threshold_sensitivity(lookback_days=args.days)
        else:
            # Run single backtest
            await backtester.run_backtest(
                lookback_days=args.days,
                min_trade_usd=Decimal(str(args.min_trade)),
                max_wallet_age_hours=args.max_age
            )
    
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
