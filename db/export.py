"""Thin CSV export of stored ledger tables.

This module serializes rows only. It does not calculate tax, cash totals, or
projections.
"""

import csv
import sqlite3
from pathlib import Path

LEDGER_TABLES: tuple[tuple[str, str], ...] = (
    ("scenarios", "id"),
    ("assumptions", "id"),
    ("counterparties", "id"),
    ("invoices", "id"),
    ("invoice_lines", "id"),
    ("receipts", "id"),
    ("expenses", "id"),
    ("expense_payments", "id"),
    ("fixed_cost_schedules", "id"),
    ("opening_cash", "id"),
    ("owner_draws", "id"),
    ("tax_payments", "id"),
    ("year_tax_inputs", "tax_year"),
)


def export_ledger_csv(connection: sqlite3.Connection, directory: str | Path) -> tuple[Path, ...]:
    """Write one CSV per ledger table, ordered by its documented key."""
    output_dir = Path(directory)
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for table, order_by in LEDGER_TABLES:
        cursor = connection.execute(f"SELECT * FROM {table} ORDER BY {order_by}")
        columns = [description[0] for description in cursor.description]
        path = output_dir / f"{table}.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            for row in cursor:
                writer.writerow([row[column] for column in columns])
        written.append(path)
    return tuple(written)
