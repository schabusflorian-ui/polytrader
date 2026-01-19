#!/bin/bash
# Find PostgreSQL installation

echo "Searching for PostgreSQL installation..."

# Common locations
LOCATIONS=(
    "/usr/local/bin/psql"
    "/opt/homebrew/bin/psql"
    "/Library/PostgreSQL/14/bin/psql"
    "/Library/PostgreSQL/15/bin/psql"
    "/Applications/Postgres.app/Contents/Versions/latest/bin/psql"
    "$HOME/.local/bin/psql"
)

FOUND=false

for location in "${LOCATIONS[@]}"; do
    if [ -f "$location" ]; then
        echo "✓ Found PostgreSQL at: $location"
        FOUND=true
        
        # Get version
        "$location" --version 2>/dev/null || echo "  (Could not get version)"
        
        # Add to PATH for this session
        export PATH="$(dirname "$location"):$PATH"
        echo "  Added to PATH for this session"
    fi
done

if [ "$FOUND" = false ]; then
    echo "✗ PostgreSQL not found in common locations"
    echo ""
    echo "Please add PostgreSQL to your PATH:"
    echo ""
    echo "For Homebrew (Intel Mac):"
    echo "  export PATH=\"/usr/local/opt/postgresql@14/bin:\$PATH\""
    echo ""
    echo "For Homebrew (Apple Silicon):"
    echo "  export PATH=\"/opt/homebrew/opt/postgresql@14/bin:\$PATH\""
    echo ""
    echo "For Postgres.app:"
    echo "  export PATH=\"/Applications/Postgres.app/Contents/Versions/latest/bin:\$PATH\""
    echo ""
    echo "Add to ~/.zshrc or ~/.bash_profile to make permanent"
else
    echo ""
    echo "Testing connection..."
    if command -v psql &> /dev/null; then
        pg_isready 2>&1 || echo "PostgreSQL may not be running"
    fi
fi
