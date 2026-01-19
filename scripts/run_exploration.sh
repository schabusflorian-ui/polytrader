#!/bin/bash
# Run data exploration analysis and generate report

set -e

echo "=== Data Exploration Analysis ==="
echo ""

# Activate virtual environment
if [ -d ".venv" ]; then
    source .venv/bin/activate
    echo "✓ Virtual environment activated"
else
    echo "⚠ Virtual environment not found, using system Python"
fi

echo ""
echo "Running full exploration analysis..."
echo "This may take a few minutes depending on data size..."
echo ""

# Run the exploration
python scripts/explore_data.py full \
    --output exploration_report.json \
    --correlation \
    --timeframe 1h \
    --days-back 30

echo ""
echo "=== Analysis Complete ==="
echo ""
echo "Report generated: exploration_report.json"
echo ""
echo "You can also generate reports in other formats:"
echo "  python scripts/explore_data.py full --output report.html --format html"
echo "  python scripts/explore_data.py full --output report.md --format markdown"
echo "  python scripts/explore_data.py full --output report.csv --format csv"
echo ""
