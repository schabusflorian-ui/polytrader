"""
Adaptive execution algorithms for optimal order placement.

Minimizes slippage and market impact through:
- POV (Percent of Volume) execution
- TWAP (Time-Weighted Average Price) with urgency adjustment
- Iceberg orders to hide size
- Adaptive algorithms based on market conditions
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ExecutionUrgency(Enum):
    """Execution urgency levels."""
    
    LOW = "low"  # Patient execution, minimize slippage
    MEDIUM = "medium"  # Balanced execution
    HIGH = "high"  # Aggressive execution, prioritize speed


class ExecutionAlgorithm(Enum):
    """Execution algorithm types."""
    
    PASSIVE = "passive"  # Limit orders only (maker)
    TWAP = "twap"  # Time-weighted average price
    POV = "pov"  # Percent of volume
    AGGRESSIVE = "aggressive"  # Immediate execution (taker)
    ICEBERG = "iceberg"  # Hidden size


@dataclass
class ExecutionConfig:
    """Configuration for adaptive execution."""
    
    urgency: ExecutionUrgency
    algorithm: ExecutionAlgorithm
    duration_seconds: int  # Execution window
    participation_rate: Decimal  # For POV: % of market volume
    display_size_pct: Decimal  # For Iceberg: % of order to display
    max_slippage_pct: Decimal  # Maximum acceptable slippage
    aggressive_pct: Decimal  # % to execute immediately


@dataclass
class ExecutionOrder:
    """Individual order slice in execution plan."""
    
    order_id: str
    market_id: str
    outcome_id: str
    side: str  # "BUY" or "SELL"
    size: Decimal
    order_type: str  # "LIMIT", "MARKET", "ICEBERG"
    limit_price: Optional[Decimal]
    display_size: Optional[Decimal]  # For iceberg orders
    scheduled_time: datetime
    urgency: ExecutionUrgency


@dataclass
class ExecutionPlan:
    """Complete execution plan for a trade."""
    
    plan_id: str
    market_id: str
    outcome_id: str
    total_size: Decimal
    side: str
    urgency: ExecutionUrgency
    algorithm: ExecutionAlgorithm
    orders: list[ExecutionOrder]
    estimated_duration: timedelta
    estimated_slippage_pct: Decimal
    created_at: datetime


class AdaptiveArbitrageExecutor:
    """
    Optimal execution for arbitrage trading.
    
    Key insight: Market orders cause 0.5-2% slippage, but arbitrage edges are only 1-3%.
    Smart execution can double effective edge by reducing slippage from 1% to 0.2-0.4%.
    
    Strategies by urgency:
    - HIGH: Informed traders detected, fast-decaying edge
      → 70% immediate, 30% over 30 seconds
      → Accept 0.3% slippage
    
    - MEDIUM: Statistical arbitrage, medium-decaying edge
      → 40% immediate, 60% over 90 seconds
      → Target < 0.15% slippage
    
    - LOW: Correlation arbitrage, slow-decaying edge
      → 100% passive (limit orders)
      → Target 0% slippage (maker rebate)
    
    Example:
        ```python
        executor = AdaptiveArbitrageExecutor()
        
        plan = executor.create_execution_plan(
            market_id="market_123",
            outcome_id="outcome_456",
            side="BUY",
            size=Decimal("1000"),
            urgency=ExecutionUrgency.MEDIUM,
            current_price=Decimal("0.55"),
            liquidity_depth=Decimal("50000"),
        )
        
        # Execute plan
        for order in plan.orders:
            # Execute order at scheduled_time
            pass
        ```
    """
    
    def __init__(
        self,
        min_order_size: Decimal = Decimal("10"),  # Minimum order size
        max_order_slices: int = 10,  # Maximum number of order slices
    ):
        """
        Initialize adaptive executor.
        
        Args:
            min_order_size: Minimum size per order slice.
            max_order_slices: Maximum number of slices to split order into.
        """
        self.min_order_size = min_order_size
        self.max_order_slices = max_order_slices
    
    def create_execution_plan(
        self,
        market_id: str,
        outcome_id: str,
        side: str,
        size: Decimal,
        urgency: ExecutionUrgency,
        current_price: Decimal,
        liquidity_depth: Optional[Decimal] = None,
        volume_rate: Optional[Decimal] = None,  # Volume per minute
    ) -> ExecutionPlan:
        """
        Create optimal execution plan based on urgency and market conditions.
        
        Args:
            market_id: Market identifier.
            outcome_id: Outcome identifier.
            side: "BUY" or "SELL".
            size: Total size to execute.
            urgency: Execution urgency level.
            current_price: Current market price.
            liquidity_depth: Available liquidity at current price.
            volume_rate: Market volume per minute (optional).
        
        Returns:
            ExecutionPlan with optimal order slicing and timing.
        """
        # Select execution config based on urgency
        config = self._get_execution_config(
            urgency=urgency,
            size=size,
            liquidity_depth=liquidity_depth,
        )
        
        # Generate order slices
        orders = self._generate_order_slices(
            market_id=market_id,
            outcome_id=outcome_id,
            side=side,
            size=size,
            current_price=current_price,
            config=config,
        )
        
        # Estimate execution metrics
        estimated_duration = timedelta(seconds=config.duration_seconds)
        estimated_slippage = self._estimate_slippage(
            size=size,
            liquidity_depth=liquidity_depth,
            config=config,
        )
        
        plan = ExecutionPlan(
            plan_id=f"exec_{market_id}_{datetime.now(timezone.utc).timestamp()}",
            market_id=market_id,
            outcome_id=outcome_id,
            total_size=size,
            side=side,
            urgency=urgency,
            algorithm=config.algorithm,
            orders=orders,
            estimated_duration=estimated_duration,
            estimated_slippage_pct=estimated_slippage,
            created_at=datetime.now(timezone.utc),
        )
        
        logger.info(
            "execution_plan_created",
            plan_id=plan.plan_id,
            market_id=market_id,
            size=str(size),
            urgency=urgency.value,
            algorithm=config.algorithm.value,
            num_orders=len(orders),
            estimated_duration_sec=config.duration_seconds,
            estimated_slippage_pct=str(estimated_slippage),
        )
        
        return plan
    
    def _get_execution_config(
        self,
        urgency: ExecutionUrgency,
        size: Decimal,
        liquidity_depth: Optional[Decimal],
    ) -> ExecutionConfig:
        """Get execution configuration based on urgency."""
        
        if urgency == ExecutionUrgency.HIGH:
            # Fast execution for closing arbitrage windows
            # Informed traders detected or fast-decaying edge
            return ExecutionConfig(
                urgency=urgency,
                algorithm=ExecutionAlgorithm.AGGRESSIVE,
                duration_seconds=30,  # 30 seconds
                participation_rate=Decimal("0.3"),  # 30% of volume
                display_size_pct=Decimal("0.5"),  # Show 50%
                max_slippage_pct=Decimal("0.003"),  # 0.3% max slippage
                aggressive_pct=Decimal("0.7"),  # 70% immediate
            )
        
        elif urgency == ExecutionUrgency.MEDIUM:
            # Balanced execution for statistical arbitrage
            return ExecutionConfig(
                urgency=urgency,
                algorithm=ExecutionAlgorithm.TWAP,
                duration_seconds=90,  # 90 seconds
                participation_rate=Decimal("0.15"),  # 15% of volume
                display_size_pct=Decimal("0.3"),  # Show 30%
                max_slippage_pct=Decimal("0.0015"),  # 0.15% max slippage
                aggressive_pct=Decimal("0.4"),  # 40% immediate
            )
        
        else:  # LOW
            # Patient execution for stable arbitrage
            return ExecutionConfig(
                urgency=urgency,
                algorithm=ExecutionAlgorithm.PASSIVE,
                duration_seconds=180,  # 3 minutes
                participation_rate=Decimal("0.1"),  # 10% of volume
                display_size_pct=Decimal("0.2"),  # Show 20%
                max_slippage_pct=Decimal("0.0005"),  # 0.05% max slippage
                aggressive_pct=Decimal("0.0"),  # 0% immediate (all passive)
            )
    
    def _generate_order_slices(
        self,
        market_id: str,
        outcome_id: str,
        side: str,
        size: Decimal,
        current_price: Decimal,
        config: ExecutionConfig,
    ) -> list[ExecutionOrder]:
        """Generate order slices based on execution config."""
        
        orders = []
        remaining_size = size
        
        # Aggressive portion (immediate execution)
        if config.aggressive_pct > 0:
            aggressive_size = size * config.aggressive_pct
            
            order = ExecutionOrder(
                order_id=f"order_{market_id}_{len(orders)}",
                market_id=market_id,
                outcome_id=outcome_id,
                side=side,
                size=aggressive_size,
                order_type="MARKET",
                limit_price=None,
                display_size=None,
                scheduled_time=datetime.now(timezone.utc),
                urgency=config.urgency,
            )
            orders.append(order)
            remaining_size -= aggressive_size
        
        # Passive portion (sliced over time)
        if remaining_size > 0:
            # Calculate number of slices
            num_slices = min(
                self.max_order_slices,
                max(1, int(remaining_size / self.min_order_size)),
            )
            
            slice_size = remaining_size / num_slices
            time_interval = config.duration_seconds / num_slices
            
            for i in range(num_slices):
                # Calculate scheduled time
                scheduled_time = datetime.now(timezone.utc) + timedelta(
                    seconds=time_interval * (i + 1)
                )
                
                # Determine order type
                if config.algorithm == ExecutionAlgorithm.PASSIVE:
                    order_type = "LIMIT"
                    # Place limit order slightly better than mid (to capture spread)
                    limit_price = current_price * Decimal("0.999") if side == "BUY" else current_price * Decimal("1.001")
                    display_size = slice_size
                    
                elif config.algorithm == ExecutionAlgorithm.ICEBERG:
                    order_type = "ICEBERG"
                    limit_price = current_price
                    display_size = slice_size * config.display_size_pct
                    
                else:  # TWAP or POV
                    order_type = "LIMIT"
                    limit_price = current_price
                    display_size = slice_size
                
                order = ExecutionOrder(
                    order_id=f"order_{market_id}_{len(orders)}",
                    market_id=market_id,
                    outcome_id=outcome_id,
                    side=side,
                    size=slice_size,
                    order_type=order_type,
                    limit_price=limit_price,
                    display_size=display_size,
                    scheduled_time=scheduled_time,
                    urgency=config.urgency,
                )
                orders.append(order)
        
        return orders
    
    def _estimate_slippage(
        self,
        size: Decimal,
        liquidity_depth: Optional[Decimal],
        config: ExecutionConfig,
    ) -> Decimal:
        """
        Estimate total slippage for execution plan.
        
        Slippage factors:
        - Order size vs liquidity depth
        - Execution algorithm
        - Urgency level
        """
        # Base slippage from urgency
        base_slippage = config.max_slippage_pct
        
        # Adjust for order size vs liquidity
        if liquidity_depth and liquidity_depth > 0:
            size_impact = (size / liquidity_depth) * Decimal("0.01")  # 1% impact per 100% of depth
            base_slippage += size_impact
        
        # Cap at maximum
        estimated_slippage = min(base_slippage, config.max_slippage_pct * Decimal("1.5"))
        
        return estimated_slippage


class UrgencyClassifier:
    """
    Classify execution urgency based on signal characteristics.
    
    Determines how fast arbitrage edge decays:
    - HIGH: Microstructure-driven (30-90 second half-life)
    - MEDIUM: Statistical probability (3-15 minute half-life)
    - LOW: Correlation/cross-platform (2-24 hour half-life)
    """
    
    def classify_urgency(
        self,
        signal_metadata: dict,
        arbitrage_type: str,
    ) -> ExecutionUrgency:
        """
        Classify execution urgency from signal metadata.
        
        Args:
            signal_metadata: Signal metadata dictionary.
            arbitrage_type: Type of arbitrage ("statistical", "correlation", etc.).
        
        Returns:
            ExecutionUrgency level.
        """
        # Check for microstructure signals
        has_orderbook_signal = signal_metadata.get("orderbook_signal_strength", 0) > 0.5
        informed_trading = signal_metadata.get("orderbook_informed_score", 0) > 0.7
        high_imbalance = abs(signal_metadata.get("orderbook_imbalance_ratio", 1.0)) > 3.0
        
        if has_orderbook_signal or informed_trading or high_imbalance:
            # Microstructure-driven: Fast decay, high urgency
            return ExecutionUrgency.HIGH
        
        # Check arbitrage type
        if arbitrage_type in ["microstructure", "latency", "orderbook"]:
            return ExecutionUrgency.HIGH
        elif arbitrage_type in ["statistical", "cross_platform"]:
            return ExecutionUrgency.MEDIUM
        elif arbitrage_type in ["correlation", "temporal"]:
            return ExecutionUrgency.LOW
        
        # Default: Medium urgency
        return ExecutionUrgency.MEDIUM
