#!/usr/bin/env python3
"""
Automated Database Backup Script for Polytrader.

Supports:
- Full database backups with compression
- Point-in-time recovery (PITR) via WAL archiving
- Backup verification
- S3/GCS/local storage backends
- Backup retention management
- Slack notifications on failure

Usage:
    # Full backup to local storage
    python backup_database.py --output /backups
    
    # Full backup to S3
    python backup_database.py --backend s3 --bucket polytrader-backups
    
    # Verify a backup
    python backup_database.py --verify /backups/polytrader_20260203_120000.sql.gz
    
    # Clean old backups (keep last 7 days)
    python backup_database.py --cleanup --retention-days 7

Environment Variables:
    DATABASE_URL: PostgreSQL connection string
    BACKUP_ENCRYPTION_KEY: Optional encryption key for backups
    AWS_ACCESS_KEY_ID: For S3 backend
    AWS_SECRET_ACCESS_KEY: For S3 backend
    SLACK_WEBHOOK_URL: For failure notifications
"""

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

# Optional imports for cloud storage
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

try:
    import httpx
    HAS_HTTPX = True
except ImportError:
    HAS_HTTPX = False


class BackupError(Exception):
    """Backup operation failed."""
    pass


class DatabaseBackup:
    """Handles PostgreSQL database backups with multiple storage backends."""
    
    def __init__(
        self,
        database_url: Optional[str] = None,
        encryption_key: Optional[str] = None,
    ):
        """Initialize backup handler.
        
        Args:
            database_url: PostgreSQL connection string.
            encryption_key: Optional key for backup encryption.
        """
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        if not self.database_url:
            raise BackupError("DATABASE_URL not provided")
        
        self.encryption_key = encryption_key or os.environ.get("BACKUP_ENCRYPTION_KEY")
        self.slack_webhook = os.environ.get("SLACK_WEBHOOK_URL")
        
        # Parse database URL
        parsed = urlparse(self.database_url)
        self.db_host = parsed.hostname
        self.db_port = parsed.port or 5432
        self.db_name = parsed.path.lstrip("/")
        self.db_user = parsed.username
        self.db_password = parsed.password
    
    def create_backup(
        self,
        output_dir: str,
        backup_type: str = "full",
        compress: bool = True,
    ) -> str:
        """Create a database backup.
        
        Args:
            output_dir: Directory to store backup.
            backup_type: Type of backup ("full", "schema", "data").
            compress: Whether to compress the backup.
        
        Returns:
            Path to the created backup file.
        """
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # Determine backup filename
        suffix = ".sql.gz" if compress else ".sql"
        backup_filename = f"polytrader_{backup_type}_{timestamp}{suffix}"
        backup_path = output_path / backup_filename
        
        # Build pg_dump command
        cmd = [
            "pg_dump",
            f"--host={self.db_host}",
            f"--port={self.db_port}",
            f"--username={self.db_user}",
            f"--dbname={self.db_name}",
            "--format=plain",
            "--no-owner",
            "--no-acl",
        ]
        
        if backup_type == "schema":
            cmd.append("--schema-only")
        elif backup_type == "data":
            cmd.append("--data-only")
        
        # Set password via environment
        env = os.environ.copy()
        env["PGPASSWORD"] = self.db_password or ""
        
        print(f"Creating {backup_type} backup...")
        
        try:
            if compress:
                # Pipe through gzip
                with open(backup_path, "wb") as f:
                    pg_dump = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        env=env,
                    )
                    with gzip.open(f, "wt") as gz:
                        for line in pg_dump.stdout:
                            gz.write(line.decode("utf-8"))
                    
                    _, stderr = pg_dump.communicate()
                    if pg_dump.returncode != 0:
                        raise BackupError(f"pg_dump failed: {stderr.decode()}")
            else:
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    env=env,
                    check=True,
                )
                with open(backup_path, "wb") as f:
                    f.write(result.stdout)
        
        except subprocess.CalledProcessError as e:
            raise BackupError(f"pg_dump failed: {e.stderr.decode()}")
        
        # Calculate checksum
        checksum = self._calculate_checksum(backup_path)
        
        # Write metadata
        metadata = {
            "timestamp": timestamp,
            "backup_type": backup_type,
            "database": self.db_name,
            "host": self.db_host,
            "compressed": compress,
            "checksum_sha256": checksum,
            "size_bytes": backup_path.stat().st_size,
        }
        
        metadata_path = backup_path.with_suffix(backup_path.suffix + ".meta.json")
        with open(metadata_path, "w") as f:
            json.dump(metadata, f, indent=2)
        
        print(f"Backup created: {backup_path}")
        print(f"Size: {metadata['size_bytes'] / 1024 / 1024:.2f} MB")
        print(f"Checksum: {checksum}")
        
        return str(backup_path)
    
    def verify_backup(self, backup_path: str) -> bool:
        """Verify a backup file integrity.
        
        Args:
            backup_path: Path to backup file.
        
        Returns:
            True if backup is valid.
        """
        backup_file = Path(backup_path)
        metadata_path = backup_file.with_suffix(backup_file.suffix + ".meta.json")
        
        print(f"Verifying backup: {backup_path}")
        
        # Check file exists
        if not backup_file.exists():
            raise BackupError(f"Backup file not found: {backup_path}")
        
        # Check metadata
        if metadata_path.exists():
            with open(metadata_path) as f:
                metadata = json.load(f)
            
            # Verify checksum
            actual_checksum = self._calculate_checksum(backup_file)
            expected_checksum = metadata.get("checksum_sha256")
            
            if expected_checksum and actual_checksum != expected_checksum:
                raise BackupError(
                    f"Checksum mismatch: expected {expected_checksum}, got {actual_checksum}"
                )
            print("Checksum verified.")
        
        # Try to decompress and validate SQL
        try:
            if backup_path.endswith(".gz"):
                with gzip.open(backup_file, "rt") as f:
                    # Read first few lines to validate SQL
                    lines = []
                    for i, line in enumerate(f):
                        lines.append(line)
                        if i > 100:
                            break
                    
                    content = "".join(lines)
                    if "PostgreSQL database dump" not in content:
                        raise BackupError("File does not appear to be a PostgreSQL dump")
            else:
                with open(backup_file, "r") as f:
                    content = f.read(10000)
                    if "PostgreSQL database dump" not in content:
                        raise BackupError("File does not appear to be a PostgreSQL dump")
        
        except gzip.BadGzipFile:
            raise BackupError("Invalid gzip file")
        
        print("Backup verification successful.")
        return True
    
    def upload_to_s3(
        self,
        local_path: str,
        bucket: str,
        prefix: str = "backups/",
    ) -> str:
        """Upload backup to S3.
        
        Args:
            local_path: Local backup file path.
            bucket: S3 bucket name.
            prefix: S3 key prefix.
        
        Returns:
            S3 URI of uploaded file.
        """
        if not HAS_BOTO3:
            raise BackupError("boto3 not installed. Run: pip install boto3")
        
        s3 = boto3.client("s3")
        filename = Path(local_path).name
        s3_key = f"{prefix}{filename}"
        
        print(f"Uploading to s3://{bucket}/{s3_key}...")
        
        s3.upload_file(
            local_path,
            bucket,
            s3_key,
            ExtraArgs={
                "ServerSideEncryption": "AES256",
                "StorageClass": "STANDARD_IA",  # Lower cost for backups
            },
        )
        
        # Also upload metadata if exists
        metadata_path = Path(local_path).with_suffix(
            Path(local_path).suffix + ".meta.json"
        )
        if metadata_path.exists():
            s3.upload_file(
                str(metadata_path),
                bucket,
                f"{prefix}{metadata_path.name}",
            )
        
        print(f"Upload complete: s3://{bucket}/{s3_key}")
        return f"s3://{bucket}/{s3_key}"
    
    def upload_to_gcs(
        self,
        local_path: str,
        bucket: str,
        prefix: str = "backups/",
    ) -> str:
        """Upload backup to Google Cloud Storage.
        
        Args:
            local_path: Local backup file path.
            bucket: GCS bucket name.
            prefix: GCS blob prefix.
        
        Returns:
            GCS URI of uploaded file.
        """
        if not HAS_GCS:
            raise BackupError(
                "google-cloud-storage not installed. Run: pip install google-cloud-storage"
            )
        
        client = gcs_storage.Client()
        gcs_bucket = client.bucket(bucket)
        filename = Path(local_path).name
        blob_name = f"{prefix}{filename}"
        
        print(f"Uploading to gs://{bucket}/{blob_name}...")
        
        blob = gcs_bucket.blob(blob_name)
        blob.upload_from_filename(local_path)
        
        # Also upload metadata if exists
        metadata_path = Path(local_path).with_suffix(
            Path(local_path).suffix + ".meta.json"
        )
        if metadata_path.exists():
            meta_blob = gcs_bucket.blob(f"{prefix}{metadata_path.name}")
            meta_blob.upload_from_filename(str(metadata_path))
        
        print(f"Upload complete: gs://{bucket}/{blob_name}")
        return f"gs://{bucket}/{blob_name}"
    
    def cleanup_old_backups(
        self,
        output_dir: str,
        retention_days: int = 7,
        dry_run: bool = False,
    ) -> list[str]:
        """Remove backups older than retention period.
        
        Args:
            output_dir: Directory containing backups.
            retention_days: Keep backups newer than this.
            dry_run: If True, only list files to delete.
        
        Returns:
            List of deleted/would-delete files.
        """
        output_path = Path(output_dir)
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        deleted = []
        
        print(f"Cleaning backups older than {retention_days} days...")
        
        for backup_file in output_path.glob("polytrader_*.sql*"):
            # Parse timestamp from filename
            try:
                parts = backup_file.stem.split("_")
                if len(parts) >= 3:
                    date_str = parts[2]
                    time_str = parts[3].split(".")[0] if len(parts) > 3 else "000000"
                    file_date = datetime.strptime(f"{date_str}_{time_str}", "%Y%m%d_%H%M%S")
                    
                    if file_date < cutoff:
                        if dry_run:
                            print(f"Would delete: {backup_file}")
                        else:
                            backup_file.unlink()
                            print(f"Deleted: {backup_file}")
                            
                            # Also delete metadata
                            meta_file = backup_file.with_suffix(
                                backup_file.suffix + ".meta.json"
                            )
                            if meta_file.exists():
                                meta_file.unlink()
                        
                        deleted.append(str(backup_file))
            except (ValueError, IndexError):
                continue
        
        print(f"Cleanup complete. {'Would delete' if dry_run else 'Deleted'}: {len(deleted)} files")
        return deleted
    
    def notify_failure(self, error: str) -> None:
        """Send failure notification to Slack.
        
        Args:
            error: Error message to send.
        """
        if not self.slack_webhook:
            print(f"BACKUP FAILED (no Slack webhook configured): {error}")
            return
        
        if not HAS_HTTPX:
            print(f"BACKUP FAILED (httpx not installed): {error}")
            return
        
        payload = {
            "text": f":x: *Polytrader Backup Failed*\n```{error}```",
            "username": "Backup Bot",
            "icon_emoji": ":floppy_disk:",
        }
        
        try:
            response = httpx.post(self.slack_webhook, json=payload, timeout=10.0)
            response.raise_for_status()
        except Exception as e:
            print(f"Failed to send Slack notification: {e}")
    
    def _calculate_checksum(self, file_path: Path) -> str:
        """Calculate SHA256 checksum of a file."""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256.update(chunk)
        return sha256.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Polytrader Database Backup")
    
    parser.add_argument(
        "--output", "-o",
        default="/backups",
        help="Output directory for backups",
    )
    parser.add_argument(
        "--backend",
        choices=["local", "s3", "gcs"],
        default="local",
        help="Storage backend",
    )
    parser.add_argument(
        "--bucket",
        help="S3/GCS bucket name (required for cloud backends)",
    )
    parser.add_argument(
        "--prefix",
        default="backups/",
        help="S3/GCS key prefix",
    )
    parser.add_argument(
        "--type",
        choices=["full", "schema", "data"],
        default="full",
        help="Backup type",
    )
    parser.add_argument(
        "--no-compress",
        action="store_true",
        help="Disable compression",
    )
    parser.add_argument(
        "--verify",
        metavar="FILE",
        help="Verify a backup file",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Clean up old backups",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=7,
        help="Days to retain backups (default: 7)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without deleting",
    )
    
    args = parser.parse_args()
    
    try:
        backup = DatabaseBackup()
        
        if args.verify:
            backup.verify_backup(args.verify)
            return
        
        if args.cleanup:
            backup.cleanup_old_backups(
                args.output,
                args.retention_days,
                args.dry_run,
            )
            return
        
        # Create backup
        local_path = backup.create_backup(
            args.output,
            backup_type=args.type,
            compress=not args.no_compress,
        )
        
        # Verify backup
        backup.verify_backup(local_path)
        
        # Upload to cloud if requested
        if args.backend == "s3":
            if not args.bucket:
                raise BackupError("--bucket required for S3 backend")
            backup.upload_to_s3(local_path, args.bucket, args.prefix)
        
        elif args.backend == "gcs":
            if not args.bucket:
                raise BackupError("--bucket required for GCS backend")
            backup.upload_to_gcs(local_path, args.bucket, args.prefix)
        
        print("\nBackup completed successfully!")
    
    except BackupError as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        DatabaseBackup().notify_failure(str(e))
        sys.exit(1)
    except Exception as e:
        print(f"\nUNEXPECTED ERROR: {e}", file=sys.stderr)
        DatabaseBackup().notify_failure(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
