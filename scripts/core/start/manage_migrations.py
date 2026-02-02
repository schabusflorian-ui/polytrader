#!/usr/bin/env python3
"""
Database migration management script.

This script helps manage SQL migrations for the polytrader database.
"""

import os
import re
from pathlib import Path
from typing import List, Tuple

from polytrader.data.storage.database import get_database
from sqlalchemy import text


def get_migration_files() -> List[Tuple[str, str, Path]]:
    """Get all migration files in order.
    
    Returns:
        List of (version, name, path) tuples sorted by version.
    """
    migrations_dir = Path(__file__).parent.parent / "migrations"
    migration_files = []
    
    for file_path in migrations_dir.glob("*.sql"):
        if file_path.name == "README.md":
            continue
            
        # Extract version from filename (e.g., "001_add_polymarket_schema.sql" -> "001")
        match = re.match(r"(\d+)_(.+)\.sql", file_path.name)
        if match:
            version = match.group(1)
            name = match.group(2).replace("_", " ").title()
            migration_files.append((version, name, file_path))
    
    # Sort by version
    migration_files.sort(key=lambda x: x[0])
    return migration_files


def get_applied_migrations() -> List[str]:
    """Get list of applied migration versions.
    
    Returns:
        List of applied migration versions.
    """
    db = get_database()
    with db.session() as session:
        # Check if migration tracking table exists
        result = session.execute(text("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = 'public' 
                AND table_name = 'schema_migrations'
            )
        """))
        
        if not result.scalar():
            return []
        
        # Get applied migrations
        result = session.execute(text("""
            SELECT version FROM schema_migrations ORDER BY version
        """))
        return [row[0] for row in result]


def apply_migration(version: str, name: str, file_path: Path) -> bool:
    """Apply a single migration.
    
    Args:
        version: Migration version.
        name: Migration name.
        file_path: Path to migration file.
        
    Returns:
        True if successful, False otherwise.
    """
    print(f"Applying migration {version}: {name}...")
    
    try:
        # Read migration file
        with open(file_path, 'r') as f:
            sql = f.read()
        
        db = get_database()
        with db.session() as session:
            # Execute migration
            session.execute(text(sql))
            
            # Record migration
            session.execute(
                text("""
                    INSERT INTO schema_migrations (version, name)
                    VALUES (:version, :name)
                    ON CONFLICT (version) DO NOTHING
                """),
                {"version": version, "name": name}
            )
            
        print(f"✅ Applied migration {version}")
        return True
        
    except Exception as e:
        print(f"❌ Failed to apply migration {version}: {e}")
        return False


def status():
    """Show migration status."""
    print("\n" + "="*60)
    print("DATABASE MIGRATION STATUS")
    print("="*60 + "\n")
    
    applied = set(get_applied_migrations())
    all_migrations = get_migration_files()
    
    print(f"Total migrations: {len(all_migrations)}")
    print(f"Applied migrations: {len(applied)}\n")
    
    pending = []
    
    for version, name, file_path in all_migrations:
        status = "✅ APPLIED" if version in applied else "⏳ PENDING"
        print(f"{version}: {name:<50} {status}")
        
        if version not in applied:
            pending.append((version, name, file_path))
    
    print()
    
    if pending:
        print(f"\n⚠️  {len(pending)} pending migrations")
        return pending
    else:
        print("\n✅ All migrations applied!")
        return []


def migrate():
    """Apply all pending migrations."""
    print("\n" + "="*60)
    print("APPLYING PENDING MIGRATIONS")
    print("="*60 + "\n")
    
    applied = set(get_applied_migrations())
    all_migrations = get_migration_files()
    
    pending = [
        (version, name, path) 
        for version, name, path in all_migrations 
        if version not in applied
    ]
    
    if not pending:
        print("✅ No pending migrations")
        return
    
    print(f"Found {len(pending)} pending migrations\n")
    
    success_count = 0
    for version, name, file_path in pending:
        if apply_migration(version, name, file_path):
            success_count += 1
        else:
            print(f"\n❌ Migration failed. Stopping.")
            break
    
    print(f"\n{'='*60}")
    print(f"Applied {success_count}/{len(pending)} migrations")
    print("="*60 + "\n")


def init():
    """Initialize migration tracking."""
    print("\n" + "="*60)
    print("INITIALIZING MIGRATION TRACKING")
    print("="*60 + "\n")
    
    tracking_file = Path(__file__).parent.parent / "migrations" / "000_create_migration_tracking.sql"
    
    if not tracking_file.exists():
        print("❌ Migration tracking file not found")
        return
    
    print("Creating schema_migrations table...")
    
    try:
        with open(tracking_file, 'r') as f:
            sql = f.read()
        
        db = get_database()
        with db.session() as session:
            session.execute(text(sql))
        
        print("✅ Migration tracking initialized")
        
    except Exception as e:
        print(f"❌ Failed to initialize migration tracking: {e}")


def main():
    """Main entry point."""
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python manage_migrations.py [command]")
        print("\nCommands:")
        print("  init    - Initialize migration tracking")
        print("  status  - Show migration status")
        print("  migrate - Apply all pending migrations")
        return
    
    command = sys.argv[1]
    
    if command == "init":
        init()
    elif command == "status":
        status()
    elif command == "migrate":
        migrate()
    else:
        print(f"Unknown command: {command}")


if __name__ == "__main__":
    main()
