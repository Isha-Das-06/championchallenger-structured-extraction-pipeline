"""Synthetic messy-invoice generator.

Two distributions:
  - "normal": US-style invoices in three text layouts (what the golden set and
    day-1 production traffic look like).
  - "drifted": EU-style invoices — decimal commas, dd.mm.yyyy dates, VAT
    wording, new vendors — used to simulate a production distribution shift.

Each document is `{"id", "text", "truth"}` where truth matches extraction.schema.Invoice.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

US_VENDORS = [
    "Acme Industrial Supply Co.", "Bluepeak Software LLC", "Cardinal Office Systems",
    "Delta Freight & Logistics", "Evergreen Paper Company", "Foundry Metalworks Inc.",
    "Granite Peak Consulting", "Harbor Light Media",
]
EU_VENDORS = [
    "Müller Maschinenbau GmbH", "Nordwind Logistik AG", "Atelier Fournier SARL",
    "Van Dijk Handelsmaatschappij BV", "Bergström Industri AB", "Officina Romana S.r.l.",
]
CUSTOMERS = [
    "Northgate Retail Group", "Summit Health Partners", "Ravenwood Studios",
    "Ironclad Manufacturing", "Bright Harbor Schools", "Pinnacle Legal Associates",
    "Copperfield & Sons", "Lakeshore Robotics",
]
CATALOG = [
    ("Standard shipping pallet", 24.00), ("Software license (annual)", 480.00),
    ("Consulting hours", 150.00), ("A4 paper carton", 32.50),
    ("Steel bracket set", 18.75), ("On-site support visit", 275.00),
    ("Cloud hosting (monthly)", 89.00), ("Design revision", 65.00),
    ("Extended warranty", 120.00), ("Freight surcharge", 45.30),
]

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _money_us(x: float) -> str:
    return f"{x:,.2f}"


def _money_eu(x: float) -> str:
    s = f"{x:,.2f}"          # 1,234.56
    return s.replace(",", "§").replace(".", ",").replace("§", ".")  # 1.234,56


def _ocr_noise(text: str, rng: random.Random, rate: float) -> str:
    """Light OCR-style corruption of non-critical characters."""
    swaps = {"e": "c", "o": "0", "l": "1", "S": "5", "B": "8", "n": "m"}
    out = []
    for ch in text:
        if ch in swaps and rng.random() < rate:
            out.append(swaps[ch])
        else:
            out.append(ch)
    return "".join(out)


def _make_truth(rng: random.Random, drifted: bool) -> dict:
    vendor = rng.choice(EU_VENDORS if drifted else US_VENDORS)
    customer = rng.choice(CUSTOMERS)
    d0 = date(2026, 1, 1) + timedelta(days=rng.randint(0, 180))
    due = d0 + timedelta(days=rng.choice([14, 30, 45]))
    n_items = rng.randint(1, 4)
    items = []
    for desc, unit in rng.sample(CATALOG, n_items):
        qty = float(rng.randint(1, 6))
        amount = round(qty * unit, 2)
        items.append({"description": desc, "quantity": qty,
                      "unit_price": unit, "amount": amount})
    subtotal = round(sum(i["amount"] for i in items), 2)
    tax_rate = rng.choice([0.19, 0.21] if drifted else [0.0625, 0.08, 0.095])
    tax = round(subtotal * tax_rate, 2)
    total = round(subtotal + tax, 2)
    prefix = rng.choice(["RE", "FA"] if drifted else ["INV", "IN"])
    return {
        "invoice_number": f"{prefix}-{d0.year}-{rng.randint(1000, 99999)}",
        "invoice_date": d0.isoformat(),
        "due_date": due.isoformat(),
        "vendor_name": vendor,
        "customer_name": customer,
        "currency": "EUR" if drifted else "USD",
        "subtotal": subtotal, "tax": tax, "total": total,
        "line_items": items,
    }


# ---------------------------------------------------------------- US layouts

def _fmt_date_us(iso: str, style: int) -> str:
    y, m, d = (int(p) for p in iso.split("-"))
    if style == 0:
        return iso
    if style == 1:
        return f"{m:02d}/{d:02d}/{y}"
    return f"{MONTHS[m - 1]} {d}, {y}"


def _layout_classic(t: dict, rng: random.Random) -> str:
    ds = rng.randint(0, 2)
    lines = [
        t["vendor_name"],
        "1200 Commerce Way, Suite 400",
        "",
        f"INVOICE # {t['invoice_number']}",
        f"Invoice Date: {_fmt_date_us(t['invoice_date'], ds)}",
        f"Due Date: {_fmt_date_us(t['due_date'], ds)}",
        "",
        f"Bill To: {t['customer_name']}",
        "",
        "Description                          Qty     Unit      Amount",
        "--------------------------------------------------------------",
    ]
    for i in t["line_items"]:
        lines.append(f"{i['description']:<36} {i['quantity']:>3.0f}  {_money_us(i['unit_price']):>8}  {_money_us(i['amount']):>10}")
    lines += [
        "--------------------------------------------------------------",
        f"Subtotal: ${_money_us(t['subtotal'])}",
        f"Tax: ${_money_us(t['tax'])}",
        f"Total: ${_money_us(t['total'])}",
        "",
        "Currency: USD. Thank you for your business.",
    ]
    return "\n".join(lines)


def _layout_dense(t: dict, rng: random.Random) -> str:
    ds = rng.randint(0, 2)
    items = "; ".join(
        f"{i['description']} x{i['quantity']:.0f} @ {_money_us(i['unit_price'])} = {_money_us(i['amount'])}"
        for i in t["line_items"]
    )
    return (
        f"From: {t['vendor_name']} | Invoice No. {t['invoice_number']} | "
        f"Date: {_fmt_date_us(t['invoice_date'], ds)} | Payment due: {_fmt_date_us(t['due_date'], ds)}\n"
        f"Customer: {t['customer_name']}\n"
        f"Items: {items}\n"
        f"Subtotal ${_money_us(t['subtotal'])}  Tax ${_money_us(t['tax'])}  "
        f"Total ${_money_us(t['total'])} (USD)"
    )


def _layout_email(t: dict, rng: random.Random) -> str:
    ds = rng.randint(0, 2)
    lines = [
        f"Subject: Invoice {t['invoice_number']} from {t['vendor_name']}",
        "",
        f"Hi {t['customer_name']} team,",
        "",
        f"Please find your invoice below. Invoice number: {t['invoice_number']}.",
        f"Invoice date: {_fmt_date_us(t['invoice_date'], ds)}. Due date: {_fmt_date_us(t['due_date'], ds)}.",
        "",
    ]
    for i in t["line_items"]:
        lines.append(f"- {i['description']} x{i['quantity']:.0f} @ ${_money_us(i['unit_price'])} = ${_money_us(i['amount'])}")
    lines += [
        "",
        f"Subtotal: ${_money_us(t['subtotal'])}",
        f"Tax: ${_money_us(t['tax'])}",
        f"Total: ${_money_us(t['total'])} USD",
        "",
        f"Best,\n{t['vendor_name']} billing",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- EU layouts

def _fmt_date_eu(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{d}.{m}.{y}"


def _layout_eu(t: dict, rng: random.Random) -> str:
    lines = [
        t["vendor_name"],
        "Industriestraße 14, 80339 München",
        "",
        f"Rechnung Nr. {t['invoice_number']}",
        f"Rechnungsdatum: {_fmt_date_eu(t['invoice_date'])}",
        f"Zahlbar bis: {_fmt_date_eu(t['due_date'])}",
        "",
        f"Kunde: {t['customer_name']}",
        "",
    ]
    for i in t["line_items"]:
        lines.append(f"{i['description']} — {i['quantity']:.0f} Stk. à {_money_eu(i['unit_price'])} = {_money_eu(i['amount'])} EUR")
    lines += [
        "",
        f"Zwischensumme: {_money_eu(t['subtotal'])} EUR",
        f"MwSt.: {_money_eu(t['tax'])} EUR",
        f"Gesamtbetrag: {_money_eu(t['total'])} EUR",
    ]
    return "\n".join(lines)


def _layout_eu_en(t: dict, rng: random.Random) -> str:
    lines = [
        f"{t['vendor_name']} — Commercial Invoice",
        f"Invoice no. {t['invoice_number']}   Issued: {_fmt_date_eu(t['invoice_date'])}   Payable by: {_fmt_date_eu(t['due_date'])}",
        f"Billed to: {t['customer_name']}",
        "",
    ]
    for i in t["line_items"]:
        lines.append(f"* {i['description']} | qty {i['quantity']:.0f} | unit {_money_eu(i['unit_price'])} | line {_money_eu(i['amount'])}")
    lines += [
        "",
        f"Net amount: {_money_eu(t['subtotal'])} EUR",
        f"VAT: {_money_eu(t['tax'])} EUR",
        f"Amount payable: {_money_eu(t['total'])} EUR",
    ]
    return "\n".join(lines)


US_LAYOUTS = [_layout_classic, _layout_dense, _layout_email]
EU_LAYOUTS = [_layout_eu, _layout_eu_en]


def generate(n: int, seed: int = 7, drifted: bool = False,
             noise: float = 0.0, id_prefix: str = "doc") -> list[dict]:
    rng = random.Random(seed + (1000 if drifted else 0))
    docs = []
    for k in range(n):
        truth = _make_truth(rng, drifted)
        layout = rng.choice(EU_LAYOUTS if drifted else US_LAYOUTS)
        text = layout(truth, rng)
        if noise > 0:
            text = _ocr_noise(text, rng, noise)
        docs.append({"id": f"{id_prefix}-{'eu' if drifted else 'us'}-{k:04d}",
                     "text": text, "truth": truth})
    return docs
