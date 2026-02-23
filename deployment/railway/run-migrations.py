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
import re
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
        return (int(num) if num else 999, suffix, name)
    
    return sorted(files, key=sort_key)


def should_skip_migration(filename: str, sql_content: str) -> tuple[bool, str]:
    """Check if migration should be skipped for Railway/PostgreSQL.
    
    Returns: (should_skip, reason)
    """
    filename_lower = filename.lower()
    
    # Skip SQLite-specific migrations
    if 'sqlite' in filename_lower:
        return True, "SQLite-specific migration"
    
    # Skip if contains SQLite-specific functions
    if 'randomblob' in sql_content.lower():
        return True, "Contains SQLite-specific function (randomblob)"
    
    if 'autoincrement' in sql_content.lower() and 'serial' not in sql_content.lower():
        return True, "Contains SQLite AUTOINCREMENT syntax"
    
    # Skip TimescaleDB migrations ONLY if they require the extension WITHOUT fallback handling
    # Migrations with proper exception handling (DO $$ ... EXCEPTION ... END$$) can run safely
    if 'create_hypertable' in sql_content.lower():
        # Check if migration has proper exception handling
        has_exception_handling = (
            'exception' in sql_content.lower() and
            ('when undefined_function' in sql_content.lower() or 'when others' in sql_content.lower())
        )
        if not has_exception_handling:
            return True, "Requires TimescaleDB extension (no fallback handling)"
        # Migration has proper fallback - allow it to run
    
    return False, ""


def _has_sql_content(stmt: str) -> bool:
    """True if statement has SQL after stripping leading comment and blank lines."""
    for line in stmt.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("--"):
            continue
        return True
    return False


