# Cassandra Migrator

Schema migration tool for Apache Cassandra.

## Quick Start

```bash
pip install -r requirements.txt

# Check status
python main.py status --keyspace=my_app

# Create migration
python main.py create --name="create users table"

# Apply migrations
python main.py migrate --keyspace=my_app
```

## Commands

| Command | Description |
|---------|-------------|
| `status` | Show migration status |
| `create` | Create new migration file |
| `migrate` | Apply pending migrations |

## Options

| Option | Description |
|--------|-------------|
| `--keyspace` | Target keyspace |
| `--hosts` | Cassandra hosts (comma-separated) |
| `--dry-run` | Preview changes |
| `--name` | Migration name (for create) |

## Migration Files

Place `.cql` files in `migrations/` directory:

```
migrations/
  V001__create_users_table.cql
  V002__add_email_index.cql
  V003__create_orders_table.cql
```

## Features

- Version tracking in `schema_migrations` table
- Checksum validation
- Dry-run mode
- Auto keyspace creation
