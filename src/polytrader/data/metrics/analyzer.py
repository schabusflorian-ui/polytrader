"""
High-level metrics analysis interface.

Provides convenient methods for strategy agents to query market metrics
and find trading opportunities.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.metrics_repository import MarketMetricsRepository

logger = get_logger(__name__)


class MetricsAnalyzer:
    """High-level interface for querying market metrics.
    
    Provides methods for finding trading opportunities, similar to stock screeners:
    - Undervalued markets (like low P/E stocks)
    - High momentum markets
    - Optimal Kelly bet sizes
    - Comprehensive market dashboards
    """

    def __init__(self):
        """Initialize analyzer with database connection."""
        self.database = get_database()

    def get_undervalued_markets(
        self,
        min_value_ratio: float = 1.15,
        min_liquidity: float = 50.0,
        min_edge: float = 0.05,
        limit: int = 10,
    ) -> list[dict]:
        """Find undervalued markets with good liquidity.
        
        Like finding low P/E stocks with good volume. These are markets where
        the true probability exceeds the market-implied probability by a significant
        margin, creating a positive expected value opportunity.
        
        Args:
            min_value_ratio: Minimum value ratio (> 1.15 = 15% undervalued).
            min_liquidity: Minimum liquidity score (0-100, recommend >= 50).
            min_edge: Minimum edge after costs (recommend >= 0.05 = 5%).
            limit: Maximum number of results.
            
        Returns:
            List of dictionaries with market info and metrics.
        """
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            market_repo = MarketRepository(session)
            
            # Get undervalued metrics
            metrics_list = metrics_repo.get_undervalued_markets(
                min_value_ratio=min_value_ratio,
                min_liquidity=min_liquidity,
                min_edge=min_edge,
                limit=limit,
            )
            
            # Enrich with market details
            results = []
            for metrics in metrics_list:
                market = market_repo.get(metrics.market_id)
                if market:
                    results.append({
                        'market_id': metrics.market_id,
                        'outcome_id': metrics.outcome_id,
                        'question': market.question,
                        'category': market.category,
                        'value_ratio': float(metrics.value_ratio) if metrics.value_ratio else None,
                        'edge': float(metrics.edge) if metrics.edge else None,
                        'liquidity_score': float(metrics.liquidity_score) if metrics.liquidity_score else None,
                        'kelly_fraction': float(metrics.kelly_fraction) if metrics.kelly_fraction else None,
                        'mispricing_score': float(metrics.mispricing_score) if metrics.mispricing_score else None,
                        'implied_probability': float(metrics.implied_probability) if metrics.implied_probability else None,
                        'true_probability_estimate': float(metrics.true_probability_estimate) if metrics.true_probability_estimate else None,
                        'timestamp': metrics.timestamp,
                    })
            
            logger.info("undervalued_markets_found", count=len(results))
            return results

    def get_high_momentum_markets(
        self,
        min_momentum: float = 50.0,
        min_liquidity: float = 50.0,
        limit: int = 10,
    ) -> list[dict]:
        """Find markets with strong momentum.
        
        Like momentum stocks - markets with strong recent price trends that may
        continue. Useful for trend-following strategies.
        
        Args:
            min_momentum: Minimum momentum score (50 = strong positive momentum).
            min_liquidity: Minimum liquidity score (recommend >= 50).
            limit: Maximum number of results.
            
        Returns:
            List of dictionaries with market info and metrics.
        """
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            market_repo = MarketRepository(session)
            
            # Get high momentum metrics
            metrics_list = metrics_repo.get_top_opportunities(
                metric='momentum_score',
                limit=limit,
                min_liquidity=min_liquidity,
            )
            
            # Filter by minimum momentum
            metrics_list = [m for m in metrics_list if m.momentum_score and float(m.momentum_score) >= min_momentum]
            
            # Enrich with market details
            results = []
            for metrics in metrics_list:
                market = market_repo.get(metrics.market_id)
                if market:
                    results.append({
                        'market_id': metrics.market_id,
                        'outcome_id': metrics.outcome_id,
                        'question': market.question,
                        'category': market.category,
                        'momentum_score': float(metrics.momentum_score) if metrics.momentum_score else None,
                        'price_velocity': float(metrics.price_velocity) if metrics.price_velocity else None,
                        'volatility_30d': float(metrics.volatility_30d) if metrics.volatility_30d else None,
                        'liquidity_score': float(metrics.liquidity_score) if metrics.liquidity_score else None,
                        'sharpe_ratio': float(metrics.sharpe_ratio) if metrics.sharpe_ratio else None,
                        'timestamp': metrics.timestamp,
                    })
            
            logger.info("high_momentum_markets_found", count=len(results))
            return results

    def get_market_dashboard(self, market_id: str, outcome_id: Optional[str] = None) -> dict:
        """Get comprehensive metrics dashboard for a market.
        
        Like a stock quote page - shows all key metrics in one place.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID (optional).
            
        Returns:
            Dictionary with all metrics and market details.
        """
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            market_repo = MarketRepository(session)
            
            # Get latest metrics
            metrics = metrics_repo.get_latest(
                market_id=market_id,
                outcome_id=outcome_id,
                timeframe='5m',
            )
            
            # Get market details
            market = market_repo.get(market_id)
            
            if not market:
                return {}
            
            dashboard = {
                'market_id': market_id,
                'outcome_id': outcome_id,
                'question': market.question,
                'category': market.category,
                'status': market.status,
                'end_date': market.end_date.isoformat() if market.end_date else None,
                'volume_24h': float(market.volume_24h) if market.volume_24h else None,
                'liquidity': float(market.liquidity) if market.liquidity else None,
            }
            
            if metrics:
                # Value metrics
                dashboard['value_ratio'] = float(metrics.value_ratio) if metrics.value_ratio else None
                dashboard['edge'] = float(metrics.edge) if metrics.edge else None
                dashboard['mispricing_score'] = float(metrics.mispricing_score) if metrics.mispricing_score else None
                dashboard['implied_probability'] = float(metrics.implied_probability) if metrics.implied_probability else None
                dashboard['true_probability_estimate'] = float(metrics.true_probability_estimate) if metrics.true_probability_estimate else None
                
                # Liquidity metrics
                dashboard['liquidity_score'] = float(metrics.liquidity_score) if metrics.liquidity_score else None
                dashboard['spread_bps'] = float(metrics.spread_bps) if metrics.spread_bps else None
                dashboard['market_impact_1k'] = float(metrics.market_impact_1k) if metrics.market_impact_1k else None
                
                # Volatility metrics
                dashboard['volatility_30d'] = float(metrics.volatility_30d) if metrics.volatility_30d else None
                dashboard['atr_14'] = float(metrics.atr_14) if metrics.atr_14 else None
                dashboard['momentum_score'] = float(metrics.momentum_score) if metrics.momentum_score else None
                
                # Risk metrics
                dashboard['sharpe_ratio'] = float(metrics.sharpe_ratio) if metrics.sharpe_ratio else None
                dashboard['sortino_ratio'] = float(metrics.sortino_ratio) if metrics.sortino_ratio else None
                dashboard['var_95'] = float(metrics.var_95) if metrics.var_95 else None
                dashboard['max_drawdown'] = float(metrics.max_drawdown) if metrics.max_drawdown else None
                dashboard['kelly_fraction'] = float(metrics.kelly_fraction) if metrics.kelly_fraction else None
                
                # Resolution metrics
                dashboard['days_to_resolution'] = metrics.days_to_resolution
                dashboard['resolution_confidence'] = float(metrics.resolution_confidence) if metrics.resolution_confidence else None
                
                dashboard['metrics_timestamp'] = metrics.timestamp.isoformat()
            
            logger.info("dashboard_generated", market_id=market_id[:16])
            return dashboard

    def get_kelly_recommendations(
        self,
        max_kelly: float = 0.25,
        min_edge: float = 0.05,
        min_liquidity: float = 50.0,
        limit: int = 10,
    ) -> list[dict]:
        """Get optimal position sizes using Kelly criterion.
        
        Returns markets with positive Kelly fractions, indicating profitable
        betting opportunities. Kelly fraction represents the optimal percentage
        of bankroll to wager for maximum long-term growth.
        
        Args:
            max_kelly: Maximum Kelly fraction to consider (recommend 0.25 = 25% of bankroll).
            min_edge: Minimum edge required (recommend >= 0.05).
            min_liquidity: Minimum liquidity score (recommend >= 50).
            limit: Maximum number of results.
            
        Returns:
            List of dictionaries with market info and Kelly recommendations.
        """
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            market_repo = MarketRepository(session)
            
            # Get top Kelly opportunities
            metrics_list = metrics_repo.get_top_opportunities(
                metric='kelly_fraction',
                limit=limit * 2,  # Get more, then filter
                min_liquidity=min_liquidity,
            )
            
            # Filter by Kelly and edge thresholds
            filtered = [
                m for m in metrics_list
                if m.kelly_fraction and m.edge
                and float(m.kelly_fraction) > 0
                and float(m.kelly_fraction) <= max_kelly
                and float(m.edge) >= min_edge
            ][:limit]
            
            # Enrich with market details
            results = []
            for metrics in filtered:
                market = market_repo.get(metrics.market_id)
                if market:
                    kelly_pct = float(metrics.kelly_fraction) * 100
                    results.append({
                        'market_id': metrics.market_id,
                        'outcome_id': metrics.outcome_id,
                        'question': market.question,
                        'category': market.category,
                        'kelly_fraction': float(metrics.kelly_fraction),
                        'kelly_percentage': kelly_pct,
                        'edge': float(metrics.edge),
                        'implied_probability': float(metrics.implied_probability) if metrics.implied_probability else None,
                        'true_probability_estimate': float(metrics.true_probability_estimate) if metrics.true_probability_estimate else None,
                        'liquidity_score': float(metrics.liquidity_score) if metrics.liquidity_score else None,
                        'value_ratio': float(metrics.value_ratio) if metrics.value_ratio else None,
                        'timestamp': metrics.timestamp,
                    })
            
            logger.info("kelly_recommendations_generated", count=len(results))
            return results

    def compare_markets(self, market_ids: list[str]) -> list[dict]:
        """Compare metrics across multiple markets.
        
        Like a stock screener - compare key metrics side by side.
        
        Args:
            market_ids: List of market IDs to compare.
            
        Returns:
            List of dictionaries with market comparisons.
        """
        with self.database.session() as session:
            metrics_repo = MarketMetricsRepository(session)
            market_repo = MarketRepository(session)
            
            results = []
            for market_id in market_ids:
                metrics = metrics_repo.get_latest(market_id=market_id, timeframe='5m')
                market = market_repo.get(market_id)
                
                if market and metrics:
                    results.append({
                        'market_id': market_id,
                        'question': market.question,
                        'category': market.category,
                        'value_ratio': float(metrics.value_ratio) if metrics.value_ratio else None,
                        'edge': float(metrics.edge) if metrics.edge else None,
                        'kelly_fraction': float(metrics.kelly_fraction) if metrics.kelly_fraction else None,
                        'liquidity_score': float(metrics.liquidity_score) if metrics.liquidity_score else None,
                        'momentum_score': float(metrics.momentum_score) if metrics.momentum_score else None,
                        'sharpe_ratio': float(metrics.sharpe_ratio) if metrics.sharpe_ratio else None,
                        'volatility_30d': float(metrics.volatility_30d) if metrics.volatility_30d else None,
                    })
            
            logger.info("markets_compared", count=len(results))
            return results
