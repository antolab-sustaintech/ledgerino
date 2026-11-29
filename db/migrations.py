"""Small, explicit numbered SQL migration runner."""

import hashlib
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
MIGRATION_NAME = re.compile(r"^(?P<version>\d{3})_[a-z0-9_]+\.sql$")


class MigrationError(RuntimeError):
    """Raised when migrations are malformed or inconsistent with the database."""


def _migration_files(migrations_dir: Path) -> list[tuple[str, Path]]:
    files: list[tuple[str, Path]] = []
    versions: set[str] = set()
    for path in sorted(migrations_dir.glob("*.sql")):
        match = MIGRATION_NAME.fullmatch(path.name)
        if match is None:
            raise MigrationError(f"invalid migration filename: {path.name}")
        version = match.group("version")
        if version in versions:
            raise MigrationError(f"duplicate migration version: {version}")
        versions.add(version)
        files.append((version, path))

    expected = [f"{number:03d}" for number in range(1, len(files) + 1)]
    actual = [version for version, _ in files]
    if actual != expected:
        raise MigrationError(f"migration versions must be contiguous: found {actual}")
    return files


def _statements(script: str) -> list[str]:
    statements: list[str] = []
    buffer = ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement:
                statements.append(statement)
            buffer = ""
    if buffer.strip():
        raise MigrationError("migration ends with an incomplete SQL statement")
    return statements


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ensure_history(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL
        ) STRICT
        """
    )
    connection.commit()


def applied_migrations(connection: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    _ensure_history(connection)
    rows = connection.execute(
        "SELECT version, filename, checksum, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    return {row["version"]: row for row in rows}


def migrate(
    connection: sqlite3.Connection, migrations_dir: str | Path = MIGRATIONS_DIR
) -> list[str]:
    """Apply pending migrations atomically, returning newly applied versions.

    A checksum mismatch means the database no longer corresponds to the source
    migrations. Ledgerino refuses to continue rather than silently rewriting it.
    """
    directory = Path(migrations_dir)
    files = _migration_files(directory)
    applied = applied_migrations(connection)
    newly_applied: list[str] = []

    for version, path in files:
        checksum = _sha256(path)
        previous = applied.get(version)
        if previous is not None:
            if previous["checksum"] != checksum:
                raise MigrationError(
                    f"migration {path.name} changed after it was applied; refusing to continue"
                )
            continue

        statements = _statements(path.read_text(encoding="utf-8"))
        try:
            connection.execute("BEGIN")
            for statement in statements:
                connection.execute(statement)
            connection.execute(
                """
                INSERT INTO schema_migrations (version, filename, checksum, applied_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    version,
                    path.name,
                    checksum,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        newly_applied.append(version)

    return newly_applied
