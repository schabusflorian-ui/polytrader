#!/bin/bash
# Install Factor Analysis Dependencies
# Run this script to complete the factor analysis framework setup

set -e

echo "================================================"
echo "  Installing Factor Analysis Dependencies"
echo "================================================"
echo ""

# Activate virtual environment
if [ -f ".venv/bin/activate" ]; then
    echo "✓ Activating virtual environment..."
    source .venv/bin/activate
else
    echo "✗ Virtual environment not found at .venv/"
    echo "  Please run: python -m venv .venv"
    exit 1
fi

# Install dependencies
echo ""
echo "✓ Installing async database dependencies..."
pip install --upgrade greenlet asyncpg aiosqlite 'sqlalchemy[asyncio]>=2.0.0'

echo ""
echo "================================================"
echo "  Installation Complete!"
echo "================================================"
echo ""
echo "✅ Factor analysis dependencies installed successfully"
echo ""
echo "Next steps:"
echo "  1. Test basic import:"
echo "     python -c \"from polytrader.analytics.factors import FactorCalculator; print('✅ Success')\""
echo ""
echo "  2. Run validation:"
echo "     python scripts/validate_factor_analysis.py"
echo ""
echo "  3. Test with database:"
echo "     python scripts/integrate_factor_analysis.py"
echo ""
