"""
Agent vs Whale Performance Benchmark.

Compares agent/strategy performance against top traders (whales) on Polymarket.
This provides a concrete benchmark: "Are our agents better than the best traders?"

Key metrics:
- Alpha vs whale median: Agent return minus median whale return
- Market overlap: What % of whale markets did agent trade?
- Timing comparison: Did agent enter/exit before or after whales?
- Win rate comparison: Agent win rate vs whale win rate
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.subgraph_client import (
    PolymarketSubgraphClient,
    UserPositionPnL,
    get_subgraph_client,
)
from polytrader.data.storage import Database

logger = get_logger(__name__)


# ============================================================================
# Data Models
# ============================================================================


@dataclass
class WhaleBenchmarkStats:
    """Aggregated whale performance statistics for benchmarking."""
    
    num_whales: int
    """Number of whales in the benchmark set."""
    
    median_pnl: Decimal
    """Median realized P&L across whales."""
    
    mean_pnl: Decimal
    """Mean realized P&L across whales."""
    
    top_quartile_pnl: Decimal
    """75th percentile P&L (top 25% whale performance)."""
    
    median_roi: float
    """Median return on investment (P&L / volume)."""
    
    median_win_rate: float
    """Median estimated win rate."""
    
    total_volume: Decimal
    """Total volume traded by benchmark whales."""
    
    markets_traded: set[str]
    """Set of token IDs traded by whales."""


@dataclass
class MarketWhaleBenchmark:
    """Whale performance benchmark for a specific market."""
    
    token_id: str
    """Market token ID."""
    
    whale_count: int
    """Number of whales active in this market."""
    
    whale_total_pnl: Decimal
    """Total whale P&L in this market."""
    
    whale_avg_pnl: Decimal
    """Average whale P&L in this market."""
    
    whale_total_volume: Decimal
    """Total whale volume in this market."""
    
    whale_avg_entry_price: Optional[Decimal] = None
    """Weighted average whale entry price."""


@dataclass
class AgentBenchmarkResult:
    """Result of benchmarking an agent against whales."""
    
    agent_id: str
    """Agent/strategy identifier."""
    
    benchmark_period_start: datetime
    """Start of benchmark period."""
    
    benchmark_period_end: datetime
    """End of benchmark period."""
    
    # Agent metrics
    agent_pnl: Decimal
    """Agent realized P&L."""
    
    agent_volume: Decimal
    """Agent trading volume."""
    
    agent_roi: float
    """Agent return on investment."""
    
    agent_markets_traded: int
    """Number of markets agent traded."""
    
    # Whale benchmark metrics
    whale_benchmark: WhaleBenchmarkStats
    """Whale benchmark statistics."""
    
    # Comparison metrics
    alpha_vs_median: Decimal
    """Agent P&L minus whale median P&L."""
    
    alpha_vs_top_quartile: Decimal
    """Agent P&L minus top quartile whale P&L."""
    
    roi_vs_median: float
    """Agent ROI minus whale median ROI."""
    
    market_overlap_pct: float
    """% of whale markets that agent also traded."""
    
    markets_beat_whales: int
    """Number of markets where agent beat whale average."""
    
    markets_behind_whales: int
    """Number of markets where agent underperformed whales."""
    
    # Category breakdown
    category_performance: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Performance breakdown by category (politics, crypto, etc.)."""
    
    # Interpretation
    outperforms_median: bool = False
    """True if agent beats whale median."""
    
    outperforms_top_quartile: bool = False
    """True if agent beats top 25% of whales."""


class PortfolioBenchmarkResult(BaseModel):
    """Result of benchmarking entire portfolio against whales."""
    
    benchmark_period_start: datetime
    benchmark_period_end: datetime
    
    # Portfolio metrics
    portfolio_pnl: Decimal
    portfolio_volume: Decimal
    portfolio_roi: float
    
    # Whale benchmark
    whale_median_pnl: Decimal
    whale_median_roi: float
    whale_count: int
    
    # Comparison
    alpha_vs_median: Decimal
    roi_vs_median: float
    
    # Per-strategy breakdown
    strategy_results: dict[str, AgentBenchmarkResult]
    
    # Summary
    strategies_beating_whales: int
    strategies_behind_whales: int
    
    class Config:
        arbitrary_types_allowed = True


# ============================================================================
# Benchmark Calculator
# ============================================================================


