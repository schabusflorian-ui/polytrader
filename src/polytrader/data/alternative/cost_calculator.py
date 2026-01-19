"""
Cost Calculator for Cross-Platform Arbitrage.

Calculates all costs associated with arbitrage trades including fees,
slippage, gas costs, and opportunity costs.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TradeCosts:
    """Complete cost breakdown for arbitrage trade."""
    
    # Fees
    polymarket_trading_fee: Decimal
    platform_trading_fee: Decimal
    platform_settlement_fee: Decimal
    
    # Slippage
    polymarket_slippage: Decimal
    platform_slippage: Decimal
    
    # Blockchain costs
    gas_cost: Decimal
    bridge_cost: Decimal  # If needed to move funds
    
    # Time costs
    opportunity_cost: Decimal  # Interest on locked capital
    
    # Totals
    total_fixed_costs: Decimal
    total_variable_costs: Decimal
    total_costs: Decimal
    
    # Cost as percentage
    total_cost_pct: float
    
    def __post_init__(self):
        """Validate cost calculations."""
        calculated_total = (
            self.polymarket_trading_fee +
            self.platform_trading_fee +
            self.platform_settlement_fee +
            self.polymarket_slippage +
            self.platform_slippage +
            self.gas_cost +
            self.bridge_cost +
            self.opportunity_cost
        )
        
        if abs(calculated_total - self.total_costs) > Decimal("0.01"):
            logger.warning("cost_total_mismatch",
                         calculated=float(calculated_total),
                         reported=float(self.total_costs))


class CostCalculator:
    """
    Calculate all costs for arbitrage trades.
    
    Accounts for trading fees, settlement fees, slippage, gas costs,
    bridge costs, and opportunity costs.
    """
    
    # Fee structures (as of 2026-01)
    POLYMARKET_FEE_PCT = Decimal("0.00")  # 0% (subsidized by rewards)
    KALSHI_TRADING_FEE_PCT = Decimal("0.05")  # 5%
    KALSHI_SETTLEMENT_FEE_PCT = Decimal("0.02")  # 2%
    MANIFOLD_FEE_PCT = Decimal("0.00")  # 0% (play money)
    
    # Gas costs (estimates in USD)
    POLYMARKET_GAS_COST_USD = Decimal("0.50")  # Per trade on Polygon
    
    # Slippage estimates (% of trade size)
    BASE_SLIPPAGE_PCT = Decimal("0.001")  # 0.1% base slippage
    
    def __init__(
        self,
        gas_price_gwei: int = 30,
        annual_interest_rate: float = 0.05,  # 5% APY
        bridge_cost_usd: Decimal = Decimal("5.00"),  # Fixed bridge cost
    ):
        """
        Initialize cost calculator.
        
        Args:
            gas_price_gwei: Gas price in gwei for Polygon
            annual_interest_rate: Annual interest rate for opportunity cost
            bridge_cost_usd: Fixed cost to bridge funds if needed
        """
        self.gas_price_gwei = gas_price_gwei
        self.interest_rate = Decimal(str(annual_interest_rate))
        self.bridge_cost = bridge_cost_usd
        
        logger.info("cost_calculator_initialized",
                   gas_price=gas_price_gwei,
                   interest_rate=annual_interest_rate)
    
    async def calculate_costs(
        self,
        trade_size_usd: Decimal,
        polymarket_market_id: str,
        platform: str,
        platform_ticker: str,
        days_to_resolution: int,
        orderbook_depth: Optional[dict] = None,
    ) -> TradeCosts:
        """
        Calculate complete cost breakdown for arbitrage trade.
        
        Args:
            trade_size_usd: Trade size in USD
            polymarket_market_id: Polymarket market ID
            platform: Platform name ('kalshi', 'manifold', etc.)
            platform_ticker: Platform market ticker
            days_to_resolution: Days until market resolution
            orderbook_depth: Optional orderbook depth data for slippage
        
        Returns:
            TradeCosts with complete breakdown
        """
        # Calculate trading fees
        poly_fee = trade_size_usd * self.POLYMARKET_FEE_PCT
        
        if platform == "kalshi":
            platform_fee = trade_size_usd * self.KALSHI_TRADING_FEE_PCT
            settlement_fee = trade_size_usd * self.KALSHI_SETTLEMENT_FEE_PCT
        elif platform == "manifold":
            platform_fee = trade_size_usd * self.MANIFOLD_FEE_PCT
            settlement_fee = Decimal("0")
        else:
            logger.warning("unknown_platform_fees", platform=platform)
            platform_fee = trade_size_usd * Decimal("0.02")  # Assume 2%
            settlement_fee = Decimal("0")
        
        # Calculate slippage
        poly_slippage = self.estimate_slippage(
            trade_size_usd,
            orderbook_depth.get('polymarket') if orderbook_depth else None,
            platform="polymarket"
        )
        
        platform_slippage = self.estimate_slippage(
            trade_size_usd,
            orderbook_depth.get(platform) if orderbook_depth else None,
            platform=platform
        )
        
        # Gas costs
        gas_cost = self.POLYMARKET_GAS_COST_USD * 2  # Buy + Sell
        
        # Bridge cost (only if needed - assume needed for cross-platform)
        bridge_cost = self.bridge_cost if platform != "polymarket" else Decimal("0")
        
        # Opportunity cost (interest on locked capital)
        opportunity_cost = self.calculate_opportunity_cost(
            trade_size_usd,
            days_to_resolution
        )
        
        # Calculate totals
        total_fixed_costs = gas_cost + bridge_cost
        
        total_variable_costs = (
            poly_fee +
            platform_fee +
            settlement_fee +
            poly_slippage +
            platform_slippage +
            opportunity_cost
        )
        
        total_costs = total_fixed_costs + total_variable_costs
        
        # Calculate as percentage
        total_cost_pct = float(total_costs / trade_size_usd) if trade_size_usd > 0 else 0.0
        
        costs = TradeCosts(
            polymarket_trading_fee=poly_fee,
            platform_trading_fee=platform_fee,
            platform_settlement_fee=settlement_fee,
            polymarket_slippage=poly_slippage,
            platform_slippage=platform_slippage,
            gas_cost=gas_cost,
            bridge_cost=bridge_cost,
            opportunity_cost=opportunity_cost,
            total_fixed_costs=total_fixed_costs,
            total_variable_costs=total_variable_costs,
            total_costs=total_costs,
            total_cost_pct=total_cost_pct,
        )
        
        logger.debug("costs_calculated",
                    trade_size=float(trade_size_usd),
                    total_cost_pct=f"{total_cost_pct:.2%}",
                    platform=platform)
        
        return costs
    
    def estimate_slippage(
        self,
        trade_size: Decimal,
        orderbook_depth: Optional[dict] = None,
        spread: Optional[Decimal] = None,
        platform: str = "polymarket",
    ) -> Decimal:
        """
        Estimate slippage based on orderbook depth and spread.
        
        Args:
            trade_size: Trade size in USD
            orderbook_depth: Optional orderbook depth data
            spread: Optional current spread
            platform: Platform name
        
        Returns:
            Estimated slippage in USD
        """
        if orderbook_depth:
            # Calculate slippage from orderbook depth
            return self._calculate_orderbook_slippage(trade_size, orderbook_depth)
        
        # Use spread-based estimation
        if spread:
            # Slippage is typically half the spread + base slippage
            spread_slippage = spread / 2
            base_slippage = self.BASE_SLIPPAGE_PCT
            
            total_slippage_pct = spread_slippage + base_slippage
            slippage = trade_size * total_slippage_pct
        else:
            # Use conservative default
            if platform == "kalshi":
                # Kalshi typically has wider spreads
                default_slippage_pct = Decimal("0.015")  # 1.5%
            elif platform == "polymarket":
                # Polymarket typically tighter
                default_slippage_pct = Decimal("0.008")  # 0.8%
            else:
                default_slippage_pct = Decimal("0.020")  # 2.0%
            
            # Scale with trade size (larger trades = more slippage)
            size_multiplier = Decimal("1.0") + (trade_size / Decimal("10000"))
            slippage = trade_size * default_slippage_pct * size_multiplier
        
        return slippage
    
    def _calculate_orderbook_slippage(
        self,
        trade_size: Decimal,
        orderbook_depth: dict
    ) -> Decimal:
        """
        Calculate slippage from orderbook depth.
        
        Args:
            trade_size: Trade size in USD
            orderbook_depth: Orderbook with bids/asks
        
        Returns:
            Estimated slippage in USD
        """
        # Simplified slippage calculation
        # In reality, would walk through orderbook levels
        
        bids = orderbook_depth.get('bids', [])
        asks = orderbook_depth.get('asks', [])
        
        if not bids or not asks:
            return trade_size * Decimal("0.01")  # 1% default
        
        # Calculate depth at best bid/ask
        best_bid = Decimal(str(bids[0]['price']))
        best_ask = Decimal(str(asks[0]['price']))
        spread = best_ask - best_bid
        
        # Sum liquidity at top 5 levels
        bid_depth = sum(Decimal(str(b['size'])) for b in bids[:5])
        ask_depth = sum(Decimal(str(a['size'])) for a in asks[:5])
        avg_depth = (bid_depth + ask_depth) / 2
        
        # Calculate slippage based on trade size relative to depth
        if avg_depth == 0:
            return trade_size * Decimal("0.02")  # 2% if no depth
        
        depth_ratio = trade_size / avg_depth
        
        # Slippage increases with depth ratio
        if depth_ratio < Decimal("0.1"):
            slippage_pct = spread / 2  # Just half spread
        elif depth_ratio < Decimal("0.5"):
            slippage_pct = spread * Decimal("0.75")
        else:
            slippage_pct = spread + (depth_ratio * Decimal("0.02"))
        
        slippage = trade_size * slippage_pct
        
        return slippage
    
    def calculate_opportunity_cost(
        self,
        capital_amount: Decimal,
        days_locked: int
    ) -> Decimal:
        """
        Calculate opportunity cost of locked capital.
        
        Args:
            capital_amount: Amount of capital locked
            days_locked: Number of days capital is locked
        
        Returns:
            Opportunity cost in USD
        """
        # Calculate interest for the lock period
        daily_rate = self.interest_rate / Decimal("365")
        opportunity_cost = capital_amount * daily_rate * Decimal(str(days_locked))
        
        return opportunity_cost
    
    def get_breakeven_profit_pct(
        self,
        trade_size_usd: Decimal,
        platform: str,
        days_to_resolution: int,
    ) -> float:
        """
        Calculate breakeven profit percentage needed to cover all costs.
        
        Args:
            trade_size_usd: Trade size in USD
            platform: Platform name
            days_to_resolution: Days to resolution
        
        Returns:
            Breakeven profit percentage (0-1)
        """
        # Calculate costs without orderbook data (conservative)
        costs = TradeCosts(
            polymarket_trading_fee=trade_size_usd * self.POLYMARKET_FEE_PCT,
            platform_trading_fee=trade_size_usd * (
                self.KALSHI_TRADING_FEE_PCT if platform == "kalshi" else Decimal("0.02")
            ),
            platform_settlement_fee=trade_size_usd * (
                self.KALSHI_SETTLEMENT_FEE_PCT if platform == "kalshi" else Decimal("0")
            ),
            polymarket_slippage=trade_size_usd * Decimal("0.008"),
            platform_slippage=trade_size_usd * Decimal("0.015"),
            gas_cost=self.POLYMARKET_GAS_COST_USD * 2,
            bridge_cost=self.bridge_cost,
            opportunity_cost=self.calculate_opportunity_cost(trade_size_usd, days_to_resolution),
            total_fixed_costs=Decimal("0"),
            total_variable_costs=Decimal("0"),
            total_costs=Decimal("0"),
            total_cost_pct=0.0,
        )
        
        total = (
            costs.polymarket_trading_fee +
            costs.platform_trading_fee +
            costs.platform_settlement_fee +
            costs.polymarket_slippage +
            costs.platform_slippage +
            costs.gas_cost +
            costs.bridge_cost +
            costs.opportunity_cost
        )
        
        breakeven_pct = float(total / trade_size_usd) if trade_size_usd > 0 else 0.0
        
        return breakeven_pct
