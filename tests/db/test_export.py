import csv
from datetime import date
from pathlib import Path

from db.connection import connect
from db.export import LEDGER_TABLES, export_ledger_csv
from db.migrations import migrate
from db.repo import Repository
from engine.models import (
    Counterparty,
    OpeningCash,
    OwnerDraw,
    RecordType,
)


def test_export_ledger_csv_is_a_thin_table_serialization(tmp_path: Path) -> None:
    connection = connect(tmp_path / "ledger.sqlite3")
    try:
        migrate(connection)
        repo = Repository(connection)
        repo.add_counterparty(
            Counterparty(
                name="A customer, with comma",
                country_code="IT",
                is_business=True,
            )
        )
        repo.add_opening_cash(
            OpeningCash(
                as_of_date=date(2026, 1, 1),
                amount_cents=123_456,
                record_type=RecordType.ACTUAL,
            )
        )
        repo.add_owner_draw(
            OwnerDraw(
                draw_date=date(2026, 1, 20),
                amount_cents=10_000,
                record_type=RecordType.ACTUAL,
                notes='Line one\n"quoted"',
            )
        )

        paths = export_ledger_csv(connection, tmp_path / "export")
        assert len(paths) == len(LEDGER_TABLES)
        assert {path.stem for path in paths} == {table for table, _ in LEDGER_TABLES}

        stored_tables = {
            row["name"]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert stored_tables == {table for table, _ in LEDGER_TABLES} | {"schema_migrations"}

        with (tmp_path / "export" / "counterparties.csv").open(
            encoding="utf-8", newline=""
        ) as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["name"] == "A customer, with comma"

        with (tmp_path / "export" / "opening_cash.csv").open(
            encoding="utf-8", newline=""
        ) as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["amount_cents"] == "123456"

        with (tmp_path / "export" / "owner_draws.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert rows[0]["notes"] == 'Line one\n"quoted"'
    finally:
        connection.close()
