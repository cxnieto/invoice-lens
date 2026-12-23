"""What can be proved about an invoice without knowing the right answer."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .extract import CUSTOMER
from .model import FIELDS, Invoice, money, parse_date

CENT = Decimal("0.01")
RATES = {Decimal(0), Decimal(7), Decimal(10), Decimal(15)}
RUC = re.compile(r"(?:\d{1,10}|PE|E|N|\d{1,2}(?:-?(?:NT|AV|PI)))-\d{1,4}-\d{1,6}", re.I)


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def check(invoice: Invoice, text: str, today: date | None = None) -> list[str]:
    """Problems found. An empty list means every number adds up and every value is written in the document."""
    today = today or date.today()
    problems = [f"{name} is missing" for name in FIELDS if getattr(invoice, name) is None]
    if not invoice.lines:
        problems.append("no lines were read")

    for i, line in enumerate(invoice.lines, 1):
        if abs(_round(line.quantity * line.unit_price) - line.amount) > CENT:
            problems.append(f"line {i}: {line.quantity} x {line.unit_price} is not {line.amount}")
        if line.tax_rate is not None and line.tax_rate not in RATES:
            problems.append(f"line {i}: {line.tax_rate}% is not an ITBMS rate")

    if invoice.lines and invoice.subtotal is not None:
        added = sum(line.amount for line in invoice.lines)
        if added != invoice.subtotal:
            problems.append(f"the lines add up to {added}, not {invoice.subtotal}")
    if invoice.lines and invoice.tax is not None:
        problems += _tax(invoice)
    if None not in (invoice.subtotal, invoice.tax, invoice.total):
        added = invoice.subtotal + invoice.tax
        if added != invoice.total:
            problems.append(f"subtotal plus tax is {added}, not {invoice.total}")

    if invoice.date and not date(2000, 1, 1) <= invoice.date <= today + timedelta(days=1):
        problems.append(f"the date {invoice.date} is not possible")
    if invoice.ruc and not RUC.fullmatch(invoice.ruc):
        problems.append(f"{invoice.ruc} does not look like a RUC")
    return problems + _not_written(invoice, text) + _wrong_place(invoice, text)


def _tax(invoice: Invoice) -> list[str]:
    if any(line.tax_rate is None for line in invoice.lines):
        top = _round(sum(line.amount for line in invoice.lines) * max(RATES) / 100)
        if not 0 <= invoice.tax <= top + CENT:
            return [f"a tax of {invoice.tax} is not possible"]
        return []
    exact = sum(line.amount * line.tax_rate for line in invoice.lines) / 100
    slack = CENT * max(1, len(invoice.lines) // 2)
    return [f"the tax should be {_round(exact)}, not {invoice.tax}"] if abs(exact - invoice.tax) > slack else []


def _plain(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text)


def _not_written(invoice: Invoice, text: str) -> list[str]:
    """A value that is nowhere in the document was made up."""
    plain = _plain(text)
    numbers = {money(n) for n in re.findall(r"\d[\d.,]*", text)}
    dates = {parse_date(piece) for line in text.splitlines() for piece in [line, *re.split(r"\s{2,}", line)]}
    problems = [
        f"{name} {value!r} is not in the document"
        for name in ("supplier", "ruc", "number")
        if (value := getattr(invoice, name)) and not re.search(rf"(?<!\w){re.escape(_plain(value))}(?!\w)", plain)
    ]
    problems += [
        f"{name} {value} is not in the document"
        for name in ("subtotal", "tax", "total")
        if (value := getattr(invoice, name)) is not None and value not in numbers
    ]
    if invoice.date and invoice.date not in dates:
        problems.append(f"the date {invoice.date} is not in the document")
    return problems


def _wrong_place(invoice: Invoice, text: str) -> list[str]:
    """Values that are in the document but mean something else: the customer, or the day the payment is due."""
    problems = []
    if invoice.supplier:
        block = rf"{CUSTOMER}\s*:?\s*{re.escape(_plain(invoice.supplier))}(?!\w)"
        if re.search(block, _plain(text)):
            problems.append(f"{invoice.supplier!r} is the customer")
    if invoice.date:
        lines = [line for line in text.splitlines() if parse_date(line) == invoice.date]
        if lines and all(re.search(r"\b(?:venc|due)", line, re.I) for line in lines):
            problems.append(f"{invoice.date} is the due date")
    return problems
