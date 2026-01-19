#!/bin/bash
# PostgreSQL Setup Script for Polytrader
# Optimized for high-frequency writes and large-scale usage

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
DB_NAME="${DB_NAME:-polytrader}"
DB_USER="${DB_USER:-polytrader}"
DB_PASSWORD="${DB_PASSWORD:-$(openssl rand -base64 32)}"
DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"

# Detect OS
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
else
    echo -e "${RED}Unsupported OS: $OSTYPE${NC}"
    exit 1
fi

echo -e "${GREEN}=== Polytrader PostgreSQL Setup ===${NC}"
echo "OS: $OS"
echo "Database: $DB_NAME"
echo "User: $DB_USER"
echo "Host: $DB_HOST:$DB_PORT"
echo ""

# Check if PostgreSQL is installed
if ! command -v psql &> /dev/null; then
    echo -e "${RED}PostgreSQL is not installed.${NC}"
    echo ""
    echo "Install instructions:"
    if [ "$OS" == "macos" ]; then
        echo "  Option 1 (Homebrew - Recommended):"
        echo "    brew install postgresql@14"
        echo "    brew services start postgresql@14"
        echo ""
        echo "  Option 2 (Postgres.app):"
        echo "    Download from: https://postgresapp.com/"
        echo ""
        echo "  See docs/POSTGRESQL_INSTALL.md for detailed instructions"
    else
        echo "  sudo apt-get update"
        echo "  sudo apt-get install postgresql-14 postgresql-contrib-14"
        echo "  sudo systemctl start postgresql"
        echo ""
        echo "  See docs/POSTGRESQL_INSTALL.md for detailed instructions"
    fi
    echo ""
    echo "After installation, run this script again."
    exit 1
fi

# Check if PostgreSQL is running
if ! pg_isready -h "$DB_HOST" -p "$DB_PORT" &> /dev/null; then
    echo -e "${YELLOW}PostgreSQL is not running. Starting...${NC}"
    if [ "$OS" == "macos" ]; then
        brew services start postgresql@14 || brew services start postgresql
    else
        sudo systemctl start postgresql
    fi
    sleep 2
fi

# Create database and user
echo -e "${GREEN}Creating database and user...${NC}"

# Try postgres user first, fall back to current user (macOS Homebrew default)
if psql -h "$DB_HOST" -p "$DB_PORT" -U postgres -d postgres -c "SELECT 1;" &>/dev/null; then
    ADMIN_USER="postgres"
elif psql -h "$DB_HOST" -p "$DB_PORT" -d postgres -c "SELECT 1;" &>/dev/null; then
    ADMIN_USER=""  # Use default (current user)
else
    echo -e "${RED}Cannot connect to PostgreSQL.${NC}"
    echo "Make sure PostgreSQL is running: pg_isready"
    exit 1
fi

psql -h "$DB_HOST" -p "$DB_PORT" ${ADMIN_USER:+-U "$ADMIN_USER"} -d postgres <<EOF
-- Create user if not exists
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_user WHERE usename = '$DB_USER') THEN
        CREATE USER $DB_USER WITH PASSWORD '$DB_PASSWORD';
    END IF;
END
\$\$;

-- Create database if not exists
SELECT 'CREATE DATABASE $DB_NAME OWNER $DB_USER'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$DB_NAME')\gexec

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;
EOF

echo -e "${GREEN}Database and user created.${NC}"

# Install TimescaleDB extension (optional)
echo -e "${GREEN}Installing TimescaleDB extension (optional)...${NC}"
TIMESCALEDB_AVAILABLE=false

if [ "$OS" == "macos" ]; then
    # Check if TimescaleDB is installed via Homebrew
    if command -v brew &> /dev/null && brew list timescaledb &> /dev/null 2>&1; then
        TIMESCALEDB_AVAILABLE=true
        echo "TimescaleDB found via Homebrew"
    fi
else
    # Check if TimescaleDB is installed
    if dpkg -l 2>/dev/null | grep -q timescaledb; then
        TIMESCALEDB_AVAILABLE=true
    fi
fi

if [ "$TIMESCALEDB_AVAILABLE" = true ]; then
    # Create TimescaleDB extension
    psql -h "$DB_HOST" -p "$DB_PORT" ${ADMIN_USER:+-U "$ADMIN_USER"} -d "$DB_NAME" <<EOF
-- Create TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
EOF
    echo -e "${GREEN}TimescaleDB extension created.${NC}"
else
    echo -e "${YELLOW}TimescaleDB not installed (optional).${NC}"
    echo "  To install: brew install timescaledb (macOS) or apt-get install timescaledb-2-postgresql-14 (Linux)"
    echo "  Continuing without TimescaleDB - tables will work with standard PostgreSQL"
fi

# Run migrations
echo -e "${GREEN}Running database migrations...${NC}"
MIGRATION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../migrations" && pwd)"

for migration in 001_add_polymarket_schema.sql \
                002_extend_existing_tables_for_polymarket.sql \
                003_optimize_for_high_frequency.sql \
                004_timescaledb_hypertables.sql \
                005_add_missing_indexes.sql \
                005_add_strategy_persistence.sql; do
    if [ -f "$MIGRATION_DIR/$migration" ]; then
        echo "Running $migration..."
        psql -h "$DB_HOST" -p "$DB_PORT" ${ADMIN_USER:+-U "$ADMIN_USER"} -d "$DB_NAME" -f "$MIGRATION_DIR/$migration" || {
            echo -e "${YELLOW}Warning: Migration $migration had errors (may be expected if already run)${NC}"
        }
    fi
done

echo -e "${GREEN}Migrations completed.${NC}"

# Update .env file
ENV_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.env"
if [ -f "$ENV_FILE" ]; then
    echo -e "${GREEN}Updating .env file...${NC}"
    # Update or add DATABASE_URL
    if grep -q "^DATABASE_URL=" "$ENV_FILE"; then
        sed -i.bak "s|^DATABASE_URL=.*|DATABASE_URL=postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME|" "$ENV_FILE"
    else
        echo "DATABASE_URL=postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME" >> "$ENV_FILE"
    fi
    echo -e "${GREEN}.env file updated.${NC}"
else
    echo -e "${YELLOW}Creating .env file...${NC}"
    cat > "$ENV_FILE" <<EOF
# Database Configuration
DATABASE_URL=postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME

# Add your other environment variables here
EOF
    echo -e "${GREEN}.env file created.${NC}"
fi

echo ""
echo -e "${GREEN}=== Setup Complete ===${NC}"
echo "Database: $DB_NAME"
echo "User: $DB_USER"
echo "Password: $DB_PASSWORD (saved to .env)"
echo ""
echo "Connection string:"
echo "  postgresql://$DB_USER:$DB_PASSWORD@$DB_HOST:$DB_PORT/$DB_NAME"
echo ""
echo "Next steps:"
echo "  1. Review PostgreSQL configuration: scripts/postgresql.conf"
echo "  2. Apply optimized settings: scripts/apply_postgresql_config.sh"
echo "  3. Test connection: python -c 'from polytrader.data.storage import get_database; get_database()'"
echo ""
