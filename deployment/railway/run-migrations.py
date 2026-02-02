#!/usr/bin/env python3
"""
Run all database migrations on Railway.

This script runs all SQL migrations in order to set up the database schema.
Run once after deploying:
    railway run python deployment/railway/run-migrations.py

Or locally:
    DATABASE_URL=your-railway-db-url python deployment/railway/run-migrations.py
"""

import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / 'src'))


def get_migration_files():
    """Get all migration files sorted by number."""
    migrations_dir = Path(__file__).parent.parent.parent / 'migrations'
    
    if not migrations_dir.exists():
        print(f"ERROR: Migrations directory not found: {migrations_dir}")
        return []
    
    files = list(migrations_dir.glob('*.sql'))
    
    # Sort by the numeric prefix
    def sort_key(f):
        name = f.stem
        # Handle formats like "001_name", "006b_name", "025c_name"
        parts = name.split('_')[0]
        # Extract numeric part
        num = ''
        suffix = ''
        for char in parts:
            if char.isdigit():
                num += char
            else:
                suffix += char
        return (int(num) if num else 0, suffix)
    
    return sorted(files, key=sort_key)


def run_migrations():
    """Run all pending migrations."""
    print("=" * 60)
    print("POLYTRADER DATABASE MIGRATIONS")
    print("=" * 60)
    print()
    
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        print("ERROR: DATABASE_URL environment variable not set")
        print("Run this via Railway CLI: railway run python deployment/railway/run-migrations.py")
        return 1
    
    # Handle Railway's postgres:// vs postgresql://
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
    
    # Display connection info (masked)
    display_url = database_url.split('@')[-1] if '@' in database_url else 'local'
    print(f"Database: {display_url}")
    print()
    
    try:
        from sqlalchemy import create_engine, text
        
        engine = create_engine(database_url)
        
        # Get migration files
        migration_files = get_migration_files()
        
        if not migration_files:
            print("No migration files found!")
            return 1
        
        print(f"Found {len(migration_files)} migration files")
        print()
        
        # Create migration tracking table if it doesn't exist
        with engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS _migrations (
                    id SERIAL PRIMARY KEY,
                    filename VARCHAR(255) NOT NULL UNIQUE,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.commit()
            
            # Get already applied migrations
            result = conn.execute(text("SELECT filename FROM _migrations"))
            applied = {row[0] for row in result}
        
        # Run pending migrations
        pending = [f for f in migration_files if f.name not in applied]
        
        if not pending:
            print("All migrations already applied!")
            print()
            print("=" * 60)
            print("MIGRATIONS COMPLETE")
            print("=" * 60)
            return 0
        
        print(f"Pending migrations: {len(pending)}")
        print()
        
        success_count = 0
        skip_count = 0
        error_count = 0
        
        for migration_file in pending:
            print(f"Running: {migration_file.name}...")
            
            try:
                sql = migration_file.read_text()
                
                # Skip empty files
                if not sql.strip():
                    print(f"  Skipped (empty)")
                    skip_count += 1
                    continue
                
                with engine.connect() as conn:
                    # Execute migration
                    # Split by semicolons but handle edge cases
                    statements = [s.strip() for s in sql.split(';') if s.strip()]
                    
                    for statement in statements:
                        # Skip comments-only statements
                        lines = [l for l in statement.split('\n') if l.strip() and not l.strip().startswith('--')]
                        if not lines:
                            continue
                        
                        try:
                            conn.execute(text(statement))
                        except Exception as e:
                            # Some errors are expected (e.g., "already exists")
                            error_msg = str(e).lower()
                            if 'already exists' in error_msg or 'duplicate' in error_msg:
                                pass  # Ignore idempotent errors
                            else:
                                raise
                    
                    # Record migration as applied
                    conn.execute(
                        text("INSERT INTO _migrations (filename) VALUES (:filename) ON CONFLICT DO NOTHING"),
                        {"filename": migration_file.name}
                    )
                    conn.commit()
                
                print(f"  OK")
                success_count += 1
                
            except Exception as e:
                print(f"  ERROR: {e}")
                error_count += 1
                # Continue with other migrations
        
        print()
        print("=" * 60)
        print(f"MIGRATIONS COMPLETE")
        print(f"  Applied: {success_count}")
        print(f"  Skipped: {skip_count}")
        print(f"  Errors: {error_count}")
        print("=" * 60)
        
        return 0 if error_count == 0 else 1
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(run_migrations())
