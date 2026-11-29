import sqlite3
from pathlib import Path

import pytest

from db.connection import connect
from db.migrations import MigrationError, applied_migrations, migrate


def test_initial_migration_creates_schema_and_is_idempotent(tmp_path: Path) -> None:
    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        assert migrate(connection) == ["001", "002"]

        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            )
        }
        assert {
            "assumptions",
            "counterparties",
            "expense_payments",
            "expenses",
            "fixed_cost_schedules",
            "invoice_lines",
            "invoices",
            "opening_cash",
            "owner_draws",
            "receipts",
            "scenarios",
            "tax_payments",
            "year_tax_inputs",
        } <= tables
        assert migrate(connection) == []
        assert list(applied_migrations(connection)) == ["001", "002"]
    finally:
        connection.close()


def test_foreign_keys_are_enabled(tmp_path: Path) -> None:
    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        migrate(connection)
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO counterparties (name, country_code, is_business, vat_status)
                VALUES ('Missing scenario', 'IT', 1, 'not_required')
                """
            )
            connection.execute(
                """
                INSERT INTO assumptions (scenario_id, key, value_json, status)
                VALUES (999, 'x', 'null', 'unknown')
                """
            )
    finally:
        connection.close()


def test_changed_migration_is_rejected(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    source = Path(__file__).parents[2] / "db" / "migrations" / "001_initial.sql"
    migration = migrations / "001_initial.sql"
    migration.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        migrate(connection, migrations)
        migration.write_text(
            source.read_text(encoding="utf-8") + "\n-- changed after application\n",
            encoding="utf-8",
        )
        with pytest.raises(MigrationError, match="changed after it was applied"):
            migrate(connection, migrations)
    finally:
        connection.close()


def test_failed_migration_is_not_recorded(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_broken.sql").write_text(
        "CREATE TABLE will_rollback (id INTEGER PRIMARY KEY);\nTHIS IS NOT SQL;\n",
        encoding="utf-8",
    )

    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        with pytest.raises(sqlite3.OperationalError):
            migrate(connection, migrations)
        assert "will_rollback" not in {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert applied_migrations(connection) == {}
    finally:
        connection.close()


def test_migration_versions_must_be_contiguous(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "002_second.sql").write_text("CREATE TABLE second (id INTEGER);")
    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        with pytest.raises(MigrationError, match="contiguous"):
            migrate(connection, migrations)
    finally:
        connection.close()
