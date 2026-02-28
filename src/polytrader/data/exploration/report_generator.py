"""
Report generator for data exploration results.

Generates reports in multiple formats:
- JSON (machine-readable)
- CSV (tabular data)
- HTML (human-readable)
- Markdown (documentation)
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ReportGenerator:
    """Generates reports in multiple formats."""

    def __init__(self) -> None:
        """Initialize report generator."""
        pass

    def generate_json(self, data: dict[str, Any], output_path: str | Path) -> None:
        """Generate JSON report.

        Args:
            data: Report data.
            output_path: Output file path.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

        logger.info("json_report_generated", path=str(output_path))

    def generate_csv(self, data: dict[str, Any], output_path: str | Path) -> None:
        """Generate CSV report with key metrics.

        Args:
            data: Report data.
            output_path: Output file path.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["Metric", "Value"])

            # Extract key metrics
            self._write_csv_metrics(writer, data)

        logger.info("csv_report_generated", path=str(output_path))

    def generate_html(self, data: dict[str, Any], output_path: str | Path) -> None:
        """Generate HTML report.

        Args:
            data: Report data.
            output_path: Output file path.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        html_content = self._generate_html_content(data)

        with open(output_path, "w") as f:
            f.write(html_content)

        logger.info("html_report_generated", path=str(output_path))

    def generate_markdown(self, data: dict[str, Any], output_path: str | Path) -> None:
        """Generate Markdown report.

        Args:
            data: Report data.
            output_path: Output file path.
        """
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        markdown_content = self._generate_markdown_content(data)

        with open(output_path, "w") as f:
            f.write(markdown_content)

        logger.info("markdown_report_generated", path=str(output_path))

    def _write_csv_metrics(self, writer: csv.writer, data: dict[str, Any], prefix: str = "") -> None:
        """Recursively write metrics to CSV.

        Args:
            writer: CSV writer.
            data: Data dictionary.
            prefix: Key prefix for nested data.
        """
        for key, value in data.items():
            full_key = f"{prefix}.{key}" if prefix else key

            if isinstance(value, dict):
                self._write_csv_metrics(writer, value, full_key)
            elif isinstance(value, (list, tuple)):
                if value and isinstance(value[0], dict):
                    # List of dictionaries - write count
                    writer.writerow([full_key, len(value)])
                else:
                    writer.writerow([full_key, str(value)])
            else:
                writer.writerow([full_key, str(value)])

    def _generate_html_content(self, data: dict[str, Any]) -> str:
        """Generate HTML content.

        Args:
            data: Report data.

        Returns:
            HTML content string.
        """
        timestamp = data.get("timestamp", datetime.now(timezone.utc).isoformat())

        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Data Exploration Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        h1 {{ color: #333; }}
        h2 {{ color: #666; margin-top: 30px; }}
        table {{ border-collapse: collapse; width: 100%; margin: 20px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background-color: #f2f2f2; }}
        .metric {{ margin: 10px 0; }}
        .value {{ font-weight: bold; color: #0066cc; }}
        pre {{ background-color: #f5f5f5; padding: 10px; overflow-x: auto; }}
    </style>
</head>
<body>
    <h1>Data Exploration Report</h1>
    <p><strong>Generated:</strong> {timestamp}</p>
"""

        # Add summary
        if "summary" in data:
            html += "<h2>Summary</h2>\n"
            summary = data["summary"]
            html += f"<p><strong>Total Markets:</strong> {summary.get('total_markets', 'N/A')}</p>\n"

        # Add structural observations
        if "structural_observations" in data:
            html += "<h2>Structural Observations</h2>\n<ul>\n"
            for obs in data["structural_observations"]:
                html += f"<li>{obs}</li>\n"
            html += "</ul>\n"

        # Add strategy recommendations
        if "strategy_recommendations" in data:
            html += "<h2>Strategy Recommendations</h2>\n<ul>\n"
            for rec in data["strategy_recommendations"]:
                html += f"<li>{rec}</li>\n"
            html += "</ul>\n"

        # Add detailed data as JSON
        html += "<h2>Detailed Data</h2>\n"
        html += f"<pre>{json.dumps(data, indent=2, default=str)}</pre>\n"

        html += """
</body>
</html>
"""

        return html

    def _generate_markdown_content(self, data: dict[str, Any]) -> str:
        """Generate Markdown content.

        Args:
            data: Report data.

        Returns:
            Markdown content string.
        """
        timestamp = data.get("timestamp", datetime.now(timezone.utc).isoformat())

        md = f"""# Data Exploration Report

**Generated:** {timestamp}

"""

        # Add summary
        if "summary" in data:
            md += "## Summary\n\n"
            summary = data["summary"]
            md += f"- **Total Markets:** {summary.get('total_markets', 'N/A')}\n\n"

        # Add structural observations
        if "structural_observations" in data:
            md += "## Structural Observations\n\n"
            for obs in data["structural_observations"]:
                md += f"- {obs}\n"
            md += "\n"

        # Add strategy recommendations
        if "strategy_recommendations" in data:
            md += "## Strategy Recommendations\n\n"
            for rec in data["strategy_recommendations"]:
                md += f"- {rec}\n"
            md += "\n"

        # Add detailed sections
        if "market_structure" in data:
            md += "## Market Structure\n\n"
            md += f"```json\n{json.dumps(data['market_structure'], indent=2, default=str)}\n```\n\n"

        if "statistics" in data:
            md += "## Statistical Analysis\n\n"
            md += f"```json\n{json.dumps(data['statistics'], indent=2, default=str)}\n```\n\n"

        if "patterns" in data:
            md += "## Pattern Detection\n\n"
            md += f"```json\n{json.dumps(data['patterns'], indent=2, default=str)}\n```\n\n"

        if "strategy_insights" in data:
            md += "## Strategy Insights\n\n"
            md += f"```json\n{json.dumps(data['strategy_insights'], indent=2, default=str)}\n```\n\n"

        return md
