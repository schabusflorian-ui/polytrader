#!/usr/bin/env python3
"""Helper script to get public DATABASE_URL from Railway environment."""

import os
import sys

# This script runs inside Railway to show the DATABASE_URL
# Railway provides public access URLs for PostgreSQL

def main():
    db_url = os.environ.get("DATABASE_URL", "")

    if not db_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    print("=" * 80)
    print("RAILWAY DATABASE CONNECTION")
    print("=" * 80)
    print(f"DATABASE_URL: {db_url}")
    print()

    # Parse and show details
    if "postgresql://" in db_url or "postgres://" in db_url:
        parts = db_url.replace("postgresql://", "").replace("postgres://", "").split("@")
        if len(parts) == 2:
            credentials = parts[0]
            host_db = parts[1]

            user_pass = credentials.split(":")
            host_port_db = host_db.split("/")
            host_port = host_port_db[0].split(":")

            print(f"User: {user_pass[0]}")
            print(f"Password: {user_pass[1] if len(user_pass) > 1 else 'N/A'}")
            print(f"Host: {host_port[0]}")
            print(f"Port: {host_port[1] if len(host_port) > 1 else '5432'}")
            print(f"Database: {host_port_db[1] if len(host_port_db) > 1 else 'postgres'}")
            print()

    # Check all environment variables for public URLs
    print("Checking for public database URLs...")
    for key, value in os.environ.items():
        if "DATABASE" in key.upper() or "POSTGRES" in key.upper():
            if key != "DATABASE_URL":
                print(f"{key}: {value}")

    print()
    print("Note: If host is '*.railway.internal', database is only accessible from within Railway.")
    print("Check Railway dashboard for public connection string with external host.")

if __name__ == "__main__":
    main()
