"""
Cross-Platform Arbitrage Detector.

Detects arbitrage opportunities between Polymarket and other prediction markets,
calculating profitability after all costs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import uuid4

from polytrader.core.logging import get_logger
from polytrader.data.alternative.cross_platform_matcher import PlatformMatch
from polytrader.data.alternative.price_aggregator import CrossPlatformPrice

logger = get_logger(__name__)


@dataclass
class ArbitrageOpportunity:
    """Complete arbitrage opportunity with all details."""
    
    opportunity_id: str
    detected_at: datetime
    
    # Markets
    market_match_id: str
    polymarket_market_id: str
    platform: str
    platform_market_id: str
    
    # Prices
    polymarket_price: Decimal
    platform_price: Decimal
    price_differential: Decimal
    arbitrage_direction: str  # "buy_poly_sell_platform" or "buy_platform_sell_poly"
    
    # Profitability
    gross_profit_pct: float
    net_profit_pct: float  # After ALL costs
    roi_annualized: float  # Accounting for capital lock time
    
    # Sizing
    min_profitable_size_usd: Decimal
    max_recommended_size_usd: Decimal  # Before slippage kills it
    optimal_size_usd: Decimal
    
    # Costs breakdown
    polymarket_fee: Decimal
    platform_fee: Decimal
    estimated_slippage_poly: Decimal
    estimated_slippage_platform: Decimal
    gas_cost_estimate: Decimal
    total_costs: Decimal
    
    # Risk assessment
    execution_risk: str  # "low", "medium", "high"
    resolution_risk: str  # Risk of different resolutions
    capital_lock_days: int
    liquidity_score: float  # 0-1, based on volume/sizing
    
    # Metadata
    confidence: float  # 0-1
    expires_at: datetime
    platform_ticker: Optional[str] = None
    status: str = "active"  # "active", "expired", "executed", "cancelled"
    
    def __post_init__(self):
        """Validate opportunity data."""
        if self.net_profit_pct < 0:
            logger.warning("negative_net_profit",
                         opportunity_id=self.opportunity_id,
                         net_profit=self.net_profit_pct)
        
        if self.optimal_size_usd > self.max_recommended_size_usd:
            logger.warning("optimal_size_exceeds_max",
                         opportunity_id=self.opportunity_id,
                         optimal=float(self.optimal_size_usd),
                         max=float(self.max_recommended_size_usd))


class ArbitrageDetector:
    """
    Detect cross-platform arbitrage opportunities.
    
    Analyzes price differentials, calculates costs, and assesses profitability
    and risk for cross-platform arbitrage trades.
    """
    
    def __init__(
        self,
        min_net_profit_pct: float = 0.02,  # 2% minimum profit after costs
        min_liquidity_score: float = 0.3,  # Minimum liquidity requirement
        max_capital_lock_days: int = 90,  # Maximum days to resolution
    ):
        """
        Initialize arbitrage detector.
        
        Args:
            min_net_profit_pct: Minimum net profit percentage threshold
            min_liquidity_score: Minimum liquidity score (0-1)
            max_capital_lock_days: Maximum acceptable capital lock period
        """
        self.min_profit = min_net_profit_pct
        self.min_liquidity = min_liquidity_score
        self.max_capital_lock = max_capital_lock_days
        
        # Will be set lazily to avoid circular imports
        self._cost_calculator = None
        
        logger.info("arbitrage_detector_initialized",
                   min_profit=min_net_profit_pct,
                   min_liquidity=min_liquidity_score)
    
    def _get_cost_calculator(self):
        """Lazy load cost calculator."""
        if self._cost_calculator is None:
            from polytrader.data.alternative.cost_calculator import CostCalculator
            self._cost_calculator = CostCalculator()
        return self._cost_calculator
    
    async def detect_opportunities(
        self,
        price_feeds: list[CrossPlatformPrice],
        market_metadata: Optional[dict[str, dict]] = None,
    ) -> list[ArbitrageOpportunity]:
        """
        Detect all current arbitrage opportunities from price feeds.
        
        Args:
            price_feeds: List of cross-platform prices
            market_metadata: Optional metadata about markets (resolution dates, etc.)
        
        Returns:
            List of ArbitrageOpportunity objects meeting thresholds
        """
        opportunities = []
        
        for price in price_feeds:
            try:
                # Get market metadata if available
                metadata = {}
                if market_metadata:
                    metadata = market_metadata.get(price.polymarket_market_id, {})
                
                # Calculate opportunity
                opportunity = await self.calculate_opportunity(price, metadata)
                
                if opportunity and opportunity.net_profit_pct >= self.min_profit:
                    opportunities.append(opportunity)
                    
            except Exception as e:
                logger.warning("opportunity_calculation_failed",
                             market_id=price.polymarket_market_id,
                             error=str(e))
                continue
        
        # Sort by net profit
        opportunities.sort(key=lambda x: x.net_profit_pct, reverse=True)
        
        logger.info("arbitrage_detection_complete",
                   total_prices=len(price_feeds),
                   opportunities=len(opportunities))
        
        return opportunities
    
    async def calculate_opportunity(
        self,
        price: CrossPlatformPrice,
        market_metadata: Optional[dict] = None,
    ) -> Optional[ArbitrageOpportunity]:
        """
        Calculate single arbitrage opportunity with full analysis.
        
        Args:
            price: Cross-platform price data
            market_metadata: Optional market metadata
        
        Returns:
            ArbitrageOpportunity or None if not profitable
        """
        try:
            # Determine arbitrage direction
            price_diff = price.price_differential
            
            if abs(float(price_diff)) < 0.01:  # Less than 1% difference
                return None
            
            if price_diff > 0:
                # Platform price higher: buy Polymarket, sell Platform
                direction = "buy_poly_sell_platform"
                buy_price = price.polymarket_ask
                sell_price = price.platform_bid
            else:
                # Polymarket price higher: buy Platform, sell Polymarket
                direction = "buy_platform_sell_poly"
                buy_price = price.platform_ask
                sell_price = price.polymarket_bid
            
            # Calculate gross profit
            gross_profit_pct = float(sell_price - buy_price)
            
            if gross_profit_pct <= 0:
                return None
            
            # Get days to resolution
            days_to_resolution = 30  # Default
            if market_metadata and 'end_date' in market_metadata:
                end_date = market_metadata['end_date']
                if isinstance(end_date, datetime):
                    days_to_resolution = max(1, (end_date - datetime.now(timezone.utc)).days)
            
            if days_to_resolution > self.max_capital_lock:
                logger.debug("capital_lock_too_long",
                           market_id=price.polymarket_market_id,
                           days=days_to_resolution)
                return None
            
            # Calculate costs
            cost_calc = self._get_cost_calculator()
            trade_size = Decimal("1000")  # Base calculation on $1000
            
            costs = await cost_calc.calculate_costs(
                trade_size_usd=trade_size,
                polymarket_market_id=price.polymarket_market_id,
                platform=price.platform,
                platform_ticker=price.platform_market_id,
                days_to_resolution=days_to_resolution,
            )
            
            # Calculate net profit
            net_profit_pct = gross_profit_pct - costs.total_cost_pct
            
            if net_profit_pct < self.min_profit:
                return None
            
            # Calculate ROI annualized
            roi_annualized = (net_profit_pct * 365) / days_to_resolution
            
            # Calculate sizing
            liquidity_score = self._calculate_liquidity_score(price)
            
            if liquidity_score < self.min_liquidity:
                logger.debug("insufficient_liquidity",
                           market_id=price.polymarket_market_id,
                           score=liquidity_score)
                return None
            
            min_size = self._calculate_min_size(costs)
            max_size = self._calculate_max_size(price, liquidity_score)
            optimal_size = self._calculate_optimal_size(net_profit_pct, max_size, liquidity_score)
            
            # Assess risks
            execution_risk = self._assess_execution_risk(price, liquidity_score)
            resolution_risk = self._assess_resolution_risk(price.platform, market_metadata)
            
            # Calculate confidence
            confidence = self._calculate_confidence(
                net_profit_pct,
                liquidity_score,
                execution_risk,
                resolution_risk
            )
            
            # Create opportunity
            opportunity = ArbitrageOpportunity(
                opportunity_id=str(uuid4()),
                detected_at=datetime.now(timezone.utc),
                market_match_id=price.market_match_id,
                polymarket_market_id=price.polymarket_market_id,
                platform=price.platform,
                platform_market_id=price.platform_market_id,
                polymarket_price=price.polymarket_mid,
                platform_price=price.platform_mid,
                price_differential=price_diff,
                arbitrage_direction=direction,
                gross_profit_pct=gross_profit_pct,
                net_profit_pct=net_profit_pct,
                roi_annualized=roi_annualized,
                min_profitable_size_usd=min_size,
                max_recommended_size_usd=max_size,
                optimal_size_usd=optimal_size,
                polymarket_fee=costs.polymarket_trading_fee,
                platform_fee=costs.platform_trading_fee + costs.platform_settlement_fee,
                estimated_slippage_poly=costs.polymarket_slippage,
                estimated_slippage_platform=costs.platform_slippage,
                gas_cost_estimate=costs.gas_cost,
                total_costs=costs.total_costs,
                execution_risk=execution_risk,
                resolution_risk=resolution_risk,
                capital_lock_days=days_to_resolution,
                liquidity_score=liquidity_score,
                confidence=confidence,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),  # Opportunities expire fast
                status="active",
            )
            
            logger.info("arbitrage_opportunity_detected",
                       opportunity_id=opportunity.opportunity_id,
                       market_id=price.polymarket_market_id,
                       net_profit_pct=f"{net_profit_pct:.2%}",
                       direction=direction)
            
            return opportunity
            
        except Exception as e:
            logger.error("opportunity_calculation_error",
                        market_id=price.polymarket_market_id,
                        error=str(e),
                        exc_info=True)
            return None
    
    def _calculate_liquidity_score(self, price: CrossPlatformPrice) -> float:
        """Calculate liquidity score (0-1) based on volume and spreads."""
        # Volume score (0-1)
        total_volume = price.polymarket_volume_24h + price.platform_volume_24h
        volume_score = min(1.0, float(total_volume) / 10000)  # $10k = 1.0
        
        # Spread score (0-1) - tighter spreads = better
        avg_spread = (price.polymarket_spread + price.platform_spread) / 2
        spread_score = max(0.0, 1.0 - (float(avg_spread) / 0.1))  # 10% spread = 0.0
        
        # Combined score
        liquidity_score = (volume_score * 0.6) + (spread_score * 0.4)
        
        return min(1.0, max(0.0, liquidity_score))
    
    def _calculate_min_size(self, costs) -> Decimal:
        """Calculate minimum profitable trade size."""
        # Need to cover at least $10 in absolute costs
        if costs.total_cost_pct > 0:
            min_size = Decimal("10") / Decimal(str(costs.total_cost_pct))
        else:
            min_size = Decimal("100")
        
        return max(Decimal("100"), min_size)  # Minimum $100
    
    def _calculate_max_size(self, price: CrossPlatformPrice, liquidity_score: float) -> Decimal:
        """Calculate maximum recommended trade size before slippage."""
        # Base max size on volume
        total_volume = price.polymarket_volume_24h + price.platform_volume_24h
        
        # Don't exceed 5% of 24h volume
        max_size = total_volume * Decimal("0.05")
        
        # Adjust for liquidity score
        max_size = max_size * Decimal(str(liquidity_score))
        
        # Cap at reasonable limits
        max_size = min(max_size, Decimal("50000"))  # Max $50k per trade
        max_size = max(max_size, Decimal("100"))    # Min $100
        
        return max_size
    
    def _calculate_optimal_size(
        self,
        net_profit_pct: float,
        max_size: Decimal,
        liquidity_score: float
    ) -> Decimal:
        """Calculate optimal trade size balancing profit and risk."""
        # Kelly-like sizing based on profit and liquidity
        kelly_fraction = (net_profit_pct * liquidity_score) / 0.10
        kelly_fraction = min(0.5, kelly_fraction)  # Max 50% of max size
        
        optimal = max_size * Decimal(str(kelly_fraction))
        
        # Ensure minimum
        optimal = max(optimal, Decimal("500"))
        
        return optimal
    
    def _assess_execution_risk(self, price: CrossPlatformPrice, liquidity_score: float) -> str:
        """Assess execution risk level."""
        if liquidity_score > 0.7 and price.polymarket_spread < Decimal("0.03"):
            return "low"
        elif liquidity_score > 0.4:
            return "medium"
        else:
            return "high"
    
    def _assess_resolution_risk(self, platform: str, metadata: Optional[dict]) -> str:
        """Assess risk of different resolutions across platforms."""
        # Kalshi and Polymarket have similar resolution mechanisms
        if platform == "kalshi":
            return "low"  # Both use verifiable data sources
        elif platform == "manifold":
            return "high"  # Community resolution can differ
        else:
            return "medium"
    
    def _calculate_confidence(
        self,
        net_profit_pct: float,
        liquidity_score: float,
        execution_risk: str,
        resolution_risk: str,
    ) -> float:
        """Calculate overall confidence score (0-1)."""
        # Start with profit confidence
        profit_conf = min(1.0, net_profit_pct / 0.10)  # 10% profit = 1.0
        
        # Liquidity confidence
        liquidity_conf = liquidity_score
        
        # Risk penalty
        risk_multiplier = 1.0
        if execution_risk == "high":
            risk_multiplier *= 0.6
        elif execution_risk == "medium":
            risk_multiplier *= 0.8
        
        if resolution_risk == "high":
            risk_multiplier *= 0.5
        elif resolution_risk == "medium":
            risk_multiplier *= 0.7
        
        confidence = (profit_conf * 0.4 + liquidity_conf * 0.6) * risk_multiplier
        
        return min(1.0, max(0.1, confidence))
