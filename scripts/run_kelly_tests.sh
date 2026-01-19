#!/bin/bash
# Test runner script for Kelly engine tests
# 
# Usage:
#   ./scripts/run_kelly_tests.sh [options]
#
# Options:
#   --unit          Run only unit tests (default)
#   --integration   Run only integration tests
#   --all           Run all tests (unit + integration + backtest)
#   --coverage      Run with coverage reporting
#   --verbose       Verbose output
#   --quick         Quick test run (stop on first failure)
#   --help          Show this help message

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Default options
TEST_TYPE="unit"
COVERAGE=false
VERBOSE=false
QUICK=false
PYTHONPATH_SET=false

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --unit)
            TEST_TYPE="unit"
            shift
            ;;
        --integration)
            TEST_TYPE="integration"
            shift
            ;;
        --all)
            TEST_TYPE="all"
            shift
            ;;
        --coverage)
            COVERAGE=true
            shift
            ;;
        --verbose|-v)
            VERBOSE=true
            shift
            ;;
        --quick|-x)
            QUICK=true
            shift
            ;;
        --help|-h)
            echo "Kelly Engine Test Runner"
            echo ""
            echo "Usage: $0 [options]"
            echo ""
            echo "Options:"
            echo "  --unit          Run only unit tests (default)"
            echo "  --integration   Run only integration tests"
            echo "  --all           Run all tests (unit + integration + backtest)"
            echo "  --coverage      Run with coverage reporting"
            echo "  --verbose, -v   Verbose output"
            echo "  --quick, -x     Quick test run (stop on first failure)"
            echo "  --help, -h      Show this help message"
            exit 0
            ;;
        *)
            echo -e "${RED}Unknown option: $1${NC}"
            echo "Use --help for usage information"
            exit 1
            ;;
    esac
done

# Get script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_ROOT="$( cd "$SCRIPT_DIR/.." && pwd )"

cd "$PROJECT_ROOT"

echo -e "${BLUE}========================================${NC}"
echo -e "${BLUE}Kelly Engine Test Runner${NC}"
echo -e "${BLUE}========================================${NC}"
echo ""

# Check if we're in a virtual environment
if [[ -z "$VIRTUAL_ENV" ]]; then
    echo -e "${YELLOW}Warning: Not in a virtual environment${NC}"
    echo "Consider activating a venv for isolated testing"
    echo ""
fi

# Set PYTHONPATH
export PYTHONPATH="$PROJECT_ROOT/src:$PYTHONPATH"
PYTHONPATH_SET=true
echo -e "${GREEN}✓${NC} PYTHONPATH set to: $PYTHONPATH"
echo ""

# Check for pytest
if ! command -v pytest &> /dev/null; then
    echo -e "${RED}Error: pytest not found${NC}"
    echo "Install dependencies with: pip install -e '.[dev]'"
    exit 1
fi

# Check for required packages
echo -e "${BLUE}Checking dependencies...${NC}"
python3 -c "import numpy; import scipy; import pydantic_settings" 2>/dev/null || {
    echo -e "${RED}Error: Missing required dependencies${NC}"
    echo "Install with: pip install -e '.[dev]'"
    exit 1
}
echo -e "${GREEN}✓${NC} All dependencies found"
echo ""

# Build pytest command
PYTEST_CMD="pytest"

# Add test paths based on type
case $TEST_TYPE in
    unit)
        TEST_PATH="tests/unit/test_kelly_*.py"
        echo -e "${BLUE}Running unit tests...${NC}"
        ;;
    integration)
        TEST_PATH="tests/integration/test_kelly_*.py"
        echo -e "${BLUE}Running integration tests...${NC}"
        ;;
    all)
        TEST_PATH="tests/unit/test_kelly_*.py tests/integration/test_kelly_*.py tests/backtest/test_kelly_*.py"
        echo -e "${BLUE}Running all tests...${NC}"
        ;;
esac

# Add options
if [ "$VERBOSE" = true ]; then
    PYTEST_CMD="$PYTEST_CMD -v"
else
    PYTEST_CMD="$PYTEST_CMD -v --tb=short"
fi

if [ "$QUICK" = true ]; then
    PYTEST_CMD="$PYTEST_CMD -x"
fi

if [ "$COVERAGE" = true ]; then
    PYTEST_CMD="$PYTEST_CMD --cov=src/polytrader/risk/polymarket/kelly"
    PYTEST_CMD="$PYTEST_CMD --cov-report=html"
    PYTEST_CMD="$PYTEST_CMD --cov-report=term-missing"
    echo -e "${BLUE}Coverage reporting enabled${NC}"
fi

# Add test path
PYTEST_CMD="$PYTEST_CMD $TEST_PATH"

echo ""
echo -e "${BLUE}Command:${NC} $PYTEST_CMD"
echo ""
echo -e "${BLUE}========================================${NC}"
echo ""

# Run tests
if $PYTEST_CMD; then
    echo ""
    echo -e "${BLUE}========================================${NC}"
    echo -e "${GREEN}✓ All tests passed!${NC}"
    echo -e "${BLUE}========================================${NC}"
    
    if [ "$COVERAGE" = true ]; then
        echo ""
        echo -e "${BLUE}Coverage report generated:${NC}"
        echo "  HTML: htmlcov/index.html"
        echo "  Open with: open htmlcov/index.html"
    fi
    
    exit 0
else
    echo ""
    echo -e "${BLUE}========================================${NC}"
    echo -e "${RED}✗ Some tests failed${NC}"
    echo -e "${BLUE}========================================${NC}"
    exit 1
fi
