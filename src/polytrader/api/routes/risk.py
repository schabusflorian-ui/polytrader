"""
Risk Management API endpoints.

Provides endpoints for risk monitoring, reporting, and compliance checking.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from polytrader.core.account_service import AccountService
from polytrader.data.storage import get_database
from polytrader.risk.polymarket.compliance_checker import ComplianceChecker
from polytrader.risk.polymarket.dynamic_limits import DynamicLimitAdjuster, RegimeDetector
from polytrader.risk.polymarket.liquidity_modeling import LiquidityModel
from polytrader.risk.polymarket.max_drawdown_protector import MaximumDrawdownProtector
from polytrader.risk.polymarket.performance_attribution import PerformanceAttributor
from polytrader.risk.polymarket.risk_auditor import RiskAuditor
from polytrader.risk.polymarket.risk_budgeting import RiskBudgetManager
from polytrader.risk.polymarket.risk_monitor import RiskMonitor
from polytrader.risk.polymarket.risk_policy import RiskPolicyManager
from polytrader.risk.polymarket.risk_reporter import RiskReporter

router = APIRouter()

# Global instances
_policy_manager: Optional[RiskPolicyManager] = None
_risk_monitor: Optional[RiskMonitor] = None
_risk_auditor: Optional[RiskAuditor] = None
_compliance_checker: Optional[ComplianceChecker] = None
_risk_reporter: Optional[RiskReporter] = None
_performance_attributor: Optional[PerformanceAttributor] = None
_risk_budget_manager: Optional[RiskBudgetManager] = None
_liquidity_model: Optional[LiquidityModel] = None
_dynamic_limit_adjuster: Optional[DynamicLimitAdjuster] = None


def get_policy_manager() -> RiskPolicyManager:
    """Get or create policy manager."""
    global _policy_manager
    if _policy_manager is None:
        _policy_manager = RiskPolicyManager()
    return _policy_manager


def get_risk_monitor() -> RiskMonitor:
    """Get or create risk monitor."""
    global _risk_monitor
    if _risk_monitor is None:
        database = get_database()
        account_service = AccountService(database=database)
        policy_manager = get_policy_manager()
        # API is read-only — no execution service needed for monitoring.
        drawdown_protector = MaximumDrawdownProtector(
            database=database, require_execution_service=False
        )
        _risk_monitor = RiskMonitor(
            policy_manager=policy_manager,
            drawdown_protector=drawdown_protector,
            account_service=account_service,
            database=database,
        )
    return _risk_monitor


def get_risk_auditor() -> RiskAuditor:
    """Get or create risk auditor."""
    global _risk_auditor
    if _risk_auditor is None:
        database = get_database()
        account_service = AccountService(database=database)
        policy_manager = get_policy_manager()
        _risk_auditor = RiskAuditor(
            policy_manager=policy_manager,
            account_service=account_service,
            database=database,
        )
    return _risk_auditor


def get_compliance_checker() -> ComplianceChecker:
    """Get or create compliance checker."""
    global _compliance_checker
    if _compliance_checker is None:
        database = get_database()
        account_service = AccountService(database=database)
        policy_manager = get_policy_manager()
        _compliance_checker = ComplianceChecker(
            policy_manager=policy_manager,
            account_service=account_service,
            database=database,
        )
    return _compliance_checker


def get_risk_reporter() -> RiskReporter:
    """Get or create risk reporter."""
    global _risk_reporter
    if _risk_reporter is None:
        _risk_reporter = RiskReporter()
    return _risk_reporter


def get_performance_attributor() -> PerformanceAttributor:
    """Get or create performance attributor."""
    global _performance_attributor
    if _performance_attributor is None:
        database = get_database()
        _performance_attributor = PerformanceAttributor(database=database)
    return _performance_attributor


def get_risk_budget_manager() -> RiskBudgetManager:
    """Get or create risk budget manager."""
    global _risk_budget_manager
    if _risk_budget_manager is None:
        database = get_database()
        _risk_budget_manager = RiskBudgetManager(database=database)
    return _risk_budget_manager


def get_liquidity_model() -> LiquidityModel:
    """Get or create liquidity model."""
    global _liquidity_model
    if _liquidity_model is None:
        _liquidity_model = LiquidityModel()
    return _liquidity_model


def get_dynamic_limit_adjuster() -> DynamicLimitAdjuster:
    """Get or create dynamic limit adjuster."""
    global _dynamic_limit_adjuster
    if _dynamic_limit_adjuster is None:
        policy_manager = get_policy_manager()
        _dynamic_limit_adjuster = DynamicLimitAdjuster(policy_manager=policy_manager)
    return _dynamic_limit_adjuster


@router.get("/status")
async def get_risk_status():
    """Get current risk status.

    Returns:
        Current risk metrics and status.
    """
    try:
        monitor = get_risk_monitor()
        metrics, alerts = monitor.monitor()

        return {
            "timestamp": metrics.timestamp.isoformat(),
            "portfolio_exposure": str(metrics.portfolio_exposure),
            "portfolio_exposure_pct": metrics.portfolio_exposure_pct,
            "current_drawdown": metrics.current_drawdown,
            "drawdown_status": metrics.drawdown_status,
            "account_equity": str(metrics.account_equity),
            "position_count": metrics.position_count,
            "category_exposures": {
                category: str(exposure) for category, exposure in metrics.category_exposures.items()
            },
            "risk_limit_utilization": metrics.risk_limit_utilization,
            "alerts": alerts,
        }
    except Exception as e:
        import traceback

        tb = traceback.format_exc()
        raise HTTPException(status_code=500, detail=f"Failed to get risk status: {str(e)}\n{tb}")


@router.get("/limits")
async def get_risk_limits():
    """Get current risk limits.

    Returns:
        Current risk policy limits.
    """
    try:
        policy = get_policy_manager().get_active_policy()

        return {
            "policy_id": policy.policy_id,
            "version": policy.version,
            "max_portfolio_exposure": str(policy.max_portfolio_exposure),
            "max_drawdown_threshold": policy.max_drawdown_threshold,
            "max_leverage": policy.max_leverage,
            "max_position_size": str(policy.max_position_size),
            "max_position_per_market": str(policy.max_position_per_market),
            "risk_per_trade": policy.risk_per_trade,
            "max_category_exposure": str(policy.max_category_exposure),
            "category_limits": {
                category: str(limit) for category, limit in policy.category_limits.items()
            },
            "min_liquidity_requirement": str(policy.min_liquidity_requirement),
            "max_liquidity_utilization": policy.max_liquidity_utilization,
            "min_account_equity": str(policy.min_account_equity),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get risk limits: {str(e)}")


@router.get("/exposure")
async def get_exposure():
    """Get current exposure breakdown.

    Returns:
        Exposure breakdown by category and total.
    """
    try:
        monitor = get_risk_monitor()
        metrics = monitor.get_current_metrics()

        return {
            "total_exposure": str(metrics.portfolio_exposure),
            "total_exposure_pct": metrics.portfolio_exposure_pct,
            "category_exposures": {
                category: str(exposure) for category, exposure in metrics.category_exposures.items()
            },
            "position_count": metrics.position_count,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get exposure: {str(e)}")


@router.get("/drawdown")
async def get_drawdown():
    """Get drawdown metrics.

    Returns:
        Current drawdown status and metrics.
    """
    try:
        monitor = get_risk_monitor()
        metrics = monitor.get_current_metrics()

        return {
            "current_drawdown": metrics.current_drawdown,
            "drawdown_status": metrics.drawdown_status,
            "account_equity": str(metrics.account_equity),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get drawdown: {str(e)}")


@router.get("/violations")
async def get_violations(
    limit: int = Query(10, ge=1, le=100, description="Maximum number of violations to return"),
):
    """Get recent risk violations.

    Args:
        limit: Maximum number of violations to return.

    Returns:
        List of recent violations.
    """
    try:
        auditor = get_risk_auditor()
        report = auditor.audit_system()

        # Get critical and warning violations
        violations = [
            {
                "type": finding.type,
                "severity": finding.severity,
                "description": finding.description,
                "position_id": finding.position_id,
                "market_id": finding.market_id,
                "limit_exceeded": finding.limit_exceeded,
                "actual_value": str(finding.actual_value) if finding.actual_value else None,
                "limit_value": str(finding.limit_value) if finding.limit_value else None,
                "recommendation": finding.recommendation,
            }
            for finding in report.findings[:limit]
        ]

        return {
            "total_violations": report.total_violations,
            "critical_violations": report.critical_violations,
            "warning_violations": report.warning_violations,
            "violations": violations,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get violations: {str(e)}")


@router.get("/compliance")
async def get_compliance():
    """Get compliance status.

    Returns:
        Current compliance status and score.
    """
    try:
        checker = get_compliance_checker()
        status = checker.check_compliance()
        score = checker.get_compliance_score()

        return {
            "compliant": status.compliant,
            "compliance_score": score,
            "violations": status.violations,
            "timestamp": status.timestamp.isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get compliance: {str(e)}")


@router.get("/audit")
async def get_audit_report(
    format: Optional[str] = Query("json", description="Report format: json, csv, markdown, html"),
):
    """Get risk audit report.

    Args:
        format: Report format (json, csv, markdown, html).

    Returns:
        Risk audit report in requested format.
    """
    try:
        auditor = get_risk_auditor()
        monitor = get_risk_monitor()
        reporter = get_risk_reporter()

        report = auditor.audit_system()
        metrics = monitor.get_current_metrics()

        if format == "json":
            return reporter.generate_json_report(metrics, report)
        elif format == "csv":
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse(
                reporter.generate_csv_report(metrics, report), media_type="text/csv"
            )
        elif format == "markdown":
            from fastapi.responses import PlainTextResponse

            return PlainTextResponse(
                reporter.generate_markdown_report(metrics, report), media_type="text/markdown"
            )
        elif format == "html":
            from fastapi.responses import HTMLResponse

            return HTMLResponse(reporter.generate_html_report(metrics, report))
        else:
            raise HTTPException(status_code=400, detail=f"Invalid format: {format}")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate audit report: {str(e)}")


@router.get("/performance/strategy/{strategy_id}")
async def get_strategy_performance(strategy_id: str):
    """Get performance attribution for a specific strategy.

    Args:
        strategy_id: Strategy identifier.

    Returns:
        Performance metrics and attribution.
    """
    try:
        attributor = get_performance_attributor()
        attribution = attributor.calculate_strategy_performance(strategy_id)

        return {
            "strategy_id": attribution.strategy_id,
            "metrics": {
                "total_pnl": str(attribution.metrics.total_pnl),
                "realized_pnl": str(attribution.metrics.realized_pnl),
                "unrealized_pnl": str(attribution.metrics.unrealized_pnl),
                "total_return": attribution.metrics.total_return,
                "sharpe_ratio": attribution.metrics.sharpe_ratio,
                "sortino_ratio": attribution.metrics.sortino_ratio,
                "calmar_ratio": attribution.metrics.calmar_ratio,
                "max_drawdown": attribution.metrics.max_drawdown,
                "win_rate": attribution.metrics.win_rate,
                "profit_factor": attribution.metrics.profit_factor,
                "num_trades": attribution.metrics.num_trades,
                "avg_trade_pnl": str(attribution.metrics.avg_trade_pnl),
                "volatility": attribution.metrics.volatility,
            },
            "market_contributions": {
                market: str(pnl) for market, pnl in attribution.market_contributions.items()
            },
            "category_contributions": {
                category: str(pnl) for category, pnl in attribution.category_contributions.items()
            },
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get strategy performance: {str(e)}"
        )


@router.get("/performance/portfolio")
async def get_portfolio_performance():
    """Get overall portfolio performance.

    Returns:
        Portfolio performance metrics.
    """
    try:
        attributor = get_performance_attributor()
        metrics = attributor.calculate_portfolio_performance()

        return {
            "total_pnl": str(metrics.total_pnl),
            "realized_pnl": str(metrics.realized_pnl),
            "unrealized_pnl": str(metrics.unrealized_pnl),
            "total_return": metrics.total_return,
            "sharpe_ratio": metrics.sharpe_ratio,
            "sortino_ratio": metrics.sortino_ratio,
            "calmar_ratio": metrics.calmar_ratio,
            "max_drawdown": metrics.max_drawdown,
            "win_rate": metrics.win_rate,
            "profit_factor": metrics.profit_factor,
            "num_trades": metrics.num_trades,
            "avg_trade_pnl": str(metrics.avg_trade_pnl),
            "volatility": metrics.volatility,
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get portfolio performance: {str(e)}"
        )


@router.get("/budgets")
async def get_risk_budgets():
    """Get current risk budget allocation.

    Returns:
        Risk budget allocation across strategies.
    """
    try:
        budget_manager = get_risk_budget_manager()

        if budget_manager.current_allocation is None:
            return {
                "total_capital": "0",
                "total_max_exposure": "0",
                "strategy_budgets": {},
            }

        allocation = budget_manager.update_utilization(budget_manager.current_allocation)

        return {
            "total_capital": str(allocation.total_capital),
            "total_max_exposure": str(allocation.total_max_exposure),
            "strategy_budgets": {
                strategy_id: {
                    "max_exposure": str(budget.max_exposure),
                    "max_var": str(budget.max_var),
                    "max_drawdown": budget.max_drawdown,
                    "max_leverage": budget.max_leverage,
                    "allocated_capital": str(budget.allocated_capital),
                    "current_exposure": str(budget.current_exposure),
                    "utilization_pct": budget.utilization_pct,
                }
                for strategy_id, budget in allocation.strategy_budgets.items()
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get risk budgets: {str(e)}")


@router.post("/budgets/allocate")
async def allocate_budgets(
    strategy_ids: list[str],
    total_capital: float,
    method: str = Query("equal", description="Allocation method: equal, performance, risk_parity"),
):
    """Allocate risk budgets across strategies.

    Args:
        strategy_ids: List of strategy IDs.
        total_capital: Total capital to allocate.
        method: Allocation method (equal, performance, risk_parity).

    Returns:
        New risk budget allocation.
    """
    try:
        from decimal import Decimal

        budget_manager = get_risk_budget_manager()
        capital = Decimal(str(total_capital))

        if method == "equal":
            allocation = budget_manager.create_equal_allocation(strategy_ids, capital)
        elif method == "performance":
            allocation = budget_manager.create_performance_weighted_allocation(strategy_ids, capital)
        elif method == "risk_parity":
            allocation = budget_manager.create_risk_parity_allocation(strategy_ids, capital)
        else:
            raise HTTPException(status_code=400, detail=f"Invalid allocation method: {method}")

        return {
            "total_capital": str(allocation.total_capital),
            "total_max_exposure": str(allocation.total_max_exposure),
            "method": method,
            "strategy_budgets": {
                strategy_id: {
                    "max_exposure": str(budget.max_exposure),
                    "allocated_capital": str(budget.allocated_capital),
                }
                for strategy_id, budget in allocation.strategy_budgets.items()
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to allocate budgets: {str(e)}")


@router.get("/regime")
async def get_market_regime(volatility: Optional[float] = Query(None, description="Current volatility")):
    """Get current market regime.

    Args:
        volatility: Current volatility (optional).

    Returns:
        Market regime and adjusted limits.
    """
    try:
        adjuster = get_dynamic_limit_adjuster()
        regime_metrics = adjuster.regime_detector.get_risk_regime(current_volatility=volatility)
        adjusted_limits = adjuster.get_adjusted_limits(volatility=volatility)

        return {
            "regime": regime_metrics.regime.value,
            "volatility": regime_metrics.volatility,
            "stress_score": regime_metrics.stress_score,
            "confidence": regime_metrics.confidence,
            "adjusted_limits": {
                "max_portfolio_exposure": str(adjusted_limits.max_portfolio_exposure),
                "max_position_size": str(adjusted_limits.max_position_size),
                "max_leverage": adjusted_limits.max_leverage,
                "risk_per_trade": adjusted_limits.risk_per_trade,
            },
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get market regime: {str(e)}")


# Correlation Monitoring Endpoints (Agent 11)

_correlation_monitor: Optional = None


def get_correlation_monitor():
    """Get or create correlation monitor service."""
    global _correlation_monitor
    if _correlation_monitor is None:
        from polytrader.risk.polymarket.kelly.config import KellyConfig
        from polytrader.risk.polymarket.kelly.correlation_monitor import CorrelationMonitorService

        config = KellyConfig()
        # Database will be lazily initialized when the service starts
        _correlation_monitor = CorrelationMonitorService(config, database=None)
    return _correlation_monitor


@router.get("/correlations")
async def get_correlations():
    """Get current correlation matrix summary.
    
    Returns:
        Correlation matrix metadata and statistics.
    """
    try:
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        last_update = monitor.get_last_update_time()
        
        if corr_matrix is None:
            return {
                "status": "no_data",
                "message": "Correlation matrix not yet computed",
                "last_update": None,
            }
        
        # Calculate statistics
        import numpy as np
        matrix = corr_matrix.matrix
        
        if matrix.size > 0:
            # Get off-diagonal elements
            n = matrix.shape[0]
            off_diag = matrix[~np.eye(n, dtype=bool)]
            
            mean_corr = float(off_diag.mean()) if len(off_diag) > 0 else 0.0
            max_corr = float(off_diag.max()) if len(off_diag) > 0 else 0.0
            min_corr = float(off_diag.min()) if len(off_diag) > 0 else 0.0
            
            # Count high correlations
            high_corr_threshold = 0.7
            high_corr_count = int(np.sum(np.abs(off_diag) >= high_corr_threshold))
        else:
            mean_corr = 0.0
            max_corr = 0.0
            min_corr = 0.0
            high_corr_count = 0
        
        return {
            "status": "ok",
            "num_markets": len(corr_matrix.bet_ids),
            "num_pairs": n * (n - 1) // 2 if matrix.size > 0 else 0,
            "mean_correlation": mean_corr,
            "max_correlation": max_corr,
            "min_correlation": min_corr,
            "high_correlation_pairs": high_corr_count,
            "high_correlation_threshold": high_corr_threshold,
            "last_update": last_update.isoformat() if last_update else None,
            "is_stale": monitor.is_cache_stale(),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get correlations: {str(e)}"
        )


@router.get("/correlations/matrix")
async def get_correlation_matrix():
    """Get full correlation matrix.
    
    Returns:
        Full correlation matrix with market IDs.
    """
    try:
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        
        if corr_matrix is None:
            raise HTTPException(
                status_code=404, detail="Correlation matrix not yet computed"
            )
        
        # Convert matrix to list of lists for JSON serialization
        matrix_list = corr_matrix.matrix.tolist()
        
        return {
            "market_ids": corr_matrix.bet_ids,
            "matrix": matrix_list,
            "last_updated": corr_matrix.last_updated.isoformat(),
            "decay_factor": corr_matrix.decay_factor,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get correlation matrix: {str(e)}"
        )


@router.post("/correlations/refresh")
async def refresh_correlations():
    """Force immediate correlation refresh.
    
    Returns:
        Status of refresh operation.
    """
    try:
        monitor = get_correlation_monitor()
        await monitor.force_refresh()
        
        return {
            "status": "ok",
            "message": "Correlations refreshed successfully",
            "timestamp": monitor.get_last_update_time().isoformat(),
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to refresh correlations: {str(e)}"
        )


@router.get("/correlations/pair/{market1_id}/{market2_id}")
async def get_pair_correlation(market1_id: str, market2_id: str):
    """Get correlation between two specific markets.
    
    Args:
        market1_id: First market ID.
        market2_id: Second market ID.
    
    Returns:
        Correlation coefficient between the two markets.
    """
    try:
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        
        if corr_matrix is None:
            raise HTTPException(
                status_code=404, detail="Correlation matrix not yet computed"
            )
        
        # Find indices
        try:
            idx1 = corr_matrix.bet_ids.index(market1_id)
            idx2 = corr_matrix.bet_ids.index(market2_id)
        except ValueError:
            raise HTTPException(
                status_code=404,
                detail=f"One or both markets not found in correlation matrix",
            )
        
        correlation = float(corr_matrix.matrix[idx1, idx2])
        
        return {
            "market1_id": market1_id,
            "market2_id": market2_id,
            "correlation": correlation,
            "abs_correlation": abs(correlation),
            "is_high_correlation": abs(correlation) >= 0.7,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get pair correlation: {str(e)}"
        )


# Systemic Risk Endpoints (Advanced Correlation Features)

@router.get("/systemic-risk/network")
async def get_systemic_risk_network():
    """Get systemic risk network data for visualization.
    
    Returns:
        Network data with nodes, links, and risk metrics.
    """
    try:
        from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
        
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        
        if corr_matrix is None:
            raise HTTPException(
                status_code=404, detail="Correlation matrix not yet computed"
            )
        
        # Build network
        analyzer = SystemicRiskAnalyzer()
        network = analyzer.build_correlation_network(
            markets=corr_matrix.bet_ids,
            correlation_matrix=corr_matrix.matrix,
        )
        
        # Calculate metrics
        importance = analyzer.calculate_systemic_importance(network)
        fragility = analyzer.calculate_network_fragility(network)
        clusters = analyzer.identify_vulnerability_clusters(network)
        critical_markets = analyzer.identify_critical_markets(network, top_n=10)
        
        # Convert network to JSON-serializable format
        nodes = [
            {
                "id": node,
                "importance": importance.get(node, 0.0),
                "label": node[:16] + "..." if len(node) > 16 else node,
            }
            for node in network.nodes()
        ]
        
        links = [
            {
                "source": u,
                "target": v,
                "correlation": float(data.get('correlation', 0.0)),
                "weight": float(data.get('weight', 0.0)),
            }
            for u, v, data in network.edges(data=True)
        ]
        
        return {
            "nodes": nodes,
            "links": links,
            "critical_markets": critical_markets,
            "fragility": fragility,
            "clusters": clusters,
            "network_stats": {
                "num_nodes": len(nodes),
                "num_edges": len(links),
                "density": fragility.get('density', 0.0),
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get systemic risk network: {str(e)}"
        )


@router.get("/systemic-risk/importance")
async def get_systemic_importance():
    """Get systemic importance scores for all markets.
    
    Returns:
        Dictionary mapping market_id -> importance_score.
    """
    try:
        from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
        
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        
        if corr_matrix is None:
            raise HTTPException(
                status_code=404, detail="Correlation matrix not yet computed"
            )
        
        # Build network and calculate importance
        analyzer = SystemicRiskAnalyzer()
        network = analyzer.build_correlation_network(
            markets=corr_matrix.bet_ids,
            correlation_matrix=corr_matrix.matrix,
        )
        
        importance = analyzer.calculate_systemic_importance(network)
        
        # Sort by importance (highest first)
        sorted_importance = sorted(
            importance.items(),
            key=lambda x: x[1],
            reverse=True,
        )
        
        return {
            "importance_scores": {k: v for k, v in sorted_importance},
            "threshold": analyzer.importance_threshold,
            "num_markets": len(importance),
            "high_importance_markets": [
                k for k, v in sorted_importance 
                if v > analyzer.importance_threshold
            ],
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get systemic importance: {str(e)}"
        )


@router.get("/systemic-risk/contagion/{market_id}")
async def get_contagion_analysis(market_id: str):
    """Get contagion risk analysis for a specific market.
    
    Args:
        market_id: Market ID to analyze.
    
    Returns:
        Contagion analysis including affected markets and risk score.
    """
    try:
        from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
        
        monitor = get_correlation_monitor()
        corr_matrix = monitor.get_cached_correlations()
        
        if corr_matrix is None:
            raise HTTPException(
                status_code=404, detail="Correlation matrix not yet computed"
            )
        
        if market_id not in corr_matrix.bet_ids:
            raise HTTPException(
                status_code=404, detail=f"Market {market_id} not found in correlation matrix"
            )
        
        # Build network
        analyzer = SystemicRiskAnalyzer()
        network = analyzer.build_correlation_network(
            markets=corr_matrix.bet_ids,
            correlation_matrix=corr_matrix.matrix,
        )
        
        # Detect contagion risk
        contagion = analyzer.detect_contagion_risk(network, market_id)
        
        # Get importance score
        importance = analyzer.calculate_systemic_importance(network)
        market_importance = importance.get(market_id, 0.0)
        
        return {
            "market_id": market_id,
            "importance_score": market_importance,
            "contagion_score": contagion['contagion_score'],
            "direct_contagion": contagion['direct_contagion'],
            "indirect_contagion": contagion['indirect_contagion'],
            "contagion_paths": contagion.get('contagion_paths', {}),
            "is_high_risk": contagion['contagion_score'] > analyzer.contagion_threshold,
            "threshold": analyzer.contagion_threshold,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get contagion analysis: {str(e)}"
        )