class AgentVsWhaleBenchmark:
    """Calculate performance benchmarks comparing agents to top traders.
    
    Usage:
        ```python
        benchmark = AgentVsWhaleBenchmark()
        
        # Benchmark a single agent
        result = await benchmark.benchmark_agent(
            agent_id="agent_01",
            start_date=datetime(2026, 1, 1),
            end_date=datetime(2026, 1, 31),
        )
        
        print(f"Agent alpha vs whale median: ${result.alpha_vs_median}")
        print(f"Outperforms whales: {result.outperforms_median}")
        
        # Benchmark entire portfolio
        portfolio_result = await benchmark.benchmark_portfolio()
        ```
    """
    
    def __init__(
        self,
        database: Optional[Database] = None,
        subgraph_client: Optional[PolymarketSubgraphClient] = None,
        min_whale_pnl: Decimal = Decimal("5000"),
        min_whale_positions: int = 10,
        whale_limit: int = 100,
    ):
        """Initialize benchmark calculator.
        
        Args:
            database: Database instance.
            subgraph_client: Subgraph client (creates from settings if None).
            min_whale_pnl: Minimum P&L to qualify as whale.
            min_whale_positions: Minimum positions to qualify as whale.
            whale_limit: Max whales to include in benchmark.
        """
        self._database = database
        self._subgraph_client = subgraph_client
        self.min_whale_pnl = min_whale_pnl
        self.min_whale_positions = min_whale_positions
        self.whale_limit = whale_limit
        
        # Cache whale data to avoid repeated queries
        self._whale_cache: Optional[dict[str, list[UserPositionPnL]]] = None
        self._whale_cache_timestamp: Optional[datetime] = None
        self._cache_ttl = timedelta(hours=1)
    
    @property
    def database(self) -> Database:
        """Get or create database instance."""
        if self._database is None:
            from polytrader.data.storage import get_database
            self._database = get_database()
        return self._database
    
    @property
    def subgraph_client(self) -> PolymarketSubgraphClient:
        """Get or create subgraph client."""
        if self._subgraph_client is None:
            self._subgraph_client = get_subgraph_client()
        return self._subgraph_client
    
    async def _get_whale_positions(self, force_refresh: bool = False) -> dict[str, list[UserPositionPnL]]:
        """Get whale positions from subgraph with caching.
        
        Args:
            force_refresh: Force refresh cache.
            
        Returns:
            Dict mapping whale address to their positions.
        """
        now = datetime.now(timezone.utc)
        
        # Check cache
        if (
            not force_refresh
            and self._whale_cache is not None
            and self._whale_cache_timestamp is not None
            and now - self._whale_cache_timestamp < self._cache_ttl
        ):
            logger.debug("using_cached_whale_data")
            return self._whale_cache
        
        logger.info("fetching_whale_positions", min_pnl=str(self.min_whale_pnl))
        
        # Discover top traders
        whale_addresses = await self.subgraph_client.discover_top_traders(
            min_trades=self.min_whale_positions,
            min_pnl=self.min_whale_pnl,
            limit=self.whale_limit,
        )
        
        logger.info("discovered_whales", count=len(whale_addresses))
        
        # Fetch positions for each whale
        whale_positions: dict[str, list[UserPositionPnL]] = {}
        
        for address in whale_addresses:
            try:
                positions = await self.subgraph_client.query_user_positions(address)
                if positions:
                    whale_positions[address] = positions
            except Exception as e:
                logger.warning("whale_position_fetch_failed", address=address[:10], error=str(e))
                continue
        
        # Update cache
        self._whale_cache = whale_positions
        self._whale_cache_timestamp = now
        
        logger.info("whale_positions_fetched", whale_count=len(whale_positions))
        return whale_positions
    
    def _calculate_whale_benchmark(
        self,
        whale_positions: dict[str, list[UserPositionPnL]],
    ) -> WhaleBenchmarkStats:
        """Calculate aggregate whale benchmark statistics.
        
        Args:
            whale_positions: Dict of whale address to positions.
            
        Returns:
            WhaleBenchmarkStats with aggregate metrics.
        """
        whale_pnls: list[Decimal] = []
        whale_volumes: list[Decimal] = []
        whale_rois: list[float] = []
        whale_win_rates: list[float] = []
        all_markets: set[str] = set()
        
        for address, positions in whale_positions.items():
            total_pnl = sum(p.realized_pnl for p in positions)
            total_volume = sum(p.total_bought for p in positions)
            
            whale_pnls.append(total_pnl)
            whale_volumes.append(total_volume)
            
            if total_volume > 0:
                roi = float(total_pnl / total_volume)
                whale_rois.append(roi)
            
            # Estimate win rate from ROI
            if total_volume > 0:
                roi = float(total_pnl / total_volume)
                if roi > 0.5:
                    win_rate = 0.75
                elif roi > 0.2:
                    win_rate = 0.65
                elif roi > 0:
                    win_rate = 0.55
                else:
                    win_rate = 0.45
                whale_win_rates.append(win_rate)
            
            # Collect markets
            for p in positions:
                all_markets.add(p.token_id)
        
        # Sort for percentile calculations
        sorted_pnls = sorted(whale_pnls)
        sorted_rois = sorted(whale_rois) if whale_rois else [0.0]
        sorted_win_rates = sorted(whale_win_rates) if whale_win_rates else [0.5]
        
        n = len(sorted_pnls)
        
        # Calculate percentiles
        median_idx = n // 2
        top_quartile_idx = int(n * 0.75)
        
        median_pnl = sorted_pnls[median_idx] if sorted_pnls else Decimal(0)
        mean_pnl = sum(whale_pnls) / len(whale_pnls) if whale_pnls else Decimal(0)
        top_quartile_pnl = sorted_pnls[top_quartile_idx] if top_quartile_idx < n else median_pnl
        
        median_roi = sorted_rois[len(sorted_rois) // 2] if sorted_rois else 0.0
        median_win_rate = sorted_win_rates[len(sorted_win_rates) // 2] if sorted_win_rates else 0.5
        
        return WhaleBenchmarkStats(
            num_whales=len(whale_positions),
            median_pnl=median_pnl,
            mean_pnl=mean_pnl,
            top_quartile_pnl=top_quartile_pnl,
            median_roi=median_roi,
            median_win_rate=median_win_rate,
            total_volume=sum(whale_volumes),
            markets_traded=all_markets,
        )
    
    def _calculate_market_benchmarks(
        self,
        whale_positions: dict[str, list[UserPositionPnL]],
    ) -> dict[str, MarketWhaleBenchmark]:
        """Calculate per-market whale benchmarks.
        
        Args:
            whale_positions: Dict of whale address to positions.
            
        Returns:
            Dict of token_id to market benchmark.
        """
        market_data: dict[str, dict] = {}
        
        for address, positions in whale_positions.items():
            for pos in positions:
                token_id = pos.token_id
                
                if token_id not in market_data:
                    market_data[token_id] = {
                        "whale_count": 0,
                        "total_pnl": Decimal(0),
                        "total_volume": Decimal(0),
                        "entry_price_sum": Decimal(0),
                        "entry_price_weight": Decimal(0),
                    }
                
                market_data[token_id]["whale_count"] += 1
                market_data[token_id]["total_pnl"] += pos.realized_pnl
                market_data[token_id]["total_volume"] += pos.total_bought
                
                if pos.avg_price > 0 and pos.amount > 0:
                    market_data[token_id]["entry_price_sum"] += pos.avg_price * pos.amount
                    market_data[token_id]["entry_price_weight"] += pos.amount
        
        benchmarks = {}
        for token_id, data in market_data.items():
            avg_entry = None
            if data["entry_price_weight"] > 0:
                avg_entry = data["entry_price_sum"] / data["entry_price_weight"]
            
            benchmarks[token_id] = MarketWhaleBenchmark(
                token_id=token_id,
                whale_count=data["whale_count"],
                whale_total_pnl=data["total_pnl"],
                whale_avg_pnl=data["total_pnl"] / data["whale_count"] if data["whale_count"] > 0 else Decimal(0),
                whale_total_volume=data["total_volume"],
                whale_avg_entry_price=avg_entry,
            )
        
        return benchmarks
    
    async def _get_agent_performance(
        self,
        agent_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> dict[str, Any]:
        """Get agent performance from database.
        
        Args:
            agent_id: Agent/strategy identifier.
            start_date: Start of period.
            end_date: End of period.
            
        Returns:
            Dict with agent performance data.
        """
        from sqlalchemy import and_, select, func
        from polytrader.data.storage.models import TradeModel, PositionModel
        
        with self.database.session() as session:
            # Get trades
            trade_stmt = select(TradeModel).where(
                and_(
                    TradeModel.strategy_id == agent_id,
                    TradeModel.timestamp >= start_date,
                    TradeModel.timestamp <= end_date,
                )
            )
            trades = list(session.execute(trade_stmt).scalars())
            
            # Get positions
            position_stmt = select(PositionModel).where(
                PositionModel.strategy_id == agent_id
            )
            positions = list(session.execute(position_stmt).scalars())
            
            # Calculate metrics
            total_pnl = Decimal(0)
            total_volume = Decimal(0)
            markets_traded: set[str] = set()
            market_pnls: dict[str, Decimal] = {}
            
            for trade in trades:
                if trade.fee:
                    total_pnl -= trade.fee
                if trade.quantity and trade.price:
                    total_volume += abs(trade.quantity * trade.price)
                if trade.market_id:
                    markets_traded.add(trade.market_id)
            
            for pos in positions:
                if pos.market_id:
                    markets_traded.add(pos.market_id)
                    
                    pnl = Decimal(0)
                    if pos.current_price and pos.entry_price and pos.quantity:
                        pnl = (pos.current_price - pos.entry_price) * pos.quantity
                    
                    if pos.market_id not in market_pnls:
                        market_pnls[pos.market_id] = Decimal(0)
                    market_pnls[pos.market_id] += pnl
                    total_pnl += pnl
            
            roi = float(total_pnl / total_volume) if total_volume > 0 else 0.0
            
            return {
                "total_pnl": total_pnl,
                "total_volume": total_volume,
                "roi": roi,
                "markets_traded": markets_traded,
                "market_pnls": market_pnls,
                "num_trades": len(trades),
                "num_positions": len(positions),
            }
    
    async def benchmark_agent(
        self,
        agent_id: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> AgentBenchmarkResult:
        """Benchmark an agent against whale performance.
        
        Args:
            agent_id: Agent/strategy identifier.
            start_date: Start of benchmark period (default: 30 days ago).
            end_date: End of benchmark period (default: now).
            
        Returns:
            AgentBenchmarkResult with comparison metrics.
        """
        if start_date is None:
            start_date = datetime.now(timezone.utc) - timedelta(days=30)
        if end_date is None:
            end_date = datetime.now(timezone.utc)
        
        logger.info(
            "benchmarking_agent",
            agent_id=agent_id,
            start=start_date.isoformat(),
            end=end_date.isoformat(),
        )
        
        # Get whale data
        whale_positions = await self._get_whale_positions()
        whale_benchmark = self._calculate_whale_benchmark(whale_positions)
        market_benchmarks = self._calculate_market_benchmarks(whale_positions)
        
        # Get agent data
        agent_data = await self._get_agent_performance(agent_id, start_date, end_date)
        
        # Calculate overlap and market-by-market comparison
        agent_markets = agent_data["markets_traded"]
        whale_markets = whale_benchmark.markets_traded
        
        overlap = agent_markets & whale_markets
        overlap_pct = len(overlap) / len(whale_markets) if whale_markets else 0.0
        
        # Compare performance on overlapping markets
        markets_beat = 0
        markets_behind = 0
        
        for market_id in overlap:
            agent_market_pnl = agent_data["market_pnls"].get(market_id, Decimal(0))
            whale_market_benchmark = market_benchmarks.get(market_id)
            
            if whale_market_benchmark:
                if agent_market_pnl > whale_market_benchmark.whale_avg_pnl:
                    markets_beat += 1
                else:
                    markets_behind += 1
        
        # Calculate alpha
        alpha_vs_median = agent_data["total_pnl"] - whale_benchmark.median_pnl
        alpha_vs_top = agent_data["total_pnl"] - whale_benchmark.top_quartile_pnl
        roi_vs_median = agent_data["roi"] - whale_benchmark.median_roi
        
        result = AgentBenchmarkResult(
            agent_id=agent_id,
            benchmark_period_start=start_date,
            benchmark_period_end=end_date,
            agent_pnl=agent_data["total_pnl"],
            agent_volume=agent_data["total_volume"],
            agent_roi=agent_data["roi"],
            agent_markets_traded=len(agent_markets),
            whale_benchmark=whale_benchmark,
            alpha_vs_median=alpha_vs_median,
            alpha_vs_top_quartile=alpha_vs_top,
            roi_vs_median=roi_vs_median,
            market_overlap_pct=overlap_pct,
            markets_beat_whales=markets_beat,
            markets_behind_whales=markets_behind,
            outperforms_median=alpha_vs_median > 0,
            outperforms_top_quartile=alpha_vs_top > 0,
        )
        
        logger.info(
            "agent_benchmark_complete",
            agent_id=agent_id,
            alpha_vs_median=float(alpha_vs_median),
            outperforms_median=result.outperforms_median,
            markets_beat=markets_beat,
            markets_behind=markets_behind,
        )
        
        return result
    
    async def benchmark_portfolio(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> PortfolioBenchmarkResult:
        """Benchmark entire portfolio against whales.
        
        Args:
            start_date: Start of benchmark period.
            end_date: End of benchmark period.
            
        Returns:
            PortfolioBenchmarkResult with portfolio-level comparison.
        """
        if start_date is None:
            start_date = datetime.now(timezone.utc) - timedelta(days=30)
        if end_date is None:
            end_date = datetime.now(timezone.utc)
        
        logger.info("benchmarking_portfolio", start=start_date.isoformat())
        
        # Get whale benchmark
        whale_positions = await self._get_whale_positions()
        whale_benchmark = self._calculate_whale_benchmark(whale_positions)
        
        # Get all strategies from database
        from sqlalchemy import select, distinct
        from polytrader.data.storage.models import TradeModel
        
        with self.database.session() as session:
            stmt = select(distinct(TradeModel.strategy_id)).where(
                TradeModel.strategy_id.isnot(None)
            )
            strategy_ids = [row[0] for row in session.execute(stmt).fetchall()]
        
        # Benchmark each strategy
        strategy_results: dict[str, AgentBenchmarkResult] = {}
        total_pnl = Decimal(0)
        total_volume = Decimal(0)
        
        for strategy_id in strategy_ids:
            try:
                result = await self.benchmark_agent(strategy_id, start_date, end_date)
                strategy_results[strategy_id] = result
                total_pnl += result.agent_pnl
                total_volume += result.agent_volume
            except Exception as e:
                logger.warning("strategy_benchmark_failed", strategy_id=strategy_id, error=str(e))
                continue
        
        portfolio_roi = float(total_pnl / total_volume) if total_volume > 0 else 0.0
        
        strategies_beating = sum(1 for r in strategy_results.values() if r.outperforms_median)
        strategies_behind = len(strategy_results) - strategies_beating
        
        result = PortfolioBenchmarkResult(
            benchmark_period_start=start_date,
            benchmark_period_end=end_date,
            portfolio_pnl=total_pnl,
            portfolio_volume=total_volume,
            portfolio_roi=portfolio_roi,
            whale_median_pnl=whale_benchmark.median_pnl,
            whale_median_roi=whale_benchmark.median_roi,
            whale_count=whale_benchmark.num_whales,
            alpha_vs_median=total_pnl - whale_benchmark.median_pnl,
            roi_vs_median=portfolio_roi - whale_benchmark.median_roi,
            strategy_results=strategy_results,
            strategies_beating_whales=strategies_beating,
            strategies_behind_whales=strategies_behind,
        )
        
        logger.info(
            "portfolio_benchmark_complete",
            total_pnl=float(total_pnl),
            alpha_vs_median=float(result.alpha_vs_median),
            strategies_beating=strategies_beating,
            strategies_behind=strategies_behind,
        )
        
        return result
    
    async def close(self):
        """Close resources."""
        if self._subgraph_client:
            await self._subgraph_client.close()


# ============================================================================
# Convenience Functions
# ============================================================================


async def benchmark_agent(
    agent_id: str,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> AgentBenchmarkResult:
    """Quick benchmark for a single agent.
    
    Args:
        agent_id: Agent/strategy identifier.
        start_date: Start of period.
        end_date: End of period.
        
    Returns:
        AgentBenchmarkResult.
    """
    benchmark = AgentVsWhaleBenchmark()
    try:
        return await benchmark.benchmark_agent(agent_id, start_date, end_date)
    finally:
        await benchmark.close()


async def benchmark_portfolio(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> PortfolioBenchmarkResult:
    """Quick benchmark for entire portfolio.
    
    Args:
        start_date: Start of period.
        end_date: End of period.
        
    Returns:
        PortfolioBenchmarkResult.
    """
    benchmark = AgentVsWhaleBenchmark()
    try:
        return await benchmark.benchmark_portfolio(start_date, end_date)
    finally:
        await benchmark.close()
