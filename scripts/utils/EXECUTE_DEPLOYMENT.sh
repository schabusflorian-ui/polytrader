#!/bin/bash
#
# Execute Week 1-2 Deployment
# 
# This script runs the complete HRP deployment (shadow mode + paper trading)
#

set -e  # Exit on error

echo "========================================================================"
echo "HRP DEPLOYMENT - WEEK 1-2 EXECUTION"
echo "========================================================================"
echo ""

# Change to project directory
cd "$(dirname "$0")"
echo "📁 Working directory: $(pwd)"
echo ""

# Check Python version
echo "🐍 Checking Python version..."
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
echo "   Python version: $PYTHON_VERSION"

MAJOR=$(echo $PYTHON_VERSION | cut -d. -f1)
MINOR=$(echo $PYTHON_VERSION | cut -d. -f2)

if [ "$MAJOR" -lt 3 ] || ([ "$MAJOR" -eq 3 ] && [ "$MINOR" -lt 10 ]); then
    echo "   ⚠️  Warning: Python 3.10+ recommended (you have $PYTHON_VERSION)"
    echo "   Trying to continue anyway..."
fi
echo ""

# Check dependencies
echo "📦 Checking dependencies..."
if python3 -c "import numpy; import scipy" 2>/dev/null; then
    echo "   ✅ numpy and scipy installed"
else
    echo "   ⚠️  numpy or scipy not found"
    echo "   Installing dependencies..."
    pip install numpy scipy pyyaml
fi
echo ""

# Check if Agent 13 files exist
echo "🔍 Verifying Agent 13 files..."
if [ -f "src/polytrader/portfolio/hrp_engine.py" ]; then
    echo "   ✅ HRP engine found"
else
    echo "   ❌ HRP engine not found"
    echo "   Make sure Agent 13 is implemented"
    exit 1
fi

if [ -f "deployment/deploy.py" ]; then
    echo "   ✅ Deployment script found"
else
    echo "   ❌ Deployment script not found"
    exit 1
fi
echo ""

# Ask user to confirm
echo "========================================================================"
echo "Ready to deploy!"
echo "========================================================================"
echo ""
echo "This will run:"
echo "  • Week 1: Shadow Mode (5 HRP vs baseline comparisons)"
echo "  • Week 2: Paper Trading (5 days simulated trading)"
echo "  • Automated validation against success criteria"
echo ""
echo "Duration: ~10 minutes"
echo ""
read -p "Continue with deployment? (y/n) " -n 1 -r
echo ""

if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Deployment cancelled."
    exit 0
fi

echo ""
echo "========================================================================"
echo "STARTING DEPLOYMENT"
echo "========================================================================"
echo ""

# Run deployment
python3 deployment/deploy.py --phase full

# Check exit code
if [ $? -eq 0 ]; then
    echo ""
    echo "========================================================================"
    echo "✅ DEPLOYMENT COMPLETED SUCCESSFULLY"
    echo "========================================================================"
    echo ""
    echo "📁 Output files:"
    echo "   • deployment/shadow_mode_results.jsonl"
    echo "   • deployment/paper_trading_results.jsonl"
    echo "   • deployment/metrics.jsonl"
    echo ""
    echo "📊 To analyze results:"
    echo "   python3 deployment/comparison_analyzer.py"
    echo ""
    echo "🚀 Next steps:"
    echo "   1. Review output files and metrics"
    echo "   2. If validation passed:"
    echo "      - Update deployment/config.yaml (enable limited_live)"
    echo "      - Proceed to Week 3 (25% capital deployment)"
    echo "   3. If validation failed:"
    echo "      - Review recommendations"
    echo "      - Adjust config/portfolio_optimization.yaml"
    echo "      - Re-run deployment"
    echo ""
else
    echo ""
    echo "========================================================================"
    echo "❌ DEPLOYMENT FAILED"
    echo "========================================================================"
    echo ""
    echo "Check errors above and try:"
    echo "  1. Run demo instead: python3 deployment/demo_deployment.py"
    echo "  2. Check logs: deployment/deployment.log"
    echo "  3. Review troubleshooting: deployment/README.md"
    echo ""
    exit 1
fi
