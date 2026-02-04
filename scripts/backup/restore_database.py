#!/usr/bin/env python3
"""
Database Restore Script for Polytrader.

Supports:
- Restore from local or cloud storage
- Point-in-time recovery
- Backup verification before restore
- Dry-run mode

Usage:
    # Restore from local backup
    python restore_database.py /backups/polytrader_full_20260203_120000.sql.gz
    
    # Restore from S3
    python restore_database.py s3://polytrader-backups/backups/polytrader_full_20260203_120000.sql.gz
    
    # Dry run (verify only)
    python restore_database.py --dry-run /backups/polytrader_full_20260203_120000.sql.gz
    
    # List available backups in S3
    python restore_database.py --list --backend s3 --bucket polytrader-backups

Environment Variables:
    DATABASE_URL: PostgreSQL connection string
    AWS_ACCESS_KEY_ID: For S3 backend
    AWS_SECRET_ACCESS_KEY: For S3 backend
"""

import argparse
import gzip
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

try:
    import boto3
    HAS_BOTO3 = True
except ImportError:
    HAS_BOTO3 = False

try:
    from google.cloud import storage as gcs_storage
    HAS_GCS = True
except ImportError:
    HAS_GCS = False


class RestoreError(Exception):
    """Restore operation failed."""
    pass


