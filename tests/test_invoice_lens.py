import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent / "evals"))

from generate import dataset  # noqa: E402

from invoice_lens.checks import check  # noqa: E402
from invoice_lens.cli import main  # noqa: E402
from invoice_lens.extract import Text, by_model, by_rules, read_file, read_pdf  # noqa: E402
from invoice_lens.llm import LLMError  # noqa: E402
from invoice_lens.model import Invoice, money, parse_date  # noqa: E402
from invoice_lens.pipeline import process  # noqa: E402
from invoice_lens.store import Store, _safe  # noqa: E402
from invoice_lens.web import create_app  # noqa: E402

TEXT = """Suministros Lunaria, S.A.            Factura No. F-0102
RUC: 1234567-1-2020 DV 44                      Fecha: 05/03/2026
Cliente: Colegio Monte Claro, S.A.             Vence: 04/04/2026

Descripción            Cant.      Precio     ITBMS      Importe
Papel carta               2        10.00        7%        20.00
Arroz 5 lb                1         5.50        0%         5.50

                                   Subtotal                25.50
                                   ITBMS                    1.40
                                   Total                   26.90
"""
TODAY = date(2026, 6, 1)


def good():
    return by_rules(TEXT)


def problems(**changes):
    return " | ".join(check(Invoice(**{**vars(good()), **changes}), TEXT, TODAY))


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1,234.50", "1234.50"),
        ("1.234,50", "1234.50"),
        ("B/. 12.5", "12.5"),
        ("1,234", "1234"),
        ("1.234.567", "1234567"),
        ("-3.00", "-3.00"),
        ("7", "7"),
        ("abc", None),
        ("", None),
        (None, None),
        (True, None),
        ("NaN", None),
    ],
)
def test_money(text, value):
    assert money(text) == (None if value is None else Decimal(value))


@pytest.mark.parametrize(
    "text", ["05/03/2026", "2026-03-05", "5 de marzo de 2026", "5 mar 2026", "March 5, 2026", "Fecha: 5-3-2026"]
)
def test_dates_are_day_first(text):
    assert parse_date(text) == date(2026, 3, 5)


@pytest.mark.parametrize("text", ["31/02/2026", "13/13/2026", "hello", None])
def test_impossible_dates(text):
    assert parse_date(text) is None


def test_rules_read_an_invoice():
    invoice = good()
    assert (invoice.supplier, invoice.ruc, invoice.number) == ("Suministros Lunaria, S.A.", "1234567-1-2020", "F-0102")
    assert invoice.date == date(2026, 3, 5)
    assert [str(line.amount) for line in invoice.lines] == ["20.00", "5.50"]
    assert check(invoice, TEXT, TODAY) == []


def test_every_check_speaks_up():
    assert "missing" in problems(total=None)
    assert "no lines" in problems(lines=[])
    assert "add up to 20.00" in problems(lines=good().lines[:1])
    assert "tax should be 1.40" in problems(tax=Decimal("5.50"))
    assert "not 25.50" in problems(total=Decimal("25.50"))
    assert "not possible" in problems(date=date(2031, 3, 5))
    assert "RUC" in problems(ruc="F-0102")
    assert "not in the document" in problems(supplier="Suministros Solaria, S.A.")
    assert "not in the document" in problems(number="F-010")
    assert "is the customer" in problems(supplier="Colegio Monte Claro, S.A.")
    assert "is the due date" in problems(date=date(2026, 4, 4))


def test_model_is_only_called_when_rules_fail():
    assert process(TEXT, lambda m: pytest.fail("called")).source == "rules"


def broken_text():
    return TEXT.replace("Factura No. F-0102", "Doc F-0102")


def test_model_answer_goes_through_the_same_checks():
    data = {**good().to_dict(), "number": "F-0102"}
    result = process(broken_text(), lambda m: f"Sure!\n```json\n{json.dumps(data)}\n```")
    assert (result.source, result.problems) == ("model", [])
    invented = process(broken_text(), lambda m: json.dumps({**data, "number": "F-9999"}))
    assert invented.problems


@pytest.mark.parametrize(
    "reply", ["", "no json here", "[1, 2]", '{"lines": 5}', '{"lines": "x"}', '{"lines": [1, {}]}', '{"total": {}}']
)
def test_model_nonsense_is_harmless(reply):
    assert by_model(TEXT, lambda m: reply) == Invoice()
    assert process(broken_text(), lambda m: reply).problems


