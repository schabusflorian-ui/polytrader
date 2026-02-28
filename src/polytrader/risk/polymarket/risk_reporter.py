"""
Risk Reporter.

Generates risk reports in various formats (JSON, CSV, HTML, Markdown).
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.risk_auditor import RiskAuditReport
from polytrader.risk.polymarket.risk_monitor import RiskMetrics

logger = get_logger(__name__)


class RiskReporter:
    """Risk report generator.

    Generates risk reports in various formats for analysis and monitoring.
    """

    def generate_daily_summary(
        self,
        metrics: RiskMetrics,
        audit_report: Optional[RiskAuditReport] = None,
    ) -> dict:
        """Generate daily risk summary.

        Args:
            metrics: Current risk metrics.
            audit_report: Optional audit report.

        Returns:
            Dictionary with daily summary.
        """
        summary = {
            "date": datetime.now(timezone.utc).date().isoformat(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "risk_metrics": {
                "portfolio_exposure": str(metrics.portfolio_exposure),
                "portfolio_exposure_pct": metrics.portfolio_exposure_pct,
                "current_drawdown": metrics.current_drawdown,
                "drawdown_status": metrics.drawdown_status,
                "account_equity": str(metrics.account_equity),
                "position_count": metrics.position_count,
            },
            "category_exposures": {
                category: str(exposure) for category, exposure in metrics.category_exposures.items()
            },
            "risk_limit_utilization": metrics.risk_limit_utilization,
        }

        if audit_report:
            summary["audit"] = {
                "compliance_score": audit_report.compliance_score,
                "total_violations": audit_report.total_violations,
                "critical_violations": audit_report.critical_violations,
                "warning_violations": audit_report.warning_violations,
                "total_positions_checked": audit_report.total_positions_checked,
            }

        return summary

    def generate_json_report(
        self,
        metrics: RiskMetrics,
        audit_report: Optional[RiskAuditReport] = None,
    ) -> str:
        """Generate JSON risk report.

        Args:
            metrics: Risk metrics.
            audit_report: Optional audit report.

        Returns:
            JSON string.
        """
        report = {
            "report_type": "risk_report",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "metrics": {
                "timestamp": metrics.timestamp.isoformat(),
                "portfolio_exposure": str(metrics.portfolio_exposure),
                "portfolio_exposure_pct": metrics.portfolio_exposure_pct,
                "current_drawdown": metrics.current_drawdown,
                "drawdown_status": metrics.drawdown_status,
                "account_equity": str(metrics.account_equity),
                "position_count": metrics.position_count,
                "category_exposures": {
                    category: str(exposure)
                    for category, exposure in metrics.category_exposures.items()
                },
                "risk_limit_utilization": metrics.risk_limit_utilization,
            },
        }

        if audit_report:
            report["audit"] = {
                "audit_time": audit_report.audit_time.isoformat(),
                "compliance_score": audit_report.compliance_score,
                "total_violations": audit_report.total_violations,
                "critical_violations": audit_report.critical_violations,
                "warning_violations": audit_report.warning_violations,
                "total_positions_checked": audit_report.total_positions_checked,
                "findings": [
                    {
                        "type": f.type,
                        "severity": f.severity,
                        "description": f.description,
                        "position_id": f.position_id,
                        "market_id": f.market_id,
                        "limit_exceeded": f.limit_exceeded,
                        "actual_value": str(f.actual_value) if f.actual_value else None,
                        "limit_value": str(f.limit_value) if f.limit_value else None,
                        "recommendation": f.recommendation,
                    }
                    for f in audit_report.findings
                ],
            }

        return json.dumps(report, indent=2)

    def generate_csv_report(
        self,
        metrics: RiskMetrics,
        audit_report: Optional[RiskAuditReport] = None,
    ) -> str:
        """Generate CSV risk report.

        Args:
            metrics: Risk metrics.
            audit_report: Optional audit report.

        Returns:
            CSV string.
        """
        output = StringIO()
        writer = csv.writer(output)

        # Header
        writer.writerow(["Risk Report", datetime.now(timezone.utc).isoformat()])
        writer.writerow([])

        # Metrics section
        writer.writerow(["Risk Metrics"])
        writer.writerow(["Metric", "Value"])
        writer.writerow(["Portfolio Exposure", str(metrics.portfolio_exposure)])
        writer.writerow(["Portfolio Exposure %", f"{metrics.portfolio_exposure_pct:.2%}"])
        writer.writerow(["Current Drawdown", f"{metrics.current_drawdown:.2%}"])
        writer.writerow(["Drawdown Status", metrics.drawdown_status])
        writer.writerow(["Account Equity", str(metrics.account_equity)])
        writer.writerow(["Position Count", metrics.position_count])
        writer.writerow([])

        # Category exposures
        if metrics.category_exposures:
            writer.writerow(["Category Exposures"])
            writer.writerow(["Category", "Exposure"])
            for category, exposure in metrics.category_exposures.items():
                writer.writerow([category, str(exposure)])
            writer.writerow([])

        # Audit section
        if audit_report:
            writer.writerow(["Audit Results"])
            writer.writerow(["Compliance Score", f"{audit_report.compliance_score:.2%}"])
            writer.writerow(["Total Violations", audit_report.total_violations])
            writer.writerow(["Critical Violations", audit_report.critical_violations])
            writer.writerow(["Warning Violations", audit_report.warning_violations])
            writer.writerow(["Positions Checked", audit_report.total_positions_checked])
            writer.writerow([])

            # Findings
            if audit_report.findings:
                writer.writerow(["Findings"])
                writer.writerow(
                    [
                        "Type",
                        "Severity",
                        "Description",
                        "Position ID",
                        "Market ID",
                        "Limit Exceeded",
                        "Actual Value",
                        "Limit Value",
                        "Recommendation",
                    ]
                )
                for finding in audit_report.findings:
                    writer.writerow(
                        [
                            finding.type,
                            finding.severity,
                            finding.description,
                            finding.position_id or "",
                            finding.market_id or "",
                            finding.limit_exceeded or "",
                            str(finding.actual_value) if finding.actual_value else "",
                            str(finding.limit_value) if finding.limit_value else "",
                            finding.recommendation or "",
                        ]
                    )

        return output.getvalue()

    def generate_markdown_report(
        self,
        metrics: RiskMetrics,
        audit_report: Optional[RiskAuditReport] = None,
    ) -> str:
        """Generate Markdown risk report.

        Args:
            metrics: Risk metrics.
            audit_report: Optional audit report.

        Returns:
            Markdown string.
        """
        lines = []
        lines.append("# Risk Report")
        lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
        lines.append("")

        # Metrics section
        lines.append("## Risk Metrics")
        lines.append("")
        lines.append(f"- **Portfolio Exposure**: {metrics.portfolio_exposure}")
        lines.append(f"- **Portfolio Exposure %**: {metrics.portfolio_exposure_pct:.2%}")
        lines.append(f"- **Current Drawdown**: {metrics.current_drawdown:.2%}")
        lines.append(f"- **Drawdown Status**: {metrics.drawdown_status}")
        lines.append(f"- **Account Equity**: {metrics.account_equity}")
        lines.append(f"- **Position Count**: {metrics.position_count}")
        lines.append("")

        # Category exposures
        if metrics.category_exposures:
            lines.append("## Category Exposures")
            lines.append("")
            for category, exposure in metrics.category_exposures.items():
                lines.append(f"- **{category}**: {exposure}")
            lines.append("")

        # Risk limit utilization
        if metrics.risk_limit_utilization:
            lines.append("## Risk Limit Utilization")
            lines.append("")
            for limit, utilization in metrics.risk_limit_utilization.items():
                lines.append(f"- **{limit}**: {utilization:.2%}")
            lines.append("")

        # Audit section
        if audit_report:
            lines.append("## Audit Results")
            lines.append("")
            lines.append(f"- **Compliance Score**: {audit_report.compliance_score:.2%}")
            lines.append(f"- **Total Violations**: {audit_report.total_violations}")
            lines.append(f"- **Critical Violations**: {audit_report.critical_violations}")
            lines.append(f"- **Warning Violations**: {audit_report.warning_violations}")
            lines.append(f"- **Positions Checked**: {audit_report.total_positions_checked}")
            lines.append("")

            # Findings
            if audit_report.findings:
                lines.append("### Findings")
                lines.append("")
                lines.append("| Type | Severity | Description | Position ID | Market ID | Limit | Actual | Limit Value | Recommendation |")
                lines.append("|------|----------|-------------|-------------|-----------|-------|--------|-------------|----------------|")

                for finding in audit_report.findings:
                    lines.append(
                        f"| {finding.type} | {finding.severity} | {finding.description} | "
                        f"{finding.position_id or ''} | {finding.market_id or ''} | "
                        f"{finding.limit_exceeded or ''} | {finding.actual_value or ''} | "
                        f"{finding.limit_value or ''} | {finding.recommendation or ''} |"
                    )
                lines.append("")

        return "\n".join(lines)

    def generate_html_report(
        self,
        metrics: RiskMetrics,
        audit_report: Optional[RiskAuditReport] = None,
    ) -> str:
        """Generate HTML risk report.

        Args:
            metrics: Risk metrics.
            audit_report: Optional audit report.

        Returns:
            HTML string.
        """
        html = []
        html.append("<!DOCTYPE html>")
        html.append("<html>")
        html.append("<head>")
        html.append("<title>Risk Report</title>")
        html.append("<style>")
        html.append("body { font-family: Arial, sans-serif; margin: 20px; }")
        html.append("h1, h2 { color: #333; }")
        html.append("table { border-collapse: collapse; width: 100%; margin: 20px 0; }")
        html.append("th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }")
        html.append("th { background-color: #f2f2f2; }")
        html.append(".critical { color: red; font-weight: bold; }")
        html.append(".warning { color: orange; }")
        html.append("</style>")
        html.append("</head>")
        html.append("<body>")
        html.append(f"<h1>Risk Report</h1>")
        html.append(f"<p>Generated: {datetime.now(timezone.utc).isoformat()}</p>")

        # Metrics section
        html.append("<h2>Risk Metrics</h2>")
        html.append("<ul>")
        html.append(f"<li><strong>Portfolio Exposure:</strong> {metrics.portfolio_exposure}</li>")
        html.append(
            f"<li><strong>Portfolio Exposure %:</strong> {metrics.portfolio_exposure_pct:.2%}</li>"
        )
        html.append(f"<li><strong>Current Drawdown:</strong> {metrics.current_drawdown:.2%}</li>")
        html.append(f"<li><strong>Drawdown Status:</strong> {metrics.drawdown_status}</li>")
        html.append(f"<li><strong>Account Equity:</strong> {metrics.account_equity}</li>")
        html.append(f"<li><strong>Position Count:</strong> {metrics.position_count}</li>")
        html.append("</ul>")

        # Audit section
        if audit_report:
            html.append("<h2>Audit Results</h2>")
            html.append("<ul>")
            html.append(
                f"<li><strong>Compliance Score:</strong> {audit_report.compliance_score:.2%}</li>"
            )
            html.append(f"<li><strong>Total Violations:</strong> {audit_report.total_violations}</li>")
            html.append(
                f"<li><strong>Critical Violations:</strong> {audit_report.critical_violations}</li>"
            )
            html.append(
                f"<li><strong>Warning Violations:</strong> {audit_report.warning_violations}</li>"
            )
            html.append("</ul>")

            if audit_report.findings:
                html.append("<h3>Findings</h3>")
                html.append("<table>")
                html.append(
                    "<tr><th>Type</th><th>Severity</th><th>Description</th><th>Position ID</th><th>Market ID</th><th>Limit</th><th>Actual</th><th>Limit Value</th><th>Recommendation</th></tr>"
                )

                for finding in audit_report.findings:
                    severity_class = finding.severity
                    html.append(
                        f"<tr class='{severity_class}'>"
                        f"<td>{finding.type}</td>"
                        f"<td>{finding.severity}</td>"
                        f"<td>{finding.description}</td>"
                        f"<td>{finding.position_id or ''}</td>"
                        f"<td>{finding.market_id or ''}</td>"
                        f"<td>{finding.limit_exceeded or ''}</td>"
                        f"<td>{finding.actual_value or ''}</td>"
                        f"<td>{finding.limit_value or ''}</td>"
                        f"<td>{finding.recommendation or ''}</td>"
                        f"</tr>"
                    )

                html.append("</table>")

        html.append("</body>")
        html.append("</html>")

        return "\n".join(html)
