"""
Performance tracking system for real betting results.

"Show me your historical win rate. If you're not profitable after 1000 bets,
something's wrong." - Professional Gamblers

Tracks actual betting performance to verify that theoretical edge translates
to real profits.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PerformanceTracker:
    """Track real betting performance metrics.
    
    Professional gamblers don't care about theory - they care about results.
    This tracks the metrics that matter for real money.
    """

    def __init__(self):
        """Initialize performance tracker."""
        self.bet_history = []
        self.starting_bankroll = None

    def record_bet_result(
        self,
        bet_id: str,
        market_id: str,
        bet_size: float,
        bet_price: float,
        outcome: bool,
        profit_loss: float,
        category: Optional[str] = None,
        timestamp: Optional[datetime] = None
    ) -> dict:
        """Record result of a completed bet.
        
        Args:
            bet_id: Unique bet identifier.
            market_id: Market identifier.
            bet_size: Size of bet in dollars.
            bet_price: Probability/price of bet.
            outcome: True if won, False if lost.
            profit_loss: P&L in dollars (positive = profit).
            category: Market category (optional).
            timestamp: When bet resolved.
            
        Returns:
            Dictionary with bet record.
        """
        record = {
            'bet_id': bet_id,
            'market_id': market_id,
            'bet_size': bet_size,
            'bet_price': bet_price,
            'outcome': outcome,
            'profit_loss': profit_loss,
            'category': category,
            'timestamp': timestamp or datetime.now(timezone.utc),
            'won': outcome,
            'lost': not outcome
        }
        
        self.bet_history.append(record)
        
        logger.info(
            "bet_result_recorded",
            bet_id=bet_id[:16],
            outcome='WIN' if outcome else 'LOSS',
            pnl=profit_loss
        )
        
        return record

    def calculate_win_rate(
        self,
        category: Optional[str] = None
    ) -> Optional[float]:
        """Calculate win rate (percentage of bets won).
        
        Win Rate = (Wins / Total Bets) * 100
        
        Typical break-even: 52-53% (due to fees)
        Good win rate: > 55%
        Excellent win rate: > 60%
        
        Args:
            category: Filter by category (optional).
            
        Returns:
            Win rate as percentage (0-100).
        """
        if not self.bet_history:
            return None
        
        # Filter by category if specified
        if category:
            bets = [b for b in self.bet_history if b.get('category') == category]
        else:
            bets = self.bet_history
        
        if not bets:
            return None
        
        wins = sum(1 for bet in bets if bet['won'])
        win_rate = (wins / len(bets)) * 100
        
        logger.debug(
            "win_rate_calculated",
            win_rate=win_rate,
            wins=wins,
            total=len(bets),
            category=category
        )
        
        return win_rate

    def calculate_profit_factor(self) -> Optional[float]:
        """Calculate profit factor (gross profit / gross loss).
        
        Profit Factor = Total Winnings / Total Losses
        
        Interpretation:
        - PF > 2.0: Excellent (winners 2x bigger than losers)
        - PF > 1.5: Good
        - PF > 1.0: Profitable
        - PF < 1.0: Losing money
        
        Returns:
            Profit factor.
        """
        if not self.bet_history:
            return None
        
        gross_profit = sum(bet['profit_loss'] for bet in self.bet_history if bet['profit_loss'] > 0)
        gross_loss = abs(sum(bet['profit_loss'] for bet in self.bet_history if bet['profit_loss'] < 0))
        
        if gross_loss == 0:
            return float('inf') if gross_profit > 0 else None
        
        profit_factor = gross_profit / gross_loss
        
        logger.info(
            "profit_factor_calculated",
            profit_factor=profit_factor,
            gross_profit=gross_profit,
            gross_loss=gross_loss
        )
        
        return profit_factor

    def calculate_actual_roi(self) -> Optional[float]:
        """Calculate actual return on investment.
        
        ROI = (Total P&L / Total Risked) * 100
        
        This is what actually matters - are you making money?
        
        Returns:
            ROI as percentage.
        """
        if not self.bet_history:
            return None
        
        total_pnl = sum(bet['profit_loss'] for bet in self.bet_history)
        total_risked = sum(bet['bet_size'] for bet in self.bet_history)
        
        if total_risked == 0:
            return None
        
        roi = (total_pnl / total_risked) * 100
        
        logger.info(
            "actual_roi_calculated",
            roi=roi,
            total_pnl=total_pnl,
            total_risked=total_risked
        )
        
        return roi

    def calculate_average_winner_size(self) -> Optional[float]:
        """Calculate average size of winning bets.
        
        Returns:
            Average winner size in dollars.
        """
        winners = [bet['profit_loss'] for bet in self.bet_history if bet['won']]
        
        if not winners:
            return None
        
        avg_winner = sum(winners) / len(winners)
        
        logger.debug("average_winner_calculated", avg_winner=avg_winner)
        
        return avg_winner

    def calculate_average_loser_size(self) -> Optional[float]:
        """Calculate average size of losing bets.
        
        Returns:
            Average loser size in dollars (positive number).
        """
        losers = [abs(bet['profit_loss']) for bet in self.bet_history if bet['lost']]
        
        if not losers:
            return None
        
        avg_loser = sum(losers) / len(losers)
        
        logger.debug("average_loser_calculated", avg_loser=avg_loser)
        
        return avg_loser

    def calculate_win_rate_by_probability_bucket(
        self,
        n_buckets: int = 10
    ) -> dict:
        """Calculate win rate by probability bucket (calibration check).
        
        Shows if your probability estimates are calibrated.
        
        Example: If you bet on 60-70% probabilities, you should win ~65% of those.
        
        Args:
            n_buckets: Number of probability buckets.
            
        Returns:
            Dictionary mapping bucket to win rate.
        """
        if not self.bet_history:
            return {}
        
        # Create buckets
        bucket_size = 1.0 / n_buckets
        buckets = {}
        
        for i in range(n_buckets):
            bucket_min = i * bucket_size
            bucket_max = (i + 1) * bucket_size
            bucket_key = f"{bucket_min:.1f}-{bucket_max:.1f}"
            
            # Find bets in this bucket
            bets_in_bucket = [
                bet for bet in self.bet_history
                if bucket_min <= bet['bet_price'] < bucket_max or
                (bucket_max == 1.0 and bet['bet_price'] == 1.0)
            ]
            
            if bets_in_bucket:
                wins = sum(1 for bet in bets_in_bucket if bet['won'])
                win_rate = (wins / len(bets_in_bucket)) * 100
                
                buckets[bucket_key] = {
                    'n_bets': len(bets_in_bucket),
                    'win_rate': win_rate,
                    'expected_win_rate': (bucket_min + bucket_max) / 2 * 100
                }
        
        logger.debug("win_rate_by_bucket_calculated", n_buckets_with_data=len(buckets))
        
        return buckets

    def calculate_win_rate_by_category(self) -> dict:
        """Calculate win rate for each market category.
        
        Shows which categories you have edge in.
        
        Returns:
            Dictionary mapping category to win rate.
        """
        if not self.bet_history:
            return {}
        
        categories = {}
        
        for bet in self.bet_history:
            category = bet.get('category', 'Unknown')
            
            if category not in categories:
                categories[category] = {'wins': 0, 'total': 0}
            
            categories[category]['total'] += 1
            if bet['won']:
                categories[category]['wins'] += 1
        
        # Calculate win rates
        for category, data in categories.items():
            data['win_rate'] = (data['wins'] / data['total']) * 100 if data['total'] > 0 else 0
        
        logger.debug("win_rate_by_category_calculated", n_categories=len(categories))
        
        return categories

    def calculate_rolling_performance(
        self,
        window_size: int = 100
    ) -> list[dict]:
        """Calculate rolling performance metrics.
        
        Shows if performance is improving or degrading over time.
        
        Args:
            window_size: Rolling window size.
            
        Returns:
            List of rolling performance metrics.
        """
        if len(self.bet_history) < window_size:
            return []
        
        rolling_stats = []
        
        for i in range(window_size, len(self.bet_history) + 1):
            window = self.bet_history[i - window_size:i]
            
            wins = sum(1 for bet in window if bet['won'])
            win_rate = (wins / len(window)) * 100
            
            pnl = sum(bet['profit_loss'] for bet in window)
            risked = sum(bet['bet_size'] for bet in window)
            roi = (pnl / risked) * 100 if risked > 0 else 0
            
            rolling_stats.append({
                'bet_number': i,
                'rolling_win_rate': win_rate,
                'rolling_roi': roi,
                'rolling_pnl': pnl
            })
        
        logger.debug("rolling_performance_calculated", n_windows=len(rolling_stats))
        
        return rolling_stats

    def get_performance_summary(self) -> dict:
        """Get comprehensive performance summary.
        
        This is what professional gamblers look at to evaluate performance.
        
        Returns:
            Dictionary with all performance metrics.
        """
        if not self.bet_history:
            return {
                'has_data': False,
                'message': 'No bets completed yet'
            }
        
        summary = {
            'has_data': True,
            'n_bets': len(self.bet_history),
            'win_rate': self.calculate_win_rate(),
            'profit_factor': self.calculate_profit_factor(),
            'actual_roi': self.calculate_actual_roi(),
            'average_winner': self.calculate_average_winner_size(),
            'average_loser': self.calculate_average_loser_size(),
        }
        
        # Total P&L
        summary['total_pnl'] = sum(bet['profit_loss'] for bet in self.bet_history)
        summary['total_risked'] = sum(bet['bet_size'] for bet in self.bet_history)
        
        # Win/loss counts
        summary['wins'] = sum(1 for bet in self.bet_history if bet['won'])
        summary['losses'] = sum(1 for bet in self.bet_history if bet['lost'])
        
        # Performance assessment
        if summary['n_bets'] >= 1000:
            confidence = 'HIGH'
        elif summary['n_bets'] >= 100:
            confidence = 'MEDIUM'
        else:
            confidence = 'LOW'
        
        summary['confidence'] = confidence
        
        # Overall assessment
        if summary['actual_roi'] > 10 and summary['win_rate'] > 55:
            summary['assessment'] = 'EXCELLENT'
        elif summary['actual_roi'] > 5 and summary['win_rate'] > 52:
            summary['assessment'] = 'GOOD'
        elif summary['actual_roi'] > 0:
            summary['assessment'] = 'PROFITABLE'
        else:
            summary['assessment'] = 'UNPROFITABLE'
        
        # Gambler's verdict
        if summary['assessment'] == 'EXCELLENT' and confidence in ['HIGH', 'MEDIUM']:
            summary['gambler_verdict'] = 'PROVEN - Keep doing what you\'re doing'
        elif summary['assessment'] in ['GOOD', 'PROFITABLE']:
            summary['gambler_verdict'] = 'PROMISING - Continue tracking and refining'
        else:
            summary['gambler_verdict'] = 'NOT_PROFITABLE - Reevaluate strategy'
        
        logger.info(
            "performance_summary_generated",
            n_bets=summary['n_bets'],
            win_rate=summary['win_rate'],
            roi=summary['actual_roi'],
            assessment=summary['assessment'],
            verdict=summary['gambler_verdict']
        )
        
        return summary
