from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .checks import check
from .extract import by_model, by_rules
from .llm import LLMError
from .model import Invoice


@dataclass(frozen=True)
class Result:
    invoice: Invoice
    problems: list[str]
    source: str


def process(text: str, llm: Callable[[list[dict]], str] | None = None) -> Result:
    """Rules first. The model only sees what the rules could not prove, and its answer goes through the same checks."""
    if not text.strip():
        return Result(Invoice(), ["the PDF has no text, it may be a scan"], "none")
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
