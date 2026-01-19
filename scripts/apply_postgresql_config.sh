#!/bin/bash
# Apply PostgreSQL Configuration
# This script helps apply the optimized PostgreSQL configuration

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Detect OS
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
    PG_VERSION=$(psql --version | grep -oE '[0-9]+' | head -1)
    if [ -z "$PG_VERSION" ]; then
        echo -e "${RED}Could not detect PostgreSQL version${NC}"
        exit 1
    fi
    CONFIG_FILE="/usr/local/var/postgres/postgresql.conf"
    if [ ! -f "$CONFIG_FILE" ]; then
        # Try alternative location
        CONFIG_FILE="$HOME/Library/Application Support/Postgres/var-$PG_VERSION/postgresql.conf"
    fi
elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
    PG_VERSION=$(psql --version | grep -oE '[0-9]+' | head -1)
    if [ -z "$PG_VERSION" ]; then
        echo -e "${RED}Could not detect PostgreSQL version${NC}"
        exit 1
    fi
    CONFIG_FILE="/etc/postgresql/$PG_VERSION/main/postgresql.conf"
else
    echo -e "${RED}Unsupported OS: $OSTYPE${NC}"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_CONFIG="$SCRIPT_DIR/postgresql.conf"

echo -e "${GREEN}=== Apply PostgreSQL Configuration ===${NC}"
echo "OS: $OS"
echo "PostgreSQL Version: $PG_VERSION"
echo "Config File: $CONFIG_FILE"
echo "Source: $SOURCE_CONFIG"
echo ""

# Check if config file exists
if [ ! -f "$CONFIG_FILE" ]; then
    echo -e "${RED}PostgreSQL config file not found: $CONFIG_FILE${NC}"
    echo "Please locate your postgresql.conf file and update CONFIG_FILE in this script."
    exit 1
fi

# Backup existing config
BACKUP_FILE="${CONFIG_FILE}.backup.$(date +%Y%m%d_%H%M%S)"
echo -e "${YELLOW}Backing up existing config to: $BACKUP_FILE${NC}"
cp "$CONFIG_FILE" "$BACKUP_FILE"

# Read source config and apply settings
echo -e "${GREEN}Applying optimized settings...${NC}"

# Extract settings from source config (non-comment, non-empty lines)
grep -E '^\s*[a-z_]+\s*=' "$SOURCE_CONFIG" | while IFS= read -r line; do
    setting=$(echo "$line" | cut -d'=' -f1 | xargs)
    value=$(echo "$line" | cut -d'=' -f2- | xargs)
    
    # Check if setting exists in config
    if grep -q "^#\?$setting\s*=" "$CONFIG_FILE"; then
        # Update existing setting
        if [[ "$OS" == "macos" ]]; then
            sed -i '' "s|^#\?$setting\s*=.*|$setting = $value|" "$CONFIG_FILE"
        else
            sed -i "s|^#\?$setting\s*=.*|$setting = $value|" "$CONFIG_FILE"
        fi
        echo "  Updated: $setting = $value"
    else
        # Add new setting
        echo "" >> "$CONFIG_FILE"
        echo "$setting = $value" >> "$CONFIG_FILE"
        echo "  Added: $setting = $value"
    fi
done

echo -e "${GREEN}Configuration applied.${NC}"
echo ""
echo -e "${YELLOW}IMPORTANT: Review the changes and restart PostgreSQL:${NC}"
if [ "$OS" == "macos" ]; then
    echo "  brew services restart postgresql@$PG_VERSION"
else
    echo "  sudo systemctl restart postgresql"
fi
echo ""
echo "Backup saved to: $BACKUP_FILE"