def test_model_down():
    def down(messages):
        raise LLMError("connection refused")

    result = process(broken_text(), down)
    assert result.source == "rules"
    assert "connection refused" in result.problems[-1]


def test_empty_pdf_text():
    assert "scan" in process(" \n").problems[0]


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "s.db")


def test_duplicates_go_to_review(store):
    assert store.add("a.pdf", "1", TEXT, process(TEXT))[1] == "approved"
    assert store.add("b.pdf", "2", TEXT, process(TEXT))[1] == "review"
    assert "same RUC and number as #1 (a.pdf)" in store.get(2)["problems"]


def test_csv_does_not_carry_formulas(store):
    text = TEXT.replace("Suministros", "=HYPERLINK(1) Suministros")
    store.add("a.pdf", "1", text, process(text))
    assert "'=HYPERLINK(1)" in store.csv()


def test_review_page(store):
    text = broken_text()
    store.add("a.pdf", "1", text, process(text))
    client = TestClient(create_app(store))
    assert "invoice-lens" in client.get("/").text
    row = client.get("/api/invoices").json()[0]
    assert (row["status"], row["problems"]) == ("review", ["number is missing"])
    fixed = {**row["data"], "number": "F-0102"}
    assert client.put("/api/invoices/1", json={**fixed, "total": "99.00"}).json()["problems"]
    assert client.get("/api/invoices/1").json()["status"] == "review"
    assert client.put("/api/invoices/1", json=fixed).json() == {"problems": []}
    assert client.get("/api/invoices/1").json()["source"] == "person"
    assert "F-0102" in client.get("/export.csv").text
    client.post("/api/invoices/1/reject")
    assert "F-0102" not in client.get("/export.csv").text
    assert client.get("/api/invoices/9").status_code == 404


def test_real_pdfs_through_the_cli(tmp_path, capsys):
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    dataset(pdfs, 1)
    (pdfs / "broken.pdf").write_bytes(b"not a pdf")
    db = ["--db", str(tmp_path / "i.db")]
    assert main([*db, "add", str(pdfs)]) == 2
    out = capsys.readouterr().out
    assert out.count("approved ") == 4
    assert out.count("review ") == 2
    main([*db, "add", str(pdfs)])
    assert capsys.readouterr().out.count("already read") == 6
    assert main([*db, "export", str(tmp_path / "o.csv")]) == 0
    assert len((tmp_path / "o.csv").read_text("utf-8-sig").splitlines()) == 5


def test_pdf_text_keeps_columns(tmp_path):
    path = dataset(tmp_path, 1)[0][0]
    assert "Subtotal" in read_pdf(path)


def test_a_scan_without_the_reader(tmp_path, monkeypatch):
    from PIL import Image

    Image.new("RGB", (400, 500), "white").save(tmp_path / "scan.pdf")
    monkeypatch.setitem(sys.modules, "legible", None)
    assert "invoice-lens[scans]" in process(read_file(tmp_path / "scan.pdf")).problems[0]


def test_what_is_hard_to_read_needs_a_person(tmp_path):
    path, _, truth, _ = dataset(tmp_path, 1)[0]
    text = read_pdf(path)
    assert process(Text(text, (), True)).problems == []
    line = next(x for x in text.splitlines() if truth.ruc in x)
    assert process(Text(text, (line,), True)).problems[0] == f"ruc is hard to read on the paper: {truth.ruc}"
    line = next(x for x in text.splitlines() if "Subtotal" in x)
    assert process(Text(text, (line,), True)).problems == []


def test_reads_an_invoice_on_paper(tmp_path):
    pytest.importorskip("legible")
    from legible.document import images

    path, _, truth, _ = dataset(tmp_path, 1)[0]
    page = next(images(path))[1].rotate(1.5, fillcolor="white")
    page.save(tmp_path / "photo.jpg")
    read = read_file(tmp_path / "photo.jpg")
    result = process(read)
    assert read.scanned and result.invoice.total == truth.total and result.invoice.ruc == truth.ruc
    assert [x.amount for x in result.invoice.lines] == [x.amount for x in truth.lines]


def test_a_model_that_thinks_aloud():
    reply = f"<think>maybe {{}}</think>{json.dumps(good().to_dict())}"
    assert by_model(TEXT, lambda m: reply) == good()


@pytest.mark.parametrize(
    ("value", "safe"), [("-2+3+cmd|' /C calc'!A0", False), ("\r=1", False), ("-107.00", True), ("Super 99", True)]
)
def test_only_what_a_spreadsheet_would_run_is_quoted(value, safe):
    assert (_safe(value) == value) == safe
