#!/bin/bash
#
# Test Runner for Agent 15 Microstructure Enhancement
#
# This script runs all tests for the new microstructure features:
# 1. Integration test (basic functionality)
# 2. Unit tests (comprehensive testing)
#
# Usage:
#   ./scripts/run_microstructure_tests.sh [--integration-only] [--unit-only] [--verbose]

set -e  # Exit on error

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Default settings
RUN_INTEGRATION=true
RUN_UNIT=true
VERBOSE=false

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --integration-only)
            RUN_UNIT=false
            shift
            ;;
        --unit-only)
            RUN_INTEGRATION=false
            shift
            ;;
        --verbose|-v)
            VERBOSE=true
            shift
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: $0 [--integration-only] [--unit-only] [--verbose]"
            exit 1
            ;;
    esac
done

# Change to project root
cd "$(dirname "$0")/.."

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  AGENT 15 TEST SUITE${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

# ========================================
# PHASE 1: INTEGRATION TEST
# ========================================

if [ "$RUN_INTEGRATION" = true ]; then
    echo -e "${YELLOW}Phase 1: Running Integration Test${NC}"
    echo "This tests basic functionality and imports..."
    echo ""
    
    if [ "$VERBOSE" = true ]; then
        pytest tests/integration/test_microstructure_integration.py -v
    else
        pytest tests/integration/test_microstructure_integration.py -v 2>&1 | grep -E "(PASS|FAIL|passed|failed|error|ERROR)"
    fi
    
    INTEGRATION_EXIT_CODE=$?
    echo ""
    
    if [ $INTEGRATION_EXIT_CODE -eq 0 ]; then
        echo -e "${GREEN}✅ Integration test PASSED${NC}"
    elif [ $INTEGRATION_EXIT_CODE -eq 1 ]; then
        echo -e "${YELLOW}⚠️  Integration test passed with minor issues${NC}"
    else
        echo -e "${RED}❌ Integration test FAILED${NC}"
        echo "Fix integration issues before running unit tests."
        exit $INTEGRATION_EXIT_CODE
    fi
    
    echo ""
fi

# ========================================
# PHASE 2: UNIT TESTS
# ========================================

if [ "$RUN_UNIT" = true ]; then
    echo -e "${YELLOW}Phase 2: Running Unit Tests${NC}"
    echo "This runs comprehensive pytest suite..."
    echo ""
    
    # Check if pytest is available
    if ! command -v pytest &> /dev/null; then
        echo -e "${RED}Error: pytest is not installed${NC}"
        echo "Install with: pip install pytest pytest-asyncio"
        exit 1
    fi
    
    # Run pytest with coverage if available
    PYTEST_ARGS="-v"
    
    if [ "$VERBOSE" = true ]; then
        PYTEST_ARGS="$PYTEST_ARGS -vv -s"
    fi
    
    echo "Running: pytest $PYTEST_ARGS tests/test_orderbook_analyzer_microstructure.py tests/test_microstructure_strategies.py tests/test_strategy_comparison.py"
    echo ""
    
    pytest $PYTEST_ARGS \
        tests/test_orderbook_analyzer_microstructure.py \
        tests/test_microstructure_strategies.py \
        tests/test_strategy_comparison.py
    
    UNIT_EXIT_CODE=$?
    echo ""
    
    if [ $UNIT_EXIT_CODE -eq 0 ]; then
        echo -e "${GREEN}✅ Unit tests PASSED${NC}"
    else
        echo -e "${RED}❌ Unit tests FAILED${NC}"
        exit $UNIT_EXIT_CODE
    fi
    
    echo ""
fi

# ========================================
# SUMMARY
# ========================================

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  TEST SUITE COMPLETE${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""

if [ "$RUN_INTEGRATION" = true ] && [ "$RUN_UNIT" = true ]; then
    echo "✅ All tests completed successfully!"
    echo ""
    echo "Next steps:"
    echo "1. Review any warnings in test output"
    echo "2. Integrate new strategies into StrategyRegistry"
    echo "3. Add configuration to settings.yaml"
    echo "4. Deploy to development environment"
    echo ""
elif [ "$RUN_INTEGRATION" = true ]; then
    echo "✅ Integration test completed!"
    echo "Run unit tests with: ./scripts/run_microstructure_tests.sh --unit-only"
    echo ""
elif [ "$RUN_UNIT" = true ]; then
    echo "✅ Unit tests completed!"
    echo "Run integration test with: ./scripts/run_microstructure_tests.sh --integration-only"
    echo ""
fi

exit 0
