"""
Closing Line Value (CLV) tracking system.

"What's your closing line value? If you can't beat the closing line consistently,
you don't have an edge." - Ed Thorp & Professional Gamblers

CLV is the gold standard for measuring betting skill in sports betting and
prediction markets.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class CLVTracker:
    """Track Closing Line Value - the ultimate edge verification metric.
    
    CLV = Your Price - Closing Price
    
    Positive CLV = you got better price than closing (GOOD - shows edge)
    Negative CLV = you got worse price than closing (BAD - no edge)
    
    Professional gamblers: "If you have positive CLV on > 55% of bets over
    1000+ bets, you have a real edge."
    """

    def __init__(self):
        """Initialize CLV tracker."""
        self.clv_history = []

    def calculate_clv(
        self,
        bet_price: float,
        closing_price: float,
        side: str = 'buy'
    ) -> float:
        """Calculate Closing Line Value for a single bet.
        
        CLV measures if you got a better price than the "smart money"
        (the closing line).
        
        For prediction markets:
        - If buying: CLV = closing_price - bet_price (positive = you bought cheaper)
        - If selling: CLV = bet_price - closing_price (positive = you sold higher)
        
        Args:
            bet_price: Price you paid/received.
            closing_price: Final price before market closed or bet resolved.
            side: 'buy' or 'sell'.
            
        Returns:
            CLV (positive = good, negative = bad).
        """
        if side == 'buy':
            clv = closing_price - bet_price
        else:  # sell
            clv = bet_price - closing_price
        
        logger.debug(
            "clv_calculated",
            clv=clv,
            bet_price=bet_price,
            closing_price=closing_price,
            side=side,
            positive=clv > 0
        )
        
        return clv

    def calculate_clv_percentage(
        self,
        bet_price: float,
        closing_price: float,
        side: str = 'buy'
    ) -> float:
        """Calculate CLV as percentage of bet price.
        
        CLV% = CLV / bet_price
        
        Example: Bet at 0.60, close at 0.65 → CLV = 0.05, CLV% = 8.3%
        
        Args:
            bet_price: Price you paid/received.
            closing_price: Closing price.
            side: 'buy' or 'sell'.
            
        Returns:
            CLV as percentage (positive = good).
        """
        clv = self.calculate_clv(bet_price, closing_price, side)
        
        if bet_price == 0:
            return 0.0
        
        clv_pct = (clv / bet_price) * 100
        
        logger.debug("clv_percentage_calculated", clv_pct=clv_pct)
        
        return clv_pct

    def track_bet_clv(
        self,
        bet_id: str,
        market_id: str,
        bet_price: float,
        closing_price: float,
        bet_size: float,
        side: str = 'buy',
        timestamp: Optional[datetime] = None
    ) -> dict:
        """Track CLV for a bet and add to history.
        
        Args:
            bet_id: Unique bet identifier.
            market_id: Market identifier.
            bet_price: Price you paid.
            closing_price: Closing price.
            bet_size: Size of bet.
            side: 'buy' or 'sell'.
            timestamp: When bet was placed.
            
        Returns:
            Dictionary with CLV data.
        """
        clv = self.calculate_clv(bet_price, closing_price, side)
        clv_pct = self.calculate_clv_percentage(bet_price, closing_price, side)
        
        # Calculate dollar value of CLV
        clv_dollars = clv * bet_size
        
        clv_record = {
            'bet_id': bet_id,
            'market_id': market_id,
            'bet_price': bet_price,
            'closing_price': closing_price,
            'bet_size': bet_size,
            'side': side,
            'clv': clv,
            'clv_percentage': clv_pct,
            'clv_dollars': clv_dollars,
            'positive_clv': clv > 0,
            'timestamp': timestamp or datetime.now(timezone.utc)
        }
        
        self.clv_history.append(clv_record)
        
        logger.info(
            "bet_clv_tracked",
            bet_id=bet_id[:16],
            clv=clv,
            clv_pct=clv_pct,
            positive=clv > 0
        )
        
        return clv_record

    def calculate_average_clv(
        self,
        min_bets: int = 10
    ) -> Optional[float]:
        """Calculate average CLV across all bets.
        
        This is the key metric. Positive average CLV = you have an edge.
        
        Args:
            min_bets: Minimum number of bets required for meaningful average.
            
        Returns:
            Average CLV or None if insufficient bets.
        """
        if len(self.clv_history) < min_bets:
            return None
        
        avg_clv = sum(record['clv'] for record in self.clv_history) / len(self.clv_history)
        
        logger.info("average_clv_calculated", avg_clv=avg_clv, n_bets=len(self.clv_history))
        
        return avg_clv

    def calculate_clv_percentage_positive(self) -> Optional[float]:
        """Calculate percentage of bets with positive CLV.
        
        Professional gamblers: Need > 55% positive CLV to have an edge.
        
        Returns:
            Percentage of bets with positive CLV (0-100).
        """
        if not self.clv_history:
            return None
        
        positive_count = sum(1 for record in self.clv_history if record['positive_clv'])
        percentage = (positive_count / len(self.clv_history)) * 100
        
        logger.info(
            "clv_percentage_positive_calculated",
            percentage=percentage,
            positive=positive_count,
            total=len(self.clv_history)
        )
        
        return percentage

    def calculate_clv_sharpe(self) -> Optional[float]:
        """Calculate Sharpe ratio of CLV (consistency of edge).
        
        CLV Sharpe = Mean(CLV) / StdDev(CLV)
        
        High Sharpe = consistent edge (good)
        Low Sharpe = inconsistent edge (unreliable)
        
        Returns:
            CLV Sharpe ratio.
        """
        if len(self.clv_history) < 2:
            return None
        
        clvs = [record['clv'] for record in self.clv_history]
        
        mean_clv = sum(clvs) / len(clvs)
        
        # Calculate standard deviation
        variance = sum((clv - mean_clv) ** 2 for clv in clvs) / len(clvs)
        std_clv = variance ** 0.5
        
        if std_clv == 0:
            return None
        
        clv_sharpe = mean_clv / std_clv
        
        logger.info("clv_sharpe_calculated", sharpe=clv_sharpe)
        
        return clv_sharpe

    def calculate_clv_by_category(self) -> dict:
        """Calculate CLV statistics by market category.
        
        Shows which market types you have edge in.
        
        Returns:
            Dictionary mapping category to CLV stats.
        """
        # Group by market_id (would need category lookup in production)
        # For now, just return overall stats
        
        stats = {
            'overall': {
                'average_clv': self.calculate_average_clv(),
                'percentage_positive': self.calculate_clv_percentage_positive(),
                'clv_sharpe': self.calculate_clv_sharpe(),
                'n_bets': len(self.clv_history)
            }
        }
        
        return stats

    def calculate_clv_trend(
        self,
        window_size: int = 100
    ) -> list[dict]:
        """Calculate rolling CLV to detect trends.
        
        Shows if your edge is improving or deteriorating over time.
        
        Args:
            window_size: Rolling window size.
            
        Returns:
            List of rolling CLV statistics.
        """
        if len(self.clv_history) < window_size:
            return []
        
        trends = []
        
        for i in range(window_size, len(self.clv_history) + 1):
            window = self.clv_history[i - window_size:i]
            
            clvs = [record['clv'] for record in window]
            avg_clv = sum(clvs) / len(clvs)
            positive_pct = sum(1 for record in window if record['positive_clv']) / len(window) * 100
            
            trends.append({
                'bet_number': i,
                'rolling_avg_clv': avg_clv,
                'rolling_positive_pct': positive_pct
            })
        
        logger.debug("clv_trend_calculated", n_windows=len(trends))
        
        return trends

    def get_clv_summary(self) -> dict:
        """Get comprehensive CLV summary.
        
        This is what Ed Thorp would want to see to verify your edge.
        
        Returns:
            Dictionary with all CLV metrics.
        """
        if not self.clv_history:
            return {
                'has_data': False,
                'message': 'No bets tracked yet'
            }
        
        summary = {
            'has_data': True,
            'n_bets': len(self.clv_history),
            'average_clv': self.calculate_average_clv(min_bets=1),
            'percentage_positive_clv': self.calculate_clv_percentage_positive(),
            'clv_sharpe': self.calculate_clv_sharpe(),
        }
        
        # Calculate total CLV dollars
        summary['total_clv_dollars'] = sum(record['clv_dollars'] for record in self.clv_history)
        
        # Edge assessment
        if summary['n_bets'] >= 100:
            if summary['average_clv'] > 0 and summary['percentage_positive_clv'] > 55:
                summary['edge_assessment'] = 'PROVEN_EDGE'
                summary['confidence'] = 'HIGH'
            elif summary['average_clv'] > 0 and summary['percentage_positive_clv'] > 50:
                summary['edge_assessment'] = 'LIKELY_EDGE'
                summary['confidence'] = 'MEDIUM'
            elif summary['average_clv'] > 0:
                summary['edge_assessment'] = 'SMALL_EDGE'
                summary['confidence'] = 'LOW'
            else:
                summary['edge_assessment'] = 'NO_EDGE'
                summary['confidence'] = 'HIGH'
        elif summary['n_bets'] >= 30:
            summary['edge_assessment'] = 'INSUFFICIENT_DATA'
            summary['confidence'] = 'LOW'
        else:
            summary['edge_assessment'] = 'TOO_FEW_BETS'
            summary['confidence'] = 'NONE'
        
        # Thorp's verdict
        if summary.get('edge_assessment') == 'PROVEN_EDGE':
            summary['thorp_verdict'] = 'APPROVED - You have a demonstrable edge'
        elif summary.get('edge_assessment') in ['LIKELY_EDGE', 'SMALL_EDGE']:
            summary['thorp_verdict'] = 'CAUTIOUS - Continue tracking, reduce size'
        else:
            summary['thorp_verdict'] = 'NOT_APPROVED - No verified edge yet'
        
        logger.info(
            "clv_summary_generated",
            n_bets=summary['n_bets'],
            avg_clv=summary['average_clv'],
            assessment=summary.get('edge_assessment'),
            verdict=summary.get('thorp_verdict')
        )
        
        return summary
