"""SQLite store with the review queue and the CSV export."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from pathlib import Path

from .checks import check
from .model import FIELDS, Invoice
from .pipeline import Result

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY, file TEXT NOT NULL, sha TEXT NOT NULL UNIQUE, status TEXT NOT NULL, source TEXT NOT NULL,
    ruc TEXT, number TEXT, data TEXT NOT NULL, problems TEXT NOT NULL, text TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def has(self, sha: str) -> bool:
        return self.db.execute("SELECT 1 FROM invoices WHERE sha = ?", (sha,)).fetchone() is not None

    def add(self, file: str, sha: str, text: str, result: Result) -> tuple[int, str]:
        invoice, problems = result.invoice, list(result.problems)
        problems += self._duplicate(invoice)
        status = "review" if problems else "approved"
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO invoices (file, sha, status, source, ruc, number, data, problems, text)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (file, sha, status, result.source, *_row(invoice, problems), text),
            )
        return cursor.lastrowid, status

    def _duplicate(self, invoice: Invoice, own_id: int = 0) -> list[str]:
        if not (invoice.ruc and invoice.number):
            return []
        row = self.db.execute(
            "SELECT id, file FROM invoices WHERE ruc = ? AND number = ? AND id != ? AND status != 'rejected'",
            (invoice.ruc, invoice.number, own_id),
        ).fetchone()
        return [f"same RUC and number as #{row['id']} ({row['file']})"] if row else []

    def all(self, status: str | None = None) -> list[dict]:
        rows = self.db.execute("SELECT * FROM invoices WHERE ?1 IS NULL OR status = ?1 ORDER BY id", (status,))
        return [_read(r) for r in rows]

    def get(self, invoice_id: int) -> dict | None:
        rows = self.db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,))
        return next((_read(r) for r in rows), None)

    def review(self, invoice_id: int, data: dict) -> list[str]:
        """Save what a person corrected. The same checks run again, and it stays in the queue if something is off."""
        row = self.get(invoice_id)
        if row is None:
            raise KeyError(invoice_id)
        invoice = Invoice.from_dict(data)
        problems = check(invoice, row["text"]) + self._duplicate(invoice, invoice_id)
        self._update(invoice_id, "review" if problems else "approved", invoice, problems)
        return problems

    def reject(self, invoice_id: int) -> None:
        with self.db:
            self.db.execute("UPDATE invoices SET status = 'rejected' WHERE id = ?", (invoice_id,))

    def _update(self, invoice_id: int, status: str, invoice: Invoice, problems: list[str]) -> None:
        with self.db:
            self.db.execute(
                "UPDATE invoices SET status = ?, source = 'person', ruc = ?, number = ?, data = ?, problems = ?"
                " WHERE id = ?",
                (status, *_row(invoice, problems), invoice_id),
            )

    def csv(self) -> str:
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["file", *FIELDS, "source"])
        for row in self.all("approved"):
            writer.writerow([_safe(row["file"]), *(_safe(row["data"][f]) for f in FIELDS), row["source"]])
        return out.getvalue()


def _read(row: sqlite3.Row) -> dict:
    return {**dict(row), "data": json.loads(row["data"]), "problems": json.loads(row["problems"])}


def _row(invoice: Invoice, problems: list[str]) -> tuple:
    data = json.dumps(invoice.to_dict(), ensure_ascii=False)
    return invoice.ruc, invoice.number, data, json.dumps(problems, ensure_ascii=False)


def _safe(value: str | None) -> str:
    """Spreadsheets run cells that start with these characters, and the text comes from someone else's PDF."""
    value = value or ""
    risky = value.startswith(("=", "+", "@", "\t", "\r")) or re.match(r"-(?![\d.]+$)", value)
    return f"'{value}" if risky else value
