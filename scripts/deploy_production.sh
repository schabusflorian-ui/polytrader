#!/bin/bash

# Polytrader Production Deployment Script
# This script helps deploy and verify the Polytrader system

set -e

echo "🚀 Polytrader Production Deployment"
echo "===================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print status
print_status() {
    if [ $1 -eq 0 ]; then
        echo -e "${GREEN}✅ $2${NC}"
    else
        echo -e "${RED}❌ $2${NC}"
    fi
}

# Function to print warning
print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

# Function to print info
print_info() {
    echo -e "${GREEN}ℹ️  $1${NC}"
}

echo "📋 Step 1: Pre-deployment Checks"
echo "================================"
echo ""

# Check Python version
echo "Checking Python version..."
if command -v python3.11 &> /dev/null; then
    PYTHON_VERSION=$(python3.11 --version)
    print_status 0 "Python: $PYTHON_VERSION"
else
    print_status 1 "Python 3.11+ not found"
    exit 1
fi

# Check virtual environment
echo "Checking virtual environment..."
if [ -d ".venv" ]; then
    print_status 0 "Virtual environment exists"
else
    print_status 1 "Virtual environment not found"
    echo "Creating virtual environment..."
    python3.11 -m venv .venv
    print_status 0 "Virtual environment created"
fi

# Check if .env file exists
echo "Checking environment configuration..."
if [ -f ".env" ]; then
    print_status 0 ".env file found"
else
    print_status 1 ".env file not found"
    print_warning "Please create .env file with required variables"
    echo "See docs/ENVIRONMENT_VARIABLES.md for reference"
    exit 1
fi

# Check database connection
echo "Checking database..."
source .venv/bin/activate
DATABASE_URL=$(grep "^DATABASE_URL=" .env | cut -d '=' -f2-)
if [ -z "$DATABASE_URL" ]; then
    print_status 1 "DATABASE_URL not set in .env"
    exit 1
fi

# Try to connect to database
python3 -c "
import sys
sys.path.insert(0, 'src')
from polytrader.data.storage import get_database
from sqlalchemy import text
try:
    db = get_database()
    with db.session() as session:
        session.execute(text('SELECT 1'))
    print('✅ Database connection successful')
    sys.exit(0)
except Exception as e:
    print(f'❌ Database connection failed: {e}')
    sys.exit(1)
" && DB_STATUS=0 || DB_STATUS=1

print_status $DB_STATUS "Database connectivity"

if [ $DB_STATUS -ne 0 ]; then
    print_warning "Cannot connect to database"
    exit 1
fi

echo ""
echo "📦 Step 2: Installing Dependencies"
echo "=================================="
echo ""

source .venv/bin/activate
pip install --upgrade pip > /dev/null 2>&1
pip install -e . > /dev/null 2>&1
print_status 0 "Dependencies installed"

echo ""
echo "🗄️  Step 3: Database Migrations"
echo "================================"
echo ""

# Check if alembic is configured
if [ -d "alembic" ]; then
    print_info "Running database migrations..."
    alembic upgrade head && MIGRATION_STATUS=0 || MIGRATION_STATUS=1
    print_status $MIGRATION_STATUS "Database migrations"
else
    print_warning "Alembic not configured - skipping migrations"
fi

echo ""
echo "🔍 Step 4: System Validation"
echo "============================"
echo ""

# Run startup validator
print_info "Running startup validation..."
python3 -c "
import sys
import asyncio
sys.path.insert(0, 'src')
from polytrader.core.startup_validator import StartupValidator

async def validate():
    validator = StartupValidator()
    errors = await validator.validate_all()
    if errors:
        print('❌ Validation failed:')
        for error in errors:
            print(f'  - {error}')
        sys.exit(1)
    else:
        print('✅ Startup validation successful')
        sys.exit(0)

asyncio.run(validate())
" && VALIDATION_STATUS=0 || VALIDATION_STATUS=1

print_status $VALIDATION_STATUS "Startup validation"

if [ $VALIDATION_STATUS -ne 0 ]; then
    print_warning "Startup validation failed - please fix errors above"
    exit 1
fi

echo ""
echo "🏥 Step 5: Health Check"
echo "======================"
echo ""

# Start API server in background for health check
print_info "Starting API server for health check..."
uvicorn polytrader.api.main:app --host 127.0.0.1 --port 8000 > /dev/null 2>&1 &
API_PID=$!

