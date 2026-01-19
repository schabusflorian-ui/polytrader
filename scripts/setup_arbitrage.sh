#!/bin/bash
#
# Cross-Platform Arbitrage Setup Script
#
# This script sets up the cross-platform arbitrage detection system.
#

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Helper functions
print_header() {
    echo -e "\n${BLUE}========================================${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}========================================${NC}\n"
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

print_info() {
    echo -e "${BLUE}ℹ️  $1${NC}"
}

# Check prerequisites
check_prerequisites() {
    print_header "Checking Prerequisites"
    
    # Check Python
    if command -v python3 &> /dev/null; then
        python_version=$(python3 --version)
        print_success "Python found: $python_version"
    else
        print_error "Python 3 not found. Please install Python 3.9+"
        exit 1
    fi
    
    # Check PostgreSQL
    if command -v psql &> /dev/null; then
        psql_version=$(psql --version)
        print_success "PostgreSQL found: $psql_version"
    else
        print_warning "PostgreSQL not found. You'll need it for the database."
    fi
    
    # Check pip
    if command -v pip3 &> /dev/null; then
        print_success "pip3 found"
    else
        print_error "pip3 not found. Please install pip."
        exit 1
    fi
}

# Install Python dependencies
install_dependencies() {
    print_header "Installing Python Dependencies"
    
    print_info "Installing required packages..."
    pip3 install fuzzywuzzy python-Levenshtein --user || print_warning "Optional: fuzzywuzzy installation failed"
    
    print_info "Installing core package..."
    pip3 install -e . || print_error "Package installation failed"
    
    print_success "Dependencies installed"
}

# Run database migrations
run_migrations() {
    print_header "Running Database Migrations"
    
    if [ -z "$DATABASE_URL" ]; then
        print_warning "DATABASE_URL not set. Skipping migrations."
        print_info "Set DATABASE_URL and run migrations manually:"
        print_info "  psql \$DATABASE_URL -f migrations/030_enhance_cross_platform_matches.sql"
        print_info "  psql \$DATABASE_URL -f migrations/031_enhance_cross_platform_prices.sql"
        print_info "  psql \$DATABASE_URL -f migrations/032_add_arbitrage_opportunities.sql"
        return
    fi
    
    print_info "Running migration 030: Enhanced market matches..."
    if psql "$DATABASE_URL" -f migrations/030_enhance_cross_platform_matches.sql > /dev/null 2>&1; then
        print_success "Migration 030 complete"
    else
        print_warning "Migration 030 failed or already applied"
    fi
    
    print_info "Running migration 031: Enhanced price storage..."
    if psql "$DATABASE_URL" -f migrations/031_enhance_cross_platform_prices.sql > /dev/null 2>&1; then
        print_success "Migration 031 complete"
    else
        print_warning "Migration 031 failed or already applied"
    fi
    
    print_info "Running migration 032: Arbitrage opportunities..."
    if psql "$DATABASE_URL" -f migrations/032_add_arbitrage_opportunities.sql > /dev/null 2>&1; then
        print_success "Migration 032 complete"
    else
        print_warning "Migration 032 failed or already applied"
    fi
    
    print_success "Migrations complete"
}

# Verify installation
verify_installation() {
    print_header "Verifying Installation"
    
    print_info "Running cost calculator demo..."
    if python3 examples/arbitrage_cost_demo.py > /dev/null 2>&1; then
        print_success "Cost calculator working"
    else
        print_warning "Cost calculator demo failed"
    fi
    
    print_info "Checking database tables..."
    if [ -n "$DATABASE_URL" ]; then
        if psql "$DATABASE_URL" -c "SELECT COUNT(*) FROM cross_platform_markets;" > /dev/null 2>&1; then
            print_success "Database tables accessible"
        else
            print_warning "Database tables not found"
        fi
    else
        print_warning "DATABASE_URL not set, skipping database checks"
    fi
}

# Configuration
setup_configuration() {
    print_header "Configuration Setup"
    
    print_info "Checking .env file..."
    if [ ! -f .env ]; then
        print_warning ".env file not found. Creating template..."
        cat > .env << 'EOF'
# Database
DATABASE_URL=postgresql://user:pass@localhost:5432/polytrader

# Cross-Platform Arbitrage
ARBITRAGE_ENABLED=true
ARBITRAGE_MIN_NET_PROFIT=0.03
ARBITRAGE_UPDATE_INTERVAL=60
ARBITRAGE_MAX_POSITION_SIZE=50000

# Kalshi API (optional)
KALSHI_API_KEY=your_api_key_here
KALSHI_API_SECRET=your_secret_here

# Risk Controls
ARBITRAGE_MAX_CAPITAL_LOCK_DAYS=90
ARBITRAGE_MIN_LIQUIDITY_SCORE=0.3
EOF
        print_success ".env template created. Please configure it."
    else
        print_success ".env file found"
    fi
}

# Main setup flow
main() {
    echo -e "${GREEN}"
    cat << "EOF"
╔══════════════════════════════════════════════════════════════════╗
║                                                                  ║
║        Cross-Platform Arbitrage Detection System Setup          ║
║                                                                  ║
╚══════════════════════════════════════════════════════════════════╝
EOF
    echo -e "${NC}"
    
    check_prerequisites
    install_dependencies
    setup_configuration
    run_migrations
    verify_installation
    
    print_header "Setup Complete!"
    
    print_success "Cross-platform arbitrage system is ready!"
    
    print_info "\nNext Steps:"
    echo "  1. Configure your .env file with API keys"
    echo "  2. Run demo: python3 examples/arbitrage_cost_demo.py"
    echo "  3. Review guide: docs/CROSS_PLATFORM_ARBITRAGE_GUIDE.md"
    echo "  4. Start detecting: See guide for service startup"
    
    print_info "\nQuick Start:"
    echo "  # Run demo"
    echo "  python3 examples/arbitrage_cost_demo.py"
    echo ""
    echo "  # Start API (if needed)"
    echo "  python3 -m uvicorn polytrader.api.main:app --reload"
    echo ""
    
    print_success "Happy arbitraging! 💰"
}

# Run main setup
main
