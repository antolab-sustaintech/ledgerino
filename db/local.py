"""Local application database location and initialization."""

import os
import sqlite3
from pathlib import Path

from db.connection import connect
from db.migrations import migrate


def database_path() -> Path:
    """Return the local database path, overridable with LEDGERINO_DB."""
    configured = os.environ.get("LEDGERINO_DB")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".ledgerino" / "ledgerino.sqlite3"


def open_local_database(path: str | Path | None = None) -> sqlite3.Connection:
    """Create the local directory if needed, apply migrations, and open SQLite."""
    database = Path(path).expanduser() if path is not None else database_path()
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(database)
    migrate(connection)
    return connection
