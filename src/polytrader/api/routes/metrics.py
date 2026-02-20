"""
Prometheus metrics endpoint.

Exposes metrics in Prometheus format for monitoring and alerting.
"""

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from polytrader.core.latency_tracker import get_latency_tracker
from polytrader.core.logging import get_logger
from polytrader.execution.polymarket.slippage_tracker import get_slippage_tracker
from polytrader.execution.polymarket.execution_quality import get_execution_quality_tracker
from polytrader.observability.metrics import get_metrics_registry
from polytrader.risk.polymarket.drawdown_protection import DrawdownProtection

logger = get_logger(__name__)
router = APIRouter()


@router.get("/metrics", response_class=PlainTextResponse)
async def prometheus_metrics():
    """Export metrics in Prometheus format.
    
    Returns:
        Plain text response with Prometheus metrics.
    """
    lines = []
    
    # Latency metrics
    latency_tracker = get_latency_tracker()
    latency_measurements = latency_tracker.get_recent_measurements(limit=1000)
    
    if latency_measurements:
        # Group by operation
        operations = {}
        for m in latency_measurements:
            if m.operation_name not in operations:
                operations[m.operation_name] = []
            operations[m.operation_name].append(m.latency_ms)
        
        for op_name, latencies in operations.items():
            if latencies:
                avg_latency = sum(latencies) / len(latencies)
                p95_latency = latency_tracker.get_p95_latency(op_name)
                p99_latency = latency_tracker.get_p99_latency(op_name)
                
                lines.append(f'# TYPE polytrader_latency_seconds histogram')
                lines.append(f'polytrader_latency_seconds{{operation="{op_name}",quantile="0.5"}} {avg_latency / 1000.0}')
                lines.append(f'polytrader_latency_seconds{{operation="{op_name}",quantile="0.95"}} {p95_latency / 1000.0}')
                lines.append(f'polytrader_latency_seconds{{operation="{op_name}",quantile="0.99"}} {p99_latency / 1000.0}')
                lines.append(f'polytrader_latency_seconds_sum{{operation="{op_name}"}} {sum(latencies) / 1000.0}')
                lines.append(f'polytrader_latency_seconds_count{{operation="{op_name}"}} {len(latencies)}')
        
        # Component-level latency
        component_ops = {}
        for m in latency_measurements:
            if m.component:
                key = f"{m.operation_name}_{m.component}"
                if key not in component_ops:
                    component_ops[key] = []
                component_ops[key].append(m.latency_ms)
        
        for key, latencies in component_ops.items():
            op_name, component = key.rsplit("_", 1)
            avg_latency = sum(latencies) / len(latencies)
            lines.append(f'polytrader_component_latency_seconds{{operation="{op_name}",component="{component}"}} {avg_latency / 1000.0}')
    
    # Slippage metrics
    slippage_tracker = get_slippage_tracker()
    slippage_metrics = slippage_tracker.calculate_metrics()
    
    if slippage_metrics.total_trades > 0:
        lines.append(f'# TYPE polytrader_slippage_bps gauge')
        lines.append(f'polytrader_slippage_bps{{quantile="avg"}} {slippage_metrics.average_slippage_bps}')
        lines.append(f'polytrader_slippage_bps{{quantile="p50"}} {slippage_metrics.p50_slippage_bps}')
        lines.append(f'polytrader_slippage_bps{{quantile="p95"}} {slippage_metrics.p95_slippage_bps}')
        lines.append(f'polytrader_slippage_bps{{quantile="p99"}} {slippage_metrics.p99_slippage_bps}')
        lines.append(f'polytrader_slippage_bps{{quantile="max"}} {slippage_metrics.max_slippage_bps}')
        
        lines.append(f'# TYPE polytrader_slippage_trades counter')
        lines.append(f'polytrader_slippage_trades_total {slippage_metrics.total_trades}')
        lines.append(f'polytrader_slippage_trades_positive {slippage_metrics.positive_slippage_count}')
        lines.append(f'polytrader_slippage_trades_negative {slippage_metrics.negative_slippage_count}')
        
        # Slippage by market
        for market_id, avg_slippage in slippage_metrics.slippage_by_market.items():
            lines.append(f'polytrader_slippage_bps_by_market{{market_id="{market_id}"}} {avg_slippage}')
    
        # Execution quality metrics
        quality_tracker = get_execution_quality_tracker()
        quality_metrics = quality_tracker.calculate_metrics()
        
        if quality_metrics.total_orders > 0:
            lines.append(f'# TYPE polytrader_execution_quality gauge')
            lines.append(f'polytrader_execution_fill_rate {quality_metrics.fill_rate}')
            lines.append(f'polytrader_execution_full_fill_rate {quality_metrics.full_fill_rate}')
            lines.append(f'polytrader_execution_rejection_rate {quality_metrics.rejection_rate}')
            lines.append(f'polytrader_execution_partial_fill_rate {quality_metrics.partial_fill_rate}')
            lines.append(f'polytrader_execution_avg_fill_percentage {quality_metrics.average_fill_percentage}')
            
            lines.append(f'# TYPE polytrader_execution_time_to_fill gauge')
            lines.append(f'polytrader_execution_time_to_fill_ms{{quantile="avg"}} {quality_metrics.average_time_to_fill_ms}')
            lines.append(f'polytrader_execution_time_to_fill_ms{{quantile="p50"}} {quality_metrics.p50_time_to_fill_ms}')
            lines.append(f'polytrader_execution_time_to_fill_ms{{quantile="p95"}} {quality_metrics.p95_time_to_fill_ms}')
            lines.append(f'polytrader_execution_time_to_fill_ms{{quantile="p99"}} {quality_metrics.p99_time_to_fill_ms}')
            
            lines.append(f'# TYPE polytrader_execution_orders counter')
            lines.append(f'polytrader_execution_orders_total {quality_metrics.total_orders}')
            lines.append(f'polytrader_execution_orders_filled {quality_metrics.filled_orders}')
            lines.append(f'polytrader_execution_orders_fully_filled {quality_metrics.fully_filled_orders}')
            lines.append(f'polytrader_execution_orders_partially_filled {quality_metrics.partially_filled_orders}')
            lines.append(f'polytrader_execution_orders_rejected {quality_metrics.rejected_orders}')
            lines.append(f'polytrader_execution_orders_cancelled {quality_metrics.cancelled_orders}')
            
            # Execution quality by market
            for market_id, market_metrics in quality_metrics.metrics_by_market.items():
                lines.append(f'polytrader_execution_fill_rate_by_market{{market_id="{market_id}"}} {market_metrics["fill_rate"]}')
        
        # Drawdown metrics (if available)
        # Note: Drawdown protection needs to be accessed from risk manager
        # For now, we'll expose a placeholder that can be populated
        lines.append(f'# TYPE polytrader_drawdown gauge')
        lines.append(f'polytrader_drawdown{{status="placeholder"}} 0')
    
    # Strategy performance metrics (from database)
    try:
        from polytrader.data.storage import get_database, StrategyPerformanceRepository, StrategyHealthRepository
        
        db = get_database()
        with db.session() as session:
            perf_repo = StrategyPerformanceRepository(session)
            health_repo = StrategyHealthRepository(session)
            
            # Performance metrics
            all_perf = perf_repo.get_all()
            for perf in all_perf:
                lines.append(f'# TYPE polytrader_strategy_performance gauge')
                lines.append(f'polytrader_strategy_total_signals{{strategy="{perf.strategy_name}"}} {perf.total_signals}')
                lines.append(f'polytrader_strategy_total_trades{{strategy="{perf.strategy_name}"}} {perf.total_trades}')
                lines.append(f'polytrader_strategy_profitable_trades{{strategy="{perf.strategy_name}"}} {perf.profitable_trades}')
                lines.append(f'polytrader_strategy_total_pnl{{strategy="{perf.strategy_name}"}} {float(perf.total_pnl) if perf.total_pnl else 0.0}')
                lines.append(f'polytrader_strategy_win_rate{{strategy="{perf.strategy_name}"}} {float(perf.win_rate) if perf.win_rate else 0.0}')
            
            # Health metrics
            all_health = health_repo.get_all()
            for health in all_health:
                lines.append(f'# TYPE polytrader_strategy_health gauge')
                lines.append(f'polytrader_strategy_health_status{{strategy="{health.strategy_name}",status="{health.status}"}} 1')
                lines.append(f'polytrader_strategy_total_executions{{strategy="{health.strategy_name}"}} {health.total_executions}')
                lines.append(f'polytrader_strategy_error_count{{strategy="{health.strategy_name}"}} {health.error_count}')
                lines.append(f'polytrader_strategy_success_count{{strategy="{health.strategy_name}"}} {health.success_count}')
                lines.append(f'polytrader_strategy_avg_latency_ms{{strategy="{health.strategy_name}"}} {float(health.average_latency_ms) if health.average_latency_ms else 0.0}')
                lines.append(f'polytrader_strategy_circuit_breaker_open{{strategy="{health.strategy_name}"}} {1 if health.circuit_open else 0}')
    except (ConnectionError, AttributeError, RuntimeError) as e:
        # Database not available - metrics collection continues without strategy metrics
        logger.debug("metrics_db_strategy_collection_failed", error=str(e))
    
    # Export metrics from metrics registry (new services)
    try:
        registry = get_metrics_registry()
        registry_metrics = registry.format_prometheus()
        if registry_metrics.strip():
            lines.append("\n# Metrics from new services")
            lines.append(registry_metrics)
        
        # Signal generation metrics
        signal_runs = registry.counter("polytrader_signal_generation_runs_total").get_all()
        if signal_runs:
            total_runs = sum(signal_runs.values())
            lines.append(f'# TYPE polytrader_signal_generation_runs_total counter')
            lines.append(f'polytrader_signal_generation_runs_total {total_runs}')
        
        signals_generated = registry.counter("polytrader_signals_generated_total").get_all()
        if signals_generated:
            total_signals = sum(signals_generated.values())
            lines.append(f'# TYPE polytrader_signals_generated_total counter')
            lines.append(f'polytrader_signals_generated_total {total_signals}')
        
        markets_analyzed = registry.gauge("polytrader_markets_analyzed").get_all()
        if markets_analyzed:
            total_markets = sum(markets_analyzed.values())
            lines.append(f'# TYPE polytrader_markets_analyzed gauge')
            lines.append(f'polytrader_markets_analyzed {total_markets}')
        
        signal_rate = registry.gauge("polytrader_signal_generation_rate").get_all()
        if signal_rate:
            avg_rate = sum(signal_rate.values()) / len(signal_rate) if signal_rate else 0.0
            lines.append(f'# TYPE polytrader_signal_generation_rate gauge')
            lines.append(f'polytrader_signal_generation_rate {avg_rate}')
    except (AttributeError, KeyError, RuntimeError) as e:
        # Metrics registry not available - continues without registry metrics
        logger.debug("metrics_registry_collection_failed", error=str(e))
    
    return "\n".join(lines) + "\n"
