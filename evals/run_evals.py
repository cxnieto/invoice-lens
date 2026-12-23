"""Reads generated invoices and counts what matters: how many need a person, and whether a wrong one gets approved."""

from __future__ import annotations

import argparse
import copy
import random
import tempfile
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from generate import UNSEEN, dataset

from invoice_lens.checks import check
from invoice_lens.extract import read_pdf
from invoice_lens.llm import LLM
from invoice_lens.model import FIELDS, Invoice
from invoice_lens.pipeline import process

ROOT = Path(__file__).parent


def same(a: Invoice, b: Invoice) -> bool:
    return all(getattr(a, f) == getattr(b, f) for f in FIELDS) and [x.amount for x in a.lines] == [
        x.amount for x in b.lines
    ]


def reading(data, llm) -> tuple[list[str], int]:
    rows = ["| Layout | Invoices | Read right | Approved | Approved with an error |", "|---|---|---|---|---|"]
    slipped = 0
    for layout in sorted({layout for _, layout, _, _ in data}):
        group = [(process(read_pdf(p), llm), truth) for p, known, truth, _ in data if known == layout]
        right = sum(same(r.invoice, truth) for r, truth in group)
        approved = [(r, truth) for r, truth in group if not r.problems]
        wrong = sum(not same(r.invoice, truth) for r, truth in approved)
        slipped += wrong
        name = f"{layout}{' (never seen)' if layout in UNSEEN else ''}"
        rows.append(f"| {name} | {len(group)} | {right} | {len(approved)} | {wrong} |")
    return rows, slipped


def misread(invoice: Invoice, name: str, rng: random.Random) -> Invoice:
    """Changes one digit, or one letter of the supplier, as a bad reading would."""
    broken = copy.deepcopy(invoice)
    if name == "line amount":
        line = rng.choice(broken.lines)
        line.amount = Decimal(_swap(str(line.amount), rng))
        return broken
    data = broken.to_dict()
    data[name] = _swap(data[name], rng)
    return Invoice.from_dict(data)


def _swap(text: str, rng: random.Random) -> str:
    spots = [i for i, c in enumerate(text) if c.isdigit()] or [i for i, c in enumerate(text) if c.isalpha()]
    i = rng.choice(spots)
    pool = "0123456789" if text[i].isdigit() else "abcdefghijklmnopqrstuvwxyz"
    return text[:i] + rng.choice([c for c in pool if c != text[i].lower()]) + text[i + 1 :]


def injected(data) -> list[str]:
    rng = random.Random(11)
    rows = ["| Field misread | Caught |", "|---|---|"]
    texts = [(read_pdf(path), truth) for path, layout, truth, _ in data if layout not in UNSEEN]
    for name in (*FIELDS, "line amount"):
        caught = sum(bool(check(misread(truth, name, rng), text)) for text, truth in texts)
        rows.append(f"| {name} | {caught}/{len(texts)} |")
    return rows


def displaced(data) -> list[str]:
    """The value is really on the page, but it belongs to another field."""
    swaps = {
        "supplier takes the customer": lambda t, customer: {"supplier": customer},
        "date takes the due date (layout C)": lambda t, _: {"date": t.date + timedelta(days=30)},
        "total takes the subtotal": lambda t, _: {"total": t.subtotal},
        "tax takes a line amount": lambda t, _: {"tax": t.lines[0].amount},
        "number takes another code on the page": lambda t, _: {"number": t.ruc},
        "one line is skipped": lambda t, _: {"lines": t.lines[1:]},
    }
    rows = ["| Mix-up | Caught |", "|---|---|"]
    texts = [(read_pdf(path), layout, t, customer) for path, layout, t, customer in data if layout not in UNSEEN]
    for name, swap in swaps.items():
        tried = [
            (text, t, replace(t, **swap(t, c))) for text, layout, t, c in texts if "C)" not in name or layout == "C"
        ]
        tried = [(text, mixed) for text, t, mixed in tried if mixed != t]
        caught = sum(bool(check(mixed, text)) for text, mixed in tried)
        rows.append(f"| {name} | {caught}/{len(tried)} |")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-layout", type=int, default=40)
    parser.add_argument("--llm", action="store_true", help="use the configured model when the rules are not enough")
    parser.add_argument("--write", action="store_true", help="save evals/results.md")
    ns = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        data = dataset(Path(folder), ns.per_layout)
        rows, slipped = reading(data, LLM() if ns.llm else None)
        report = ["## Reading", "", *rows, "", "## One wrong character", "", *injected(data)]
        report += ["", "## Right value, wrong field", "", *displaced(data)]
    text = "\n".join(report) + "\n"
    print(text)
    if ns.write:
        (ROOT / "results.md").write_text(text, "utf-8", newline="\n")
    return 1 if slipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
