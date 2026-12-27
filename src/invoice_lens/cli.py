from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from pypdf.errors import PyPdfError

from .extract import IMAGES, read_file
from .llm import LLM
from .pipeline import process
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="invoice-lens", description="Invoices from Panama into validated data.")
    parser.add_argument("--db", default="invoices.db")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("add", help="read PDFs, scans and photos, or all of them in a folder")
    p.add_argument("paths", nargs="+")
    p.add_argument("--llm", action="store_true", help="ask the configured model when the rules are not enough")
    p = sub.add_parser("export", help="write approved invoices to CSV")
    p.add_argument("out")
    p = sub.add_parser("serve", help="open the review page")
    p.add_argument("--port", type=int, default=8001)
    ns = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    store = Store(ns.db)
    if ns.command == "export":
        Path(ns.out).write_text(store.csv(), "utf-8-sig", newline="")
        return 0
    if ns.command == "serve":
        import uvicorn

        from .web import create_app

        uvicorn.run(create_app(store), port=ns.port)
        return 0

    files = [f for p in map(Path, ns.paths) for f in (_inside(p) if p.is_dir() else [p])]
    llm, failed = LLM() if ns.llm else None, 0
    for file in files:
        try:
            sha = hashlib.sha256(file.read_bytes()).hexdigest()
            if store.has(sha):
                print(f"already read  {file.name}")
                continue
            read = read_file(file)
        except (OSError, PyPdfError, RuntimeError) as e:
            print(f"error         {file.name}: {e}", file=sys.stderr)
            failed += 1
            continue
        result = process(read, llm)
        invoice_id, status = store.add(file.name, sha, read.text, result)
        print(f"{status:<13} {file.name}  {result.invoice.supplier or '?'}  {result.invoice.total or '?'}")
        for problem in store.get(invoice_id)["problems"]:
            print(f"              - {problem}")
    return 2 if failed else 0


def _inside(folder: Path) -> list[Path]:
    return sorted(f for f in folder.iterdir() if f.suffix.lower() in {".pdf", *IMAGES})
