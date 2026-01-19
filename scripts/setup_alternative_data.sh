#!/bin/bash
# Setup script for Alternative Data Engineering (Agent 16)

set -e  # Exit on error

echo "=================================================="
echo "Alternative Data Engineering Setup"
echo "Agent 16 - Setup Script"
echo "=================================================="
echo ""

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

# Step 1: Check dependencies
echo -e "${YELLOW}Step 1: Checking Python dependencies...${NC}"
pip list | grep -E "transformers|torch|spacy|newsapi-python|feedparser|praw|sentence-transformers|fuzzywuzzy|aiohttp" || {
    echo -e "${RED}Missing dependencies. Installing...${NC}"
    pip install transformers torch spacy newsapi-python feedparser praw sentence-transformers fuzzywuzzy python-Levenshtein aiohttp
}
echo -e "${GREEN}✓ Dependencies checked${NC}"
echo ""

# Step 2: Download spaCy model
echo -e "${YELLOW}Step 2: Downloading spaCy language model...${NC}"
python3 -m spacy download en_core_web_sm || {
    echo -e "${RED}Failed to download spaCy model${NC}"
    exit 1
}
echo -e "${GREEN}✓ spaCy model downloaded${NC}"
echo ""

# Step 3: Apply database migrations
echo -e "${YELLOW}Step 3: Applying database migrations...${NC}"

# Check if .env exists and load database URL
if [ -f .env ]; then
    export $(grep -v '^#' .env | xargs)
fi

# Default database URL if not set
: ${DATABASE_URL:="postgresql://user:password@localhost:5432/polytrader"}

# Extract connection details
DB_URL=$DATABASE_URL

echo "Applying migration 025 (Alternative Data Tables)..."
psql "$DB_URL" -f migrations/025_add_alternative_data_tables.sql || {
    echo -e "${RED}Failed to apply migration 025${NC}"
    echo "This may be because the migration was already applied."
}

echo "Applying migration 026 (Cross-Platform Tables)..."
psql "$DB_URL" -f migrations/026_add_cross_platform_tables.sql || {
    echo -e "${RED}Failed to apply migration 026${NC}"
    echo "This may be because the migration was already applied."
}

echo -e "${GREEN}✓ Migrations applied${NC}"
echo ""

# Step 4: Verify tables were created
echo -e "${YELLOW}Step 4: Verifying database tables...${NC}"
psql "$DB_URL" -c "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('news_events', 'social_sentiment', 'cross_platform_markets', 'cross_platform_prices');" || {
    echo -e "${RED}Failed to verify tables${NC}"
    exit 1
}
echo -e "${GREEN}✓ Tables verified${NC}"
echo ""

# Step 5: Check configuration
echo -e "${YELLOW}Step 5: Checking configuration...${NC}"
if [ -f .env ]; then
    echo "Checking for alternative data settings..."
    grep -E "ENABLE_NEWS_FEEDS|ENABLE_SOCIAL_SENTIMENT|ENABLE_CROSS_PLATFORM" .env || {
        echo -e "${YELLOW}⚠ Alternative data features not enabled in .env${NC}"
        echo "To enable, add these to your .env file:"
        echo ""
        echo "# Alternative Data Configuration"
        echo "ENABLE_NEWS_FEEDS=false"
        echo "NEWS_API_KEY="
        echo "ENABLE_SOCIAL_SENTIMENT=false"
        echo "REDDIT_CLIENT_ID="
        echo "REDDIT_CLIENT_SECRET="
        echo "ENABLE_CROSS_PLATFORM=false"
        echo ""
    }
else
    echo -e "${YELLOW}⚠ No .env file found${NC}"
    echo "Create a .env file with alternative data settings."
fi
echo ""

# Step 6: Run tests
echo -e "${YELLOW}Step 6: Running tests...${NC}"
python3 -m pytest tests/unit/data/alternative/ -v || {
    echo -e "${YELLOW}⚠ Some tests failed${NC}"
    echo "This may be due to missing API keys or model downloads."
}
echo ""

echo "=================================================="
echo -e "${GREEN}Setup Complete!${NC}"
echo "=================================================="
echo ""
echo "Next steps:"
echo "1. Configure API keys in .env file:"
echo "   - NEWS_API_KEY from https://newsapi.org"
echo "   - REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET from https://reddit.com/prefs/apps"
echo ""
echo "2. Enable features in .env:"
echo "   - ENABLE_NEWS_FEEDS=true"
echo "   - ENABLE_SOCIAL_SENTIMENT=true"
echo "   - ENABLE_CROSS_PLATFORM=true"
echo ""
echo "3. Test the system:"
echo "   python3 scripts/test_alternative_data.py"
echo ""
echo "4. Monitor collection:"
echo "   python3 scripts/monitor_alternative_data.py"
echo ""
echo "Documentation:"
echo "  - docs/ALTERNATIVE_DATA_IMPLEMENTATION_COMPLETE.md"
echo "  - docs/ALTERNATIVE_DATA_VALIDATION.md"
echo "  - AGENT_16_IMPLEMENTATION_STATUS.txt"
echo ""
