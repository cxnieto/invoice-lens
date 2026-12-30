from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

FIELDS = ("supplier", "ruc", "number", "date", "subtotal", "tax", "total")
MONTHS = {
    name: i
    for i, names in enumerate(
        [
            "enero january ene jan",
            "febrero february feb",
            "marzo march mar",
            "abril april abr apr",
            "mayo may",
            "junio june jun",
            "julio july jul",
            "agosto august ago aug",
            "septiembre setiembre september sep sept",
            "octubre october oct",
            "noviembre november nov",
            "diciembre december dic dec",
        ],
        1,
    )
    for name in names.split()
}


@dataclass
class Line:
    description: str
    quantity: Decimal
    unit_price: Decimal
    tax_rate: Decimal | None
    amount: Decimal


@dataclass
class Invoice:
    supplier: str | None = None
    ruc: str | None = None
    number: str | None = None
    date: date | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    lines: list[Line] = field(default_factory=list)

    def to_dict(self) -> dict:
        def plain(value: Any) -> Any:
            if isinstance(value, dict):
                return {k: plain(v) for k, v in value.items()}
            if isinstance(value, list):
                return [plain(v) for v in value]
            return value if value is None or isinstance(value, str) else str(value)

        return plain(asdict(self))

    @classmethod
    def from_dict(cls, data: dict) -> Invoice:
        """Accepts what a model or a form sends. Values that make no sense become None and fail the checks later."""
        text = {k: str(data[k]).strip() or None if data.get(k) is not None else None for k in FIELDS}
        lines = []
        rows = data.get("lines")
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            quantity, price, amount = (money(row.get(k)) for k in ("quantity", "unit_price", "amount"))
            if None not in (quantity, price, amount):
                lines.append(Line(str(row.get("description", "")), quantity, price, money(row.get("tax_rate")), amount))
        return cls(
            supplier=text["supplier"],
            ruc=text["ruc"],
            number=text["number"],
            date=parse_date(text["date"]),
            subtotal=money(text["subtotal"]),
            tax=money(text["tax"]),
            total=money(text["total"]),
            lines=lines,
        )


def money(value: Any) -> Decimal | None:
    """Reads 1,234.50 and 1.234,50. The last separator followed by one or two digits is the decimal one."""
    if value is None or isinstance(value, bool):
        return None
    text = re.sub(r"[^\d.,-]", "", str(value))
    if match := re.fullmatch(r"(-?[\d.,]*?)[.,](\d{1,2})", text):
        text = re.sub(r"[.,]", "", match[1]) + "." + match[2]
    elif re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", text):
        text = re.sub(r"[.,]", "", text)
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def parse_date(text: str | None) -> date | None:
    """Day first, as written in Panama, unless the year comes first."""
    if not text:
        return None
    text = text.casefold()
    try:
        if m := re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text):
            return date(int(m[3]), int(m[2]), int(m[1]))
        if (m := re.search(r"\b(\d{1,2})\s+(?:de\s+)?([a-z]+)\.?\s+(?:de\s+|del\s+)?(\d{4})\b", text)) and m[
            2
        ] in MONTHS:
            return date(int(m[3]), MONTHS[m[2]], int(m[1]))
        if (m := re.search(r"\b([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})\b", text)) and m[1] in MONTHS:
            return date(int(m[3]), MONTHS[m[1]], int(m[2]))
    except ValueError:
        return None
    return None
