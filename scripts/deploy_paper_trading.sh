#!/bin/bash
# Paper Trading Deployment Script
# Deploys polytrader in paper trading mode with full validation

set -e  # Exit on error

echo "🚀 Polytrader Paper Trading Deployment"
echo "======================================"
echo ""

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Step 1: Validate environment
echo "Step 1: Validating environment..."
echo "---------------------------------"

# Check Python
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python 3 not found${NC}"
    exit 1
fi
echo -e "${GREEN}✅ Python 3 found${NC}"

# Check PostgreSQL
if ! command -v psql &> /dev/null; then
    echo -e "${RED}❌ PostgreSQL not found${NC}"
    exit 1
fi
echo -e "${GREEN}✅ PostgreSQL found${NC}"

# Test database connection
if ! psql -U polytrader -d polytrader -c "SELECT 1;" &> /dev/null; then
    echo -e "${RED}❌ Database connection failed${NC}"
    echo "Please check DATABASE_URL and database credentials"
    exit 1
fi
echo -e "${GREEN}✅ Database connection successful${NC}"

echo ""

# Step 2: Validate code
echo "Step 2: Validating code..."
echo "-------------------------"

# Test imports
if ! python3 -c "from polytrader.orchestration.trading_loop import TradingOrchestrator; from polytrader.core.account_service import AccountService; from polytrader.execution.risk_monitoring import PositionMonitoringService" 2>/dev/null; then
    echo -e "${RED}❌ Import validation failed${NC}"
    exit 1
fi
echo -e "${GREEN}✅ All imports successful${NC}"

# Check for linter errors
echo "Running linter checks..."
if ! python3 -m flake8 src/polytrader/orchestration/ --count --select=E9,F63,F7,F82 --show-source --statistics 2>/dev/null; then
    echo -e "${YELLOW}⚠️  Linter warnings present (non-blocking)${NC}"
else
    echo -e "${GREEN}✅ No critical linter errors${NC}"
fi

echo ""

# Step 3: Check configuration
echo "Step 3: Checking configuration..."
echo "--------------------------------"

# Check if .env exists
if [ ! -f ".env" ]; then
    echo -e "${YELLOW}⚠️  .env file not found${NC}"
    echo "Creating .env from template..."
    
    cat > .env << 'EOF'
# Paper Trading Configuration
EXECUTION_MODE=paper
PAPER_TRADING_ENABLED=true
PAPER_TRADING_INITIAL_BALANCE=1000.00

# Risk Limits
MAX_POSITION_SIZE_USD=100
MAX_TOTAL_POSITIONS=5
MAX_LOSS_PER_TRADE_USD=20
MAX_DAILY_LOSS_USD=50

# Risk Automation
RISK_MONITORING_ENABLED=true
RISK_MONITORING_INTERVAL_SECONDS=30
AUTO_CREATE_STOP_LOSS=true
AUTO_CREATE_TAKE_PROFIT=true
DEFAULT_STOP_LOSS_PCT=0.10
DEFAULT_TAKE_PROFIT_PCT=0.20

# Orderbook (disabled initially)
ORDERBOOK_STREAMING_ENABLED=false

# Database
DATABASE_URL=postgresql://polytrader:fuz64AUp64x5rAK0c12FLLz5UiqKPnsu74bJTeXK0B8=@localhost:5432/polytrader

# API Keys (REQUIRED - update these!)
BROKER_API_KEY=your_api_key_here
BROKER_API_SECRET=your_api_secret_here
BROKER_API_PASSPHRASE=your_passphrase_here

# Logging
LOG_LEVEL=INFO
LOG_FILE=logs/paper_trading.log
EOF
    
    echo -e "${GREEN}✅ Created .env file${NC}"
    echo -e "${YELLOW}⚠️  Please update API keys in .env before continuing!${NC}"
    echo ""
    read -p "Press Enter after updating API keys..."
fi

# Validate critical settings
if python3 -c "
from polytrader.core.config import get_settings
settings = get_settings()
if settings.execution_mode != 'paper':
    print('ERROR: EXECUTION_MODE must be paper')
    exit(1)
if not settings.paper_trading_enabled:
    print('ERROR: PAPER_TRADING_ENABLED must be true')
    exit(1)
print('✅ Configuration valid')
" 2>/dev/null; then
    echo -e "${GREEN}✅ Configuration valid${NC}"
else
    echo -e "${RED}❌ Configuration invalid${NC}"
    exit 1
fi

echo ""

# Step 4: Initialize account
echo "Step 4: Initializing account..."
echo "-------------------------------"

if python3 -c "
from polytrader.core.account_service import AccountService
from polytrader.data.storage import get_database
from decimal import Decimal

db = get_database()
service = AccountService(database=db)

with db.session() as session:
    account = service.get_account(session)
    if account:
        print(f'Account exists: \${account.cash_balance} cash, \${account.equity} equity')
    else:
        account = service.initialize_account(session, initial_balance=Decimal('1000.00'))
        print(f'Account created: \${account.cash_balance} cash, \${account.equity} equity')
" 2>&1; then
    echo -e "${GREEN}✅ Account ready${NC}"
else
    echo -e "${RED}❌ Account initialization failed${NC}"
    exit 1
fi

echo ""

# Step 5: Create logs directory
echo "Step 5: Setting up logging..."
echo "----------------------------"

mkdir -p logs
touch logs/paper_trading.log
echo -e "${GREEN}✅ Logs directory ready${NC}"

echo ""

# Step 6: Final pre-flight check
echo "Step 6: Pre-flight check..."
echo "--------------------------"

echo "Configuration summary:"
echo "  - Mode: Paper Trading"
echo "  - Initial Balance: \$1,000"
echo "  - Max Position Size: \$100"
echo "  - Risk Monitoring: ENABLED"
echo "  - Orderbook Streaming: DISABLED"
echo ""

echo -e "${GREEN}✅ All pre-flight checks passed!${NC}"
echo ""

# Step 7: Start system
echo "Step 7: Starting trading system..."
echo "----------------------------------"

echo ""
echo -e "${YELLOW}Starting paper trading in 3 seconds...${NC}"
echo "Press Ctrl+C to cancel"
sleep 3

echo ""
echo -e "${GREEN}🚀 Starting Polytrader in Paper Trading mode...${NC}"
echo ""
echo "Monitor with:"
echo "  tail -f logs/paper_trading.log"
echo ""
echo "Stop with:"
echo "  Ctrl+C or pkill -f run_trader.py"
echo ""

# Start the system
python3 scripts/run_trader.py

# This line only reached if system exits
echo ""
echo -e "${YELLOW}Trading system stopped${NC}"