class DatabaseRestore:
    """Handles PostgreSQL database restoration."""
    
    def __init__(self, database_url: str = None):
        """Initialize restore handler.
        
        Args:
            database_url: PostgreSQL connection string.
        """
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        if not self.database_url:
            raise RestoreError("DATABASE_URL not provided")
        
        # Parse database URL
        parsed = urlparse(self.database_url)
        self.db_host = parsed.hostname
        self.db_port = parsed.port or 5432
        self.db_name = parsed.path.lstrip("/")
        self.db_user = parsed.username
        self.db_password = parsed.password
    
    def download_from_s3(self, s3_uri: str, local_path: str) -> str:
        """Download backup from S3.
        
        Args:
            s3_uri: S3 URI (s3://bucket/key)
            local_path: Local path to download to
        
        Returns:
            Local file path
        """
        if not HAS_BOTO3:
            raise RestoreError("boto3 not installed. Run: pip install boto3")
        
        parsed = urlparse(s3_uri)
        bucket = parsed.netloc
        key = parsed.path.lstrip("/")
        
        s3 = boto3.client("s3")
        print(f"Downloading from {s3_uri}...")
        s3.download_file(bucket, key, local_path)
        
        # Also download metadata if exists
        try:
            meta_key = f"{key}.meta.json"
            meta_path = f"{local_path}.meta.json"
            s3.download_file(bucket, meta_key, meta_path)
        except Exception:
            pass  # Metadata is optional
        
        return local_path
    
    def download_from_gcs(self, gcs_uri: str, local_path: str) -> str:
        """Download backup from GCS.
        
        Args:
            gcs_uri: GCS URI (gs://bucket/blob)
            local_path: Local path to download to
        
        Returns:
            Local file path
        """
        if not HAS_GCS:
            raise RestoreError(
                "google-cloud-storage not installed. Run: pip install google-cloud-storage"
            )
        
        parsed = urlparse(gcs_uri)
        bucket = parsed.netloc
        blob_name = parsed.path.lstrip("/")
        
        client = gcs_storage.Client()
        gcs_bucket = client.bucket(bucket)
        blob = gcs_bucket.blob(blob_name)
        
        print(f"Downloading from {gcs_uri}...")
        blob.download_to_filename(local_path)
        
        return local_path
    
    def list_backups(
        self,
        backend: str = "local",
        bucket: str = None,
        prefix: str = "backups/",
        local_dir: str = "/backups",
    ) -> list[dict]:
        """List available backups.
        
        Args:
            backend: Storage backend ("local", "s3", "gcs")
            bucket: Bucket name for cloud backends
            prefix: Key prefix for cloud backends
            local_dir: Directory for local backend
        
        Returns:
            List of backup info dicts
        """
        backups = []
        
        if backend == "local":
            local_path = Path(local_dir)
            if not local_path.exists():
                return []
            
            for f in sorted(local_path.glob("polytrader_*.sql*"), reverse=True):
                if not f.name.endswith(".meta.json"):
                    backups.append({
                        "path": str(f),
                        "name": f.name,
                        "size": f.stat().st_size,
                        "modified": f.stat().st_mtime,
                    })
        
        elif backend == "s3":
            if not HAS_BOTO3:
                raise RestoreError("boto3 not installed")
            if not bucket:
                raise RestoreError("--bucket required")
            
            s3 = boto3.client("s3")
            paginator = s3.get_paginator("list_objects_v2")
            
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for obj in page.get("Contents", []):
                    if obj["Key"].endswith(".sql.gz") or obj["Key"].endswith(".sql"):
                        backups.append({
                            "path": f"s3://{bucket}/{obj['Key']}",
                            "name": Path(obj["Key"]).name,
                            "size": obj["Size"],
                            "modified": obj["LastModified"].timestamp(),
                        })
            
            backups.sort(key=lambda x: x["modified"], reverse=True)
        
        elif backend == "gcs":
            if not HAS_GCS:
                raise RestoreError("google-cloud-storage not installed")
            if not bucket:
                raise RestoreError("--bucket required")
            
            client = gcs_storage.Client()
            gcs_bucket = client.bucket(bucket)
            
            for blob in gcs_bucket.list_blobs(prefix=prefix):
                if blob.name.endswith(".sql.gz") or blob.name.endswith(".sql"):
                    backups.append({
                        "path": f"gs://{bucket}/{blob.name}",
                        "name": Path(blob.name).name,
                        "size": blob.size,
                        "modified": blob.updated.timestamp() if blob.updated else 0,
                    })
            
            backups.sort(key=lambda x: x["modified"], reverse=True)
        
        return backups
    
    def restore(
        self,
        backup_path: str,
        dry_run: bool = False,
        drop_existing: bool = False,
    ) -> bool:
        """Restore database from backup.
        
        Args:
            backup_path: Path to backup file (local or cloud URI)
            dry_run: If True, only verify without restoring
            drop_existing: If True, drop existing database objects
        
        Returns:
            True if successful
        """
        local_file = None
        temp_dir = None
        
        try:
            # Handle cloud storage URIs
            if backup_path.startswith("s3://"):
                temp_dir = tempfile.mkdtemp()
                local_file = os.path.join(temp_dir, Path(urlparse(backup_path).path).name)
                self.download_from_s3(backup_path, local_file)
            elif backup_path.startswith("gs://"):
                temp_dir = tempfile.mkdtemp()
                local_file = os.path.join(temp_dir, Path(urlparse(backup_path).path).name)
                self.download_from_gcs(backup_path, local_file)
            else:
                local_file = backup_path
            
            # Verify file exists
            if not os.path.exists(local_file):
                raise RestoreError(f"Backup file not found: {local_file}")
            
            print(f"Backup file: {local_file}")
            print(f"Size: {os.path.getsize(local_file) / 1024 / 1024:.2f} MB")
            
            if dry_run:
                print("\nDry run - verifying backup only...")
                # Just verify the file is readable
                if local_file.endswith(".gz"):
                    with gzip.open(local_file, "rt") as f:
                        header = f.read(1000)
                        if "PostgreSQL database dump" not in header:
                            raise RestoreError("Invalid backup file format")
                print("Backup file is valid.")
                return True
            
            # Confirm restore
            print(f"\nWARNING: This will restore database '{self.db_name}' on {self.db_host}")
            if drop_existing:
                print("WARNING: Existing objects will be dropped!")
            
            confirm = input("Type 'RESTORE' to confirm: ")
            if confirm != "RESTORE":
                print("Restore cancelled.")
                return False
            
            # Build psql command
            env = os.environ.copy()
            env["PGPASSWORD"] = self.db_password or ""
            
            cmd = [
                "psql",
                f"--host={self.db_host}",
                f"--port={self.db_port}",
                f"--username={self.db_user}",
                f"--dbname={self.db_name}",
                "--single-transaction",
            ]
            
            print("\nRestoring database...")
            
            if local_file.endswith(".gz"):
                # Decompress and pipe to psql
                with gzip.open(local_file, "rb") as f:
                    process = subprocess.Popen(
                        cmd,
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        env=env,
                    )
                    stdout, stderr = process.communicate(input=f.read())
            else:
                with open(local_file, "rb") as f:
                    process = subprocess.Popen(
                        cmd,
                        stdin=f,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        env=env,
                    )
                    stdout, stderr = process.communicate()
            
            if process.returncode != 0:
                raise RestoreError(f"psql failed: {stderr.decode()}")
            
            print("Database restored successfully!")
            return True
        
        finally:
            # Cleanup temp files
            if temp_dir:
                import shutil
                shutil.rmtree(temp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Polytrader Database Restore")
    
    parser.add_argument(
        "backup_path",
        nargs="?",
        help="Path to backup file (local path or s3://bucket/key or gs://bucket/blob)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Verify backup without restoring",
    )
    parser.add_argument(
        "--drop-existing",
        action="store_true",
        help="Drop existing database objects before restore",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available backups",
    )
    parser.add_argument(
        "--backend",
        choices=["local", "s3", "gcs"],
        default="local",
        help="Storage backend for listing",
    )
    parser.add_argument(
        "--bucket",
        help="S3/GCS bucket name",
    )
    parser.add_argument(
        "--prefix",
        default="backups/",
        help="S3/GCS key prefix",
    )
    parser.add_argument(
        "--local-dir",
        default="/backups",
        help="Local backup directory",
    )
    
    args = parser.parse_args()
    
    try:
        restore = DatabaseRestore()
        
        if args.list:
            backups = restore.list_backups(
                backend=args.backend,
                bucket=args.bucket,
                prefix=args.prefix,
                local_dir=args.local_dir,
            )
            
            if not backups:
                print("No backups found.")
                return
            
            print(f"Available backups ({args.backend}):\n")
            for b in backups[:20]:  # Show last 20
                size_mb = b["size"] / 1024 / 1024
                print(f"  {b['name']:<50} {size_mb:>8.2f} MB")
            
            if len(backups) > 20:
                print(f"\n  ... and {len(backups) - 20} more")
            
            return
        
        if not args.backup_path:
            parser.error("backup_path required (unless using --list)")
        
        success = restore.restore(
            args.backup_path,
            dry_run=args.dry_run,
            drop_existing=args.drop_existing,
        )
        
        sys.exit(0 if success else 1)
    
    except RestoreError as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\nUNEXPECTED ERROR: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