# Wait for server to start
sleep 5

# Check health endpoint
if curl -s http://127.0.0.1:8000/health/ | grep -q "healthy"; then
    print_status 0 "Health endpoint responding"
    HEALTH_STATUS=0
else
    print_status 1 "Health endpoint not responding"
    HEALTH_STATUS=1
fi

# Kill the test server
kill $API_PID 2>/dev/null || true
wait $API_PID 2>/dev/null || true

if [ $HEALTH_STATUS -ne 0 ]; then
    print_warning "Health check failed"
    exit 1
fi

echo ""
echo "📊 Step 6: Deployment Options"
echo "============================="
echo ""

echo "Choose your deployment method:"
echo ""
echo "1️⃣  Direct Python (Development/Testing)"
echo "   Terminal 1: uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000"
echo "   Terminal 2: python -m polytrader.orchestration.trading_loop"
echo ""
echo "2️⃣  Systemd Service (Production Linux)"
echo "   See docs/DEPLOYMENT_RUNBOOK.md for systemd setup"
echo ""
echo "3️⃣  Docker (Not available on this system)"
echo "   Install Docker to use this option"
echo ""
echo "4️⃣  Kubernetes (Advanced)"
echo "   See docs/DEPLOYMENT_RUNBOOK.md for K8s configuration"
echo ""

read -p "Which deployment method? (1-4): " DEPLOY_METHOD

case $DEPLOY_METHOD in
    1)
        echo ""
        echo "🚀 Starting Direct Python Deployment"
        echo "===================================="
        echo ""
        print_info "Starting API server on port 8000..."
        
        # Check if port is already in use
        if lsof -Pi :8000 -sTCP:LISTEN -t >/dev/null 2>&1 ; then
            print_warning "Port 8000 is already in use"
            echo "Stop the existing process or choose a different port"
            exit 1
        fi
        
        # Start API server in background
        nohup uvicorn polytrader.api.main:app --host 0.0.0.0 --port 8000 > logs/api.log 2>&1 &
        API_PID=$!
        echo $API_PID > .api.pid
        
        sleep 3
        
        # Verify API started
        if curl -s http://localhost:8000/health/ > /dev/null; then
            print_status 0 "API server started (PID: $API_PID)"
        else
            print_status 1 "API server failed to start"
            cat logs/api.log
            exit 1
        fi
        
        print_info "Starting trading loop..."
        
        # Start trading loop in background
        nohup python -m polytrader.orchestration.trading_loop > logs/trading.log 2>&1 &
        TRADING_PID=$!
        echo $TRADING_PID > .trading.pid
        
        sleep 2
        
        print_status 0 "Trading loop started (PID: $TRADING_PID)"
        
        echo ""
        echo "✅ Deployment Complete!"
        echo ""
        echo "📍 Service URLs:"
        echo "  API:        http://localhost:8000"
        echo "  Health:     http://localhost:8000/health/"
        echo "  Metrics:    http://localhost:8000/api/metrics"
        echo "  API Docs:   http://localhost:8000/docs"
        echo ""
        echo "📝 Process IDs:"
        echo "  API Server:  $API_PID"
        echo "  Trading Loop: $TRADING_PID"
        echo ""
        echo "📋 Management Commands:"
        echo "  Stop all:    kill \$(cat .api.pid .trading.pid)"
        echo "  View logs:   tail -f logs/api.log logs/trading.log"
        echo "  Check health: curl http://localhost:8000/health/"
        echo ""
        print_info "Use 'tail -f logs/api.log logs/trading.log' to monitor"
        ;;
    2)
        echo ""
        print_info "For systemd deployment, see docs/DEPLOYMENT_RUNBOOK.md"
        echo "You'll need to:"
        echo "  1. Create systemd service files"
        echo "  2. Enable and start services"
        echo "  3. Configure monitoring"
        ;;
    3)
        echo ""
        print_warning "Docker is not installed on this system"
        echo "Install Docker to use this deployment method"
        ;;
    4)
        echo ""
        print_info "For Kubernetes deployment, see docs/DEPLOYMENT_RUNBOOK.md"
        echo "You'll need:"
        echo "  1. Kubernetes cluster"
        echo "  2. kubectl configured"
        echo "  3. Deployment manifests"
        ;;
    *)
        echo ""
        print_warning "Invalid selection"
        exit 1
        ;;
esac

echo ""
echo "🎉 Deployment script complete!"
echo ""
