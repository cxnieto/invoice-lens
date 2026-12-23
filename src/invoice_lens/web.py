from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse

from .store import Store


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="invoice-lens")
    page = (Path(__file__).parent / "page.html").read_text("utf-8")

    def existing(invoice_id: int) -> dict:
        row = store.get(invoice_id)
        if row is None:
            raise HTTPException(404, "no such invoice")
        return row

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return page

    @app.get("/api/invoices")
    def invoices() -> list[dict]:
        return [{k: r[k] for k in ("id", "file", "status", "source", "data", "problems")} for r in store.all()]

    @app.get("/api/invoices/{invoice_id}")
    def invoice(invoice_id: int) -> dict:
        return existing(invoice_id)

    @app.put("/api/invoices/{invoice_id}")
    def review(invoice_id: int, data: dict) -> dict:
        existing(invoice_id)
        return {"problems": store.review(invoice_id, data)}

    @app.post("/api/invoices/{invoice_id}/reject")
    def reject(invoice_id: int) -> dict:
        existing(invoice_id)
        store.reject(invoice_id)
        return {"status": "rejected"}

    @app.get("/export.csv", response_class=PlainTextResponse)
    def export() -> PlainTextResponse:
        headers = {"Content-Disposition": 'attachment; filename="invoices.csv"'}
        return PlainTextResponse(store.csv(), media_type="text/csv; charset=utf-8", headers=headers)

    return app