def execute_sql_safely(conn, sql: str, filename: str) -> tuple[bool, str]:
    """Execute SQL handling dollar-quoted strings and other PostgreSQL specifics.
    
    Returns: (success, error_message)
    """
    from sqlalchemy import text
    
    # Don't split by semicolon if there are dollar-quoted blocks
    # Instead, execute the whole file as one statement
    if '$$' in sql:
        # Execute entire content as single statement
        try:
            conn.execute(text(sql))
            conn.commit()
            return True, ""
        except Exception as e:
            error_msg = str(e).lower()
            # Ignore "already exists" errors (idempotent)
            if 'already exists' in error_msg or 'duplicate' in error_msg:
                conn.rollback()
                return True, ""
            conn.rollback()
            return False, str(e)
    
    # Strip whole-line -- comments and blank lines so semicolons in comments don't split statements
    lines = sql.split('\n')
    sql_to_split = '\n'.join(line for line in lines if line.strip() and not line.strip().startswith('--'))

    # For simple SQL without dollar quotes, split by semicolon
    # but be careful about strings
    statements = []
    current = []
    in_string = False
    string_char = None

    for char in sql_to_split:
        if char in ("'", '"') and not in_string:
            in_string = True
            string_char = char
        elif char == string_char and in_string:
            in_string = False
            string_char = None
        
        if char == ';' and not in_string:
            stmt = ''.join(current).strip()
            if _has_sql_content(stmt):
                statements.append(stmt)
            current = []
        else:
            current.append(char)
    
    # Don't forget the last statement
    stmt = ''.join(current).strip()
    if _has_sql_content(stmt):
        statements.append(stmt)
    
    # Execute each statement
    for statement in statements:
        # Skip empty or comment-only statements
        lines = [l.strip() for l in statement.split('\n') 
                 if l.strip() and not l.strip().startswith('--')]
        if not lines:
            continue
        
        try:
            conn.execute(text(statement))
        except Exception as e:
            error_msg = str(e).lower()
            # Ignore idempotent errors - but MUST rollback to clear aborted transaction state
            # Common patterns:
            #   - "already exists" - table, index, constraint already created
            #   - "duplicate" - unique constraint violation (e.g., duplicate migration record)
            #   - "does not exist" - dropping something that was already dropped
            #   - "role" + "does not exist" - granting permissions to non-existent user
            #   - "violates foreign key" - FK to non-existent table (ignore, not critical)
            #   - "relation" + "does not exist" - referencing non-existent table in grant
            # IMPORTANT: Only treat "does not exist" as idempotent for DROP operations
            # Not for SELECT/INSERT which means a dependency is missing
            statement_lower = statement.lower().strip()
            is_drop = statement_lower.startswith('drop ')

            idempotent_patterns = [
                'already exists',
                'duplicate',
                'role "polytrader"',
                'permission denied',  # Ignore permission issues in shared hosting
            ]
            # Only treat "does not exist" as idempotent for DROP operations
            if is_drop:
                idempotent_patterns.append('does not exist')
            if any(x in error_msg for x in idempotent_patterns):
                conn.rollback()
                continue
            conn.rollback()
            return False, str(e)
    
    conn.commit()
    return True, ""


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
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    status VARCHAR(50) DEFAULT 'applied'
                )
            """))
            conn.commit()
            
            # Add status column if it doesn't exist (for older table versions)
            try:
                conn.execute(text("""
                    ALTER TABLE _migrations ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'applied'
                """))
                conn.commit()
            except Exception:
                pass  # Column might already exist
            
            # Get already applied migrations (handle both old and new schema)
            try:
                result = conn.execute(text("SELECT filename FROM _migrations WHERE status = 'applied'"))
            except Exception:
                # Fallback for old schema without status column
                result = conn.execute(text("SELECT filename FROM _migrations"))
            applied = {row[0] for row in result}
        
        # Run pending migrations
        pending = [f for f in migration_files if f.name not in applied]
        
        if not pending:
            print("All migrations already applied!")
            return 0
        
        print(f"Pending migrations: {len(pending)}")
        print()
        
        success_count = 0
        skip_count = 0
        error_count = 0
        
        for migration_file in pending:
            sql = migration_file.read_text()
            
            # Check if should skip
            should_skip, skip_reason = should_skip_migration(migration_file.name, sql)
            if should_skip:
                print(f"Skipping: {migration_file.name} ({skip_reason})")
                skip_count += 1
                # Mark as skipped in tracking table
                with engine.connect() as conn:
                    conn.execute(
                        text("INSERT INTO _migrations (filename, status) VALUES (:f, 'skipped') ON CONFLICT (filename) DO NOTHING"),
                        {"f": migration_file.name}
                    )
                    conn.commit()
                continue
            
            # Skip empty files
            if not sql.strip():
                print(f"Skipping: {migration_file.name} (empty)")
                skip_count += 1
                continue
            
            print(f"Running: {migration_file.name}...", end=" ", flush=True)
            
            with engine.connect() as conn:
                success, error = execute_sql_safely(conn, sql, migration_file.name)
                
                if success:
                    # Record migration as applied
                    conn.execute(
                        text("INSERT INTO _migrations (filename, status) VALUES (:f, 'applied') ON CONFLICT (filename) DO UPDATE SET status = 'applied'"),
                        {"f": migration_file.name}
                    )
                    conn.commit()
                    print("OK")
                    success_count += 1
                else:
                    print(f"ERROR")
                    # Only print first line of error
                    error_lines = error.split('\n')
                    print(f"  {error_lines[0][:100]}")
                    error_count += 1
        
        print()
        print("=" * 60)
        print(f"MIGRATIONS COMPLETE")
        print(f"  Applied: {success_count}")
        print(f"  Skipped: {skip_count}")
        print(f"  Errors:  {error_count}")
        print("=" * 60)
        
        # Return non-zero if any migrations failed (errors should be investigated)
        if error_count > 0:
            print(f"\nWARNING: {error_count} migration(s) had errors. Check output above.")
            return 1
        return 0
        
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(run_migrations())
