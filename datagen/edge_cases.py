"""Synthetic edge cases that stress the eval set.

Two sources:
  - LLM-generated adversarial invoices (when ANTHROPIC_API_KEY is set): the AI
    is part of the evaluation infrastructure, not just the served model.
  - Programmatic fallback: heavy OCR noise + handcrafted degenerate cases
    (zero tax, missing due date), so offline runs still get a stressed set.
"""
from __future__ import annotations

import json
import os

from datagen.invoice_generator import generate
from extraction.schema import Invoice

HANDCRAFTED = [
    {
        "id": "edge-zero-tax",
        "text": ("Acme Industrial Supply Co.\n"
                 "INVOICE # INV-2026-00007\n"
                 "Invoice Date: 2026-02-01\n"
                 "Bill To: Lakeshore Robotics\n"
                 "Consulting hours x2 @ 150.00 = 300.00\n"
                 "Subtotal: $300.00\nTax: $0.00\nTotal: $300.00\n"
                 "Currency: USD"),
        "truth": {"invoice_number": "INV-2026-00007", "invoice_date": "2026-02-01",
                  "due_date": None, "vendor_name": "Acme Industrial Supply Co.",
                  "customer_name": "Lakeshore Robotics", "currency": "USD",
                  "subtotal": 300.0, "tax": 0.0, "total": 300.0,
                  "line_items": [{"description": "Consulting hours", "quantity": 2.0,
                                  "unit_price": 150.0, "amount": 300.0}]},
    },
    {
        "id": "edge-shouty-caps",
        "text": ("GRANITE PEAK CONSULTING\n"
                 "INVOICE # IN-2026-4410\n"
                 "INVOICE DATE: 03/15/2026\n"
                 "DUE DATE: 04/14/2026\n"
                 "BILL TO: Summit Health Partners\n"
                 "Design revision x3 @ 65.00 = 195.00\n"
                 "SUBTOTAL: $195.00\nTAX: $15.60\nTOTAL: $210.60 USD"),
        "truth": {"invoice_number": "IN-2026-4410", "invoice_date": "2026-03-15",
                  "due_date": "2026-04-14", "vendor_name": "Granite Peak Consulting",
                  "customer_name": "Summit Health Partners", "currency": "USD",
                  "subtotal": 195.0, "tax": 15.6, "total": 210.6,
                  "line_items": [{"description": "Design revision", "quantity": 3.0,
                                  "unit_price": 65.0, "amount": 195.0}]},
    },
]

LLM_PROMPT = """Generate {n} adversarial synthetic invoices as JSON lines to stress-test an
invoice extraction system. Make them messy but internally consistent: odd
layouts, abbreviations, distracting numbers, unusual-but-real formats.
Each line: {{"text": "<invoice document>", "truth": <object matching this schema>}}
Schema: invoice_number, invoice_date (yyyy-mm-dd), due_date, vendor_name,
customer_name, currency (ISO), subtotal, tax, total, line_items
[{{description, quantity, unit_price, amount}}]. Truth must exactly describe the
text (subtotal + tax == total). Output ONLY the JSON lines."""


def _llm_edge_cases(n: int) -> list[dict]:
    import anthropic
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.environ.get("EDGE_CASE_MODEL", "claude-sonnet-5"),
        max_tokens=4000,
        messages=[{"role": "user", "content": LLM_PROMPT.format(n=n)}])
    cases = []
    for i, line in enumerate(msg.content[0].text.splitlines()):
        line = line.strip().strip("`")
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
            truth = Invoice.model_validate(obj["truth"]).model_dump()
            cases.append({"id": f"edge-llm-{i:03d}", "text": obj["text"], "truth": truth})
        except Exception:
            continue  # discard malformed generations; the eval set must stay clean
    return cases


def generate_edge_cases(n: int = 10) -> list[dict]:
    cases = list(HANDCRAFTED)
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            cases += _llm_edge_cases(n)
        except Exception as e:
            print(f"[edge-cases] LLM generation failed, using fallback: {e}")
    if len(cases) < n:
        noisy = generate(n - len(cases), seed=99, drifted=False,
                         noise=0.05, id_prefix="edge-noisy")
        cases += noisy
    return cases
