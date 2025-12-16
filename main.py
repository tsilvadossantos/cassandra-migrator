#!/usr/bin/env python3
"""Cassandra Migrator - Schema migration tool for Cassandra."""
import os
import re
import hashlib
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path
from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

@dataclass
class MigrationConfig:
    hosts: list[str] = None
    port: int = 9042
    keyspace: str = "my_keyspace"
    username: str = None
    password: str = None
    migrations_dir: str = "migrations"
    migrations_table: str = "schema_migrations"

    def __post_init__(self):
        if self.hosts is None:
            self.hosts = ["localhost"]

class Migration:
    def __init__(self, version: str, name: str, path: Path):
        self.version = version
        self.name = name
        self.path = path
        self.checksum = self._calculate_checksum()

    def _calculate_checksum(self) -> str:
        content = self.path.read_text()
        return hashlib.md5(content.encode()).hexdigest()

    def get_cql(self) -> str:
        return self.path.read_text()

    def __repr__(self):
        return f"Migration({self.version}: {self.name})"


class CassandraMigrator:
    def __init__(self, config: MigrationConfig):
        self.config = config
        self._connect()

    def _connect(self):
        auth = None
        if self.config.username and self.config.password:
            auth = PlainTextAuthProvider(self.config.username, self.config.password)

        self.cluster = Cluster(
            self.config.hosts,
            port=self.config.port,
            auth_provider=auth
        )
        self.session = self.cluster.connect()
        self._ensure_keyspace()
        self.session.set_keyspace(self.config.keyspace)
        self._ensure_migrations_table()

    def _ensure_keyspace(self):
        self.session.execute(f"""
            CREATE KEYSPACE IF NOT EXISTS {self.config.keyspace}
            WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': 1}}
        """)

    def _ensure_migrations_table(self):
        self.session.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.config.migrations_table} (
                version text PRIMARY KEY,
                name text,
                checksum text,
                applied_at timestamp
            )
        """)

    def _get_applied_migrations(self) -> dict[str, dict]:
        rows = self.session.execute(f"SELECT * FROM {self.config.migrations_table}")
        return {row.version: {"name": row.name, "checksum": row.checksum} for row in rows}

    def _load_migrations(self) -> list[Migration]:
        migrations_path = Path(self.config.migrations_dir)
        if not migrations_path.exists():
            migrations_path.mkdir(parents=True)
            return []

        migrations = []
        pattern = re.compile(r"^V(\d+)__(.+)\.cql$")

        for file in sorted(migrations_path.glob("V*.cql")):
            match = pattern.match(file.name)
            if match:
                version = match.group(1)
                name = match.group(2).replace("_", " ")
                migrations.append(Migration(version, name, file))

        return migrations

    def _record_migration(self, migration: Migration):
        self.session.execute(f"""
            INSERT INTO {self.config.migrations_table} (version, name, checksum, applied_at)
            VALUES (%s, %s, %s, %s)
        """, (migration.version, migration.name, migration.checksum, datetime.utcnow()))

    def status(self):
        """Show migration status."""
        print(f"\n=== Migration Status ({self.config.keyspace}) ===\n")

        migrations = self._load_migrations()
        applied = self._get_applied_migrations()

        for m in migrations:
            if m.version in applied:
                status = "APPLIED"
                if applied[m.version]["checksum"] != m.checksum:
                    status = "CHECKSUM MISMATCH!"
            else:
                status = "PENDING"
            print(f"[{status}] V{m.version}: {m.name}")

        pending = len([m for m in migrations if m.version not in applied])
        print(f"\nTotal: {len(migrations)}, Applied: {len(applied)}, Pending: {pending}")

    def migrate(self, dry_run: bool = False):
        """Apply pending migrations."""
        migrations = self._load_migrations()
        applied = self._get_applied_migrations()

        pending = [m for m in migrations if m.version not in applied]

        if not pending:
            print("No pending migrations")
            return

        print(f"\nApplying {len(pending)} migration(s)...\n")

        for m in pending:
            print(f"Applying V{m.version}: {m.name}")

            if dry_run:
                print(f"  [DRY RUN] Would execute:\n{m.get_cql()[:200]}...")
                continue

            # Execute migration (split by semicolon for multiple statements)
            statements = [s.strip() for s in m.get_cql().split(';') if s.strip()]
            for stmt in statements:
                try:
                    self.session.execute(stmt)
                except Exception as e:
                    print(f"  ERROR: {e}")
                    raise

            self._record_migration(m)
            print(f"  Done")

        print(f"\nMigration complete!")

    def create(self, name: str):
        """Create a new migration file."""
        migrations = self._load_migrations()
        next_version = 1
        if migrations:
            next_version = int(migrations[-1].version) + 1

        filename = f"V{next_version:03d}__{name.replace(' ', '_')}.cql"
        filepath = Path(self.config.migrations_dir) / filename

        template = f"""-- Migration: {name}
-- Created: {datetime.now().isoformat()}

-- Add your CQL statements here
-- Example:
-- CREATE TABLE IF NOT EXISTS my_table (
--     id uuid PRIMARY KEY,
--     created_at timestamp
-- );
"""
        filepath.write_text(template)
        print(f"Created: {filepath}")

    def close(self):
        self.cluster.shutdown()


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Cassandra schema migrations")
    parser.add_argument("command", choices=["status", "migrate", "create"])
    parser.add_argument("--name", help="Migration name (for create)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done")
    parser.add_argument("--keyspace", default="my_keyspace", help="Keyspace name")
    parser.add_argument("--hosts", default="localhost", help="Cassandra hosts")
    args = parser.parse_args()

    config = MigrationConfig(
        hosts=args.hosts.split(","),
        keyspace=args.keyspace
    )

    migrator = CassandraMigrator(config)

    try:
        if args.command == "status":
            migrator.status()
        elif args.command == "migrate":
            migrator.migrate(dry_run=args.dry_run)
        elif args.command == "create":
            if not args.name:
                print("--name required for create")
                return
            migrator.create(args.name)
    finally:
        migrator.close()


if __name__ == "__main__":
    main()
