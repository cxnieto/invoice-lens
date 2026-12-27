from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from .checks import check
from .extract import Text, by_model, by_rules
from .llm import LLMError
from .model import Invoice, parse_date


@dataclass(frozen=True)
class Result:
    invoice: Invoice
    problems: list[str]
    source: str


def process(source: str | Text, llm: Callable[[list[dict]], str] | None = None) -> Result:
    """Rules first. The model only sees what the rules could not prove, and its answer goes through the same checks."""
    read = source if isinstance(source, Text) else Text(source)
    result = _prove(read.text, llm)
    return replace(result, problems=[*result.problems, *_unclear(result.invoice, read.unclear)])


def _unclear(invoice: Invoice, lines: tuple[str, ...]) -> list[str]:
    """Sums prove the amounts of a scan. Nothing proves who, when and which number, so they have to be easy to read."""
    out = []
    for name in ("supplier", "ruc", "number"):
        value = getattr(invoice, name)
        if value and any(value in line for line in lines):
            out.append(f"{name} is hard to read on the paper: {value}")
    if invoice.date and any(parse_date(line) == invoice.date for line in lines):
        out.append(f"date is hard to read on the paper: {invoice.date}")
    return out


def _prove(text: str, llm: Callable[[list[dict]], str] | None) -> Result:
    if not text.strip():
        return Result(
            Invoice(), ["there is no text: it may be a scan, and reading it needs invoice-lens[scans]"], "none"
        )
    first = by_rules(text)
    problems = check(first, text)
    if not problems or llm is None:
        return Result(first, problems, "rules")
    try:
        second = by_model(text, llm, problems)
    except LLMError as e:
        return Result(first, [*problems, str(e)], "rules")
    again = check(second, text)
    if len(again) < len(problems):
        return Result(second, again, "model")
    return Result(first, problems, "rules")
