"""Makes invoices with a known answer. The rules were written looking at layouts A, B and C, never at D, E and F."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from invoice_lens.model import Invoice, Line

KNOWN, UNSEEN = "ABC", "DEF"
SUPPLIERS = [
    "Suministros Lunaria, S.A.",
    "Taller Quetzal Azul, S.A.",
    "Distribuidora Marea Alta, S.A.",
    "Papelería Tinta Fina, S.A.",
    "Servicios Brújula, Corp.",
    "Hospedaje Casa Mangle, S.A.",
]
CUSTOMERS = ["Estudio Farallón, S.A.", "Clínica Nube Blanca, S.A.", "Colegio Monte Claro"]
ITEMS = [
    ("Resma de papel carta", 7),
    ("Cable HDMI 2 m", 7),
    ("Mantenimiento de equipo", 7),
    ("Arroz de primera 5 lb", 0),
    ("Vino tinto 750 ml", 10),
    ("Noche de hospedaje", 10),
    ("Caja de puros", 15),
    ("Silla de oficina", 7),
    ("Tinta negra", 7),
    ("Alcohol en gel", 0),
]
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
CENT = Decimal("0.01")


def make(rng: random.Random) -> tuple[Invoice, str]:
    lines = []
    for name, rate in rng.sample(ITEMS, rng.randint(1, 5)):
        quantity, price = Decimal(rng.randint(1, 24)), Decimal(rng.randint(85, 45000)) / 100
        lines.append(Line(name, quantity, price.quantize(CENT), Decimal(rate), (quantity * price).quantize(CENT)))
    subtotal = sum(line.amount for line in lines)
    tax = (sum(line.amount * line.tax_rate for line in lines) / 100).quantize(CENT, ROUND_HALF_UP)
    invoice = Invoice(
        supplier=rng.choice(SUPPLIERS),
        ruc=f"{rng.randint(1000000, 155999999)}-{rng.randint(1, 3)}-{rng.randint(1995, 2025)}",
        number=f"{rng.choice(['', 'F-', 'A'])}{rng.randint(100, 99999):06}",
        date=date(2024, 1, 1) + timedelta(days=rng.randint(0, 900)),
        subtotal=subtotal,
        tax=tax,
        total=subtotal + tax,
        lines=lines,
    )
    return invoice, rng.choice(CUSTOMERS)


def us(value: Decimal) -> str:
    return f"{value:,.2f}"


def eu(value: Decimal) -> str:
    return us(value).translate(str.maketrans(",.", ".,"))


def table(c, y, lines, columns, header, fmt=us, step=18, wrap=False):
    for x, title, right in header:
        (c.drawRightString if right else c.drawString)(x, y, title)
    for line in lines:
        y -= step
        for x, value, right in columns(line, fmt):
            if wrap and value == line.description and " " in value:
                first, rest = value.rsplit(" ", 1)
                c.drawString(x, y, first)
                c.drawString(x, y - 10, rest)
                continue
            (c.drawRightString if right else c.drawString)(x, y, value)
        y -= 10 if wrap else 0
    return y - 30


def draw(path: Path, layout: str, invoice: Invoice, customer: str) -> None:
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    c.setFont("Helvetica", 10)
    d, rate = invoice.date, lambda line: f"{line.tax_rate}%"

    def full(line, fmt):
        return [
            (60, line.description, False),
            (300, str(line.quantity), True),
            (380, fmt(line.unit_price), True),
            (440, rate(line), True),
            (540, fmt(line.amount), True),
        ]

    header = [
        (60, "Descripción", False),
        (300, "Cant.", True),
        (380, "Precio", True),
        (440, "ITBMS", True),
        (540, "Importe", True),
    ]
    if layout == "A":
        c.drawString(60, 740, invoice.supplier)
        c.drawString(60, 724, f"RUC: {invoice.ruc} DV {d.day:02}")
        c.drawRightString(540, 740, f"Factura No. {invoice.number}")
        c.drawRightString(540, 724, f"Fecha: {d:%d/%m/%Y}")
        c.drawString(60, 690, f"Cliente: {customer}")
        y = table(c, 650, invoice.lines, full, header)
        for label, value in (("Subtotal", invoice.subtotal), ("ITBMS", invoice.tax), ("Total", invoice.total)):
            c.drawString(400, y, label)
            c.drawRightString(540, y, us(value))
            y -= 16
    elif layout == "B":
        c.drawCentredString(300, 745, invoice.supplier)
        c.drawCentredString(300, 730, f"R.U.C. {invoice.ruc}")
        c.drawString(60, 700, f"FACTURA #{invoice.number}")
        c.drawString(60, 685, f"Fecha de emisión: {d.day} de {MONTHS[d.month - 1]} de {d.year}")
        c.drawString(60, 670, f"Facturar a: {customer}")
        y = table(c, 630, invoice.lines, full, header)
        c.drawRightString(540, y, f"Sub-total: B/. {us(invoice.subtotal)}")
        c.drawRightString(540, y - 15, f"Impuesto (ITBMS): B/. {us(invoice.tax)}")
        c.drawRightString(540, y - 30, f"TOTAL A PAGAR: B/. {us(invoice.total)}")
    elif layout == "C":
        c.drawString(330, 745, invoice.supplier)
        c.drawString(330, 731, f"RUC {invoice.ruc}")
        c.drawString(60, 745, "FACTURA ELECTRÓNICA")
        c.drawString(60, 731, f"Número: {invoice.number}")
        c.drawString(60, 717, f"Fecha: {d:%Y-%m-%d}")
        c.drawString(60, 703, f"Vencimiento: {d + timedelta(days=30):%Y-%m-%d}")
        c.drawString(60, 680, f"Señores: {customer}")
        y = table(c, 640, invoice.lines, full, header)
        c.drawString(330, y, "Total neto")
        c.drawRightString(540, y, us(invoice.subtotal))
        c.drawString(330, y - 15, "Impuesto")
        c.drawRightString(540, y - 15, us(invoice.tax))
        c.drawString(330, y - 30, "Total")
        c.drawRightString(540, y - 30, f"$ {us(invoice.total)}")
    elif layout == "D":
        c.drawString(60, 745, invoice.supplier)
        c.drawString(60, 730, f"Tax ID (RUC): {invoice.ruc}")
        c.drawRightString(540, 745, f"Invoice number: {invoice.number}")
        c.drawRightString(540, 730, f"Date: {d:%B} {d.day}, {d.year}")
        c.drawString(60, 700, f"Bill to: {customer}")
        titles = ["Item", "Qty", "Unit price", "Tax", "Amount"]
        y = table(c, 660, invoice.lines, full, [(h[0], t, h[2]) for h, t in zip(header, titles, strict=True)])
        for label, value in (("Subtotal", invoice.subtotal), ("Tax", invoice.tax), ("Amount due", invoice.total)):
            c.drawString(400, y, label)
            c.drawRightString(540, y, us(value))
            y -= 16
    elif layout == "E":
        c.drawString(60, 745, f"Fecha: {d:%d-%m-%Y}")
        c.drawRightString(540, 745, f"Factura Nº {invoice.number}")
        c.drawString(60, 715, invoice.supplier)
        c.drawString(60, 700, f"RUC {invoice.ruc}")
        c.drawString(60, 675, f"Cliente: {customer}")
        y = table(c, 640, invoice.lines, full, header, fmt=eu, step=20, wrap=True)
        for label, value in (("Subtotal", invoice.subtotal), ("ITBMS", invoice.tax), ("Total", invoice.total)):
            c.drawString(400, y, label)
            c.drawRightString(540, y, eu(value))
            y -= 16
    else:

        def codes(line, fmt):
            return [
                (60, f"{len(line.description):04}", False),
                (100, line.description, False),
                (400, fmt(line.amount), True),
                (450, str(line.quantity), True),
                (540, fmt(line.unit_price), True),
            ]

        c.drawString(60, 745, f"Cliente: {customer}")
        c.drawString(330, 745, invoice.supplier)
        c.drawString(330, 730, f"RUC: {invoice.ruc}")
        c.drawString(330, 715, f"Factura {invoice.number} del {d:%d/%m/%Y}")
        titles = [
            (60, "Cód.", False),
            (100, "Producto", False),
            (400, "Total", True),
            (450, "Cant.", True),
            (540, "P. unit.", True),
        ]
        y = table(c, 670, invoice.lines, codes, titles)
        c.drawString(60, y, f"Base imponible {us(invoice.subtotal)}")
        c.drawString(230, y, f"ITBMS {us(invoice.tax)}")
        c.drawString(400, y, f"Total {us(invoice.total)}")
    c.save()


def dataset(folder: Path, per_layout: int, seed: int = 7) -> list[tuple[Path, str, Invoice, str]]:
    rng, out = random.Random(seed), []
    for layout in KNOWN + UNSEEN:
        for i in range(per_layout):
            invoice, customer = make(rng)
            path = folder / f"{layout}{i:02}.pdf"
            draw(path, layout, invoice, customer)
            out.append((path, layout, invoice, customer))
    return out
