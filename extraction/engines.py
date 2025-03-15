"""Extraction engines.

Two backends per strategy:
  - MockExtractor: a real rule-based parser (no network, no GPU). Versions differ
    in label coverage and an injected error rate, so champion vs challenger have
    genuinely different eval scores, and both genuinely degrade on drifted
    (EU-style) documents — the drift/quality-decay story is not faked.
  - LLMExtractor: Anthropic-API-backed extraction (used when ANTHROPIC_API_KEY
    is set and the strategy's engine is "llm").
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
from typing import Optional

from extraction.schema import Invoice, JSON_SCHEMA_HINT

MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}

_US_MONEY = r"[\d,]+\.\d{2}"
_EU_MONEY = r"[\d.]+,\d{2}"


def _us_float(s: str) -> float:
    return float(s.replace(",", ""))


def _eu_float(s: str) -> float:
    return float(s.replace(".", "").replace(",", "."))


def _parse_date(s: str, eu_dates: bool) -> Optional[str]:
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    m = re.search(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if m:
        return f"{m.group(3)}-{MONTHS[m.group(1)]:02d}-{int(m.group(2)):02d}"
    if eu_dates:
        m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", s)
        if m:
            return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def _find_line(text: str, labels: list[str]) -> Optional[str]:
    for line in text.splitlines():
        low = line.lower()
        for lab in labels:
            if lab in low:
                return line
    return None


class MockExtractor:
    """Rule-based extractor. v1 = champion ruleset, v2 = challenger ruleset
    (broader label coverage, lower injected error rate)."""

    def __init__(self, version: str = "v1", error_rate: float = 0.0):
        self.version = version
        self.error_rate = error_rate

    # -------------------------------------------------- clean parse
    def _parse(self, text: str) -> Invoice:
        v2 = self.version != "v1"
        inv = Invoice()

        m = re.search(r"invoice\s*(?:#|no\.?|number)[:.]?\s*([A-Z]{2,4}-\d{4}-\d{3,5})",
                      text, re.IGNORECASE)
        if not m and v2:
            m = re.search(r"\b([A-Z]{2,4}-\d{4}-\d{3,5})\b", text)
        if m:
            inv.invoice_number = m.group(1)

        date_line = _find_line(text, ["invoice date", "date:", "issued:"] if v2
                               else ["invoice date", "date:"])
        due_line = _find_line(text, ["due date", "payment due", "payable by"] if v2
                              else ["due date", "payment due"])
        if date_line:
            inv.invoice_date = _parse_date(date_line, eu_dates=v2)
        if due_line:
            # strip anything before the due label so we don't grab the issue date
            low = due_line.lower()
            for lab in ("due date", "payment due", "payable by"):
                i = low.find(lab)
                if i >= 0:
                    inv.due_date = _parse_date(due_line[i:], eu_dates=v2)
                    break

        cust_line = _find_line(text, ["bill to", "customer:", "billed to", "hi "] if v2
                               else ["bill to", "customer:", "hi "])
        if cust_line:
            m = re.search(r"(?:bill to|customer|billed to)\s*[:]?\s*(.+)", cust_line, re.IGNORECASE)
            if m:
                inv.customer_name = m.group(1).strip()
            else:
                m = re.search(r"hi\s+(.+?)\s+team", cust_line, re.IGNORECASE)
                if m:
                    inv.customer_name = m.group(1).strip()

        vend_line = _find_line(text, ["from:"])
        if vend_line:
            inv.vendor_name = re.split(r"\s*\|", vend_line.split(":", 1)[1])[0].strip()
        else:
            m = re.search(r"invoice\s+[A-Z]{2,4}-\d{4}-\d{3,5}\s+from\s+(.+)", text, re.IGNORECASE)
            if m:
                inv.vendor_name = m.group(1).strip()
            else:
                first = text.splitlines()[0].strip()
                if first and "invoice" not in first.lower():
                    inv.vendor_name = re.split(r"\s+—\s+", first)[0]

        if "USD" in text or "$" in text:
            inv.currency = "USD"
        elif v2 and ("EUR" in text or "€" in text):
            inv.currency = "EUR"

        money = _US_MONEY if ("$" in text or "USD" in text or not v2) else _EU_MONEY
        conv = _us_float if money is _US_MONEY else _eu_float
        sub_pat = r"subtotal|net amount" if v2 else r"subtotal"
        tax_pat = r"\btax\b|\bvat\b" if v2 else r"\btax\b"
        tot_pat = (r"(?<!sub)total|amount payable|amount due" if v2
                   else r"(?<!sub)total|amount due")
        for attr, pat in (("subtotal", sub_pat), ("tax", tax_pat), ("total", tot_pat)):
            for line in text.splitlines():
                lm = re.search(pat, line, re.IGNORECASE)
                if not lm:
                    continue
                # dense layout puts several amounts on one line; take the one after the label
                m = re.search(money, line[lm.start():])
                if m:
                    setattr(inv, attr, conv(m.group(0)))
                break

        inv.line_items = self._parse_items(text, v2)
        return inv

    def _parse_items(self, text: str, v2: bool) -> list:
        from extraction.schema import LineItem
        items = []
        pats = [
            (rf"[-*]?\s*(.+?)\s+x(\d+)\s+@\s+\$?({_US_MONEY})\s+=\s+\$?({_US_MONEY})", _us_float),
            (rf"^(.{{1,40}}?)\s{{2,}}(\d+)\s+({_US_MONEY})\s+({_US_MONEY})\s*$", _us_float),
        ]
        if v2:
            pats.append((rf"[*]\s*(.+?)\s*\|\s*qty\s*(\d+)\s*\|\s*unit\s*({_EU_MONEY})\s*\|\s*line\s*({_EU_MONEY})", _eu_float))
        chunks = []
        for line in text.splitlines():
            chunks.extend(part.strip() for part in line.split(";"))
        for chunk in chunks:
            for pat, conv in pats:
                m = re.search(pat, chunk)
                if m:
                    desc = m.group(1).strip(" -*")
                    if desc.lower().startswith("items:"):
                        desc = desc[6:].strip()
                    items.append(LineItem(description=desc, quantity=float(m.group(2)),
                                          unit_price=conv(m.group(3)), amount=conv(m.group(4))))
                    break
        return items

    # -------------------------------------------------- error injection
    def _corrupt(self, inv: Invoice, doc_key: str) -> Invoice:
        if self.error_rate <= 0:
            return inv
        seed = int(hashlib.sha256(f"{doc_key}:{self.version}".encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        for field in ("invoice_number", "invoice_date", "due_date", "vendor_name",
                      "customer_name", "subtotal", "tax", "total"):
            if rng.random() < self.error_rate:
                val = getattr(inv, field)
                if val is None:
                    continue
                if isinstance(val, float):
                    setattr(inv, field, round(val + rng.choice([-1, 1]) * rng.choice([0.01, 1.0, 10.0]), 2))
                elif rng.random() < 0.5:
                    setattr(inv, field, None)
                else:
                    setattr(inv, field, str(val)[:-1] if len(str(val)) > 3 else None)
        if inv.line_items and rng.random() < self.error_rate:
            inv.line_items = inv.line_items[:-1]
        return inv

    def extract(self, text: str, doc_key: str = "") -> Invoice:
        return self._corrupt(self._parse(text), doc_key or text[:64])


ZERO_SHOT = (
    "Extract the invoice fields from the document below. Respond with ONLY a JSON "
    f"object matching this schema (use null for missing fields):\n{JSON_SCHEMA_HINT}\n\n"
    "Dates must be ISO yyyy-mm-dd. Numbers must be plain decimals (dot separator).\n\n"
    "DOCUMENT:\n{doc}"
)

FEW_SHOT_PREFIX = (
    "You extract structured data from messy invoices (any language, any number "
    "format). Example: for 'Rechnung Nr. RE-2026-771, Gesamtbetrag: 1.234,56 EUR' "
    "the total is 1234.56 and currency EUR.\n\n"
)


class LLMExtractor:
    def __init__(self, model: str, prompt_style: str = "zero_shot"):
        self.model = model
        self.prompt_style = prompt_style

    def extract(self, text: str, doc_key: str = "") -> Invoice:
        import anthropic
        client = anthropic.Anthropic()
        prompt = ZERO_SHOT.replace("{doc}", text)
        if self.prompt_style == "few_shot":
            prompt = FEW_SHOT_PREFIX + prompt
        msg = client.messages.create(model=self.model, max_tokens=1500,
                                     messages=[{"role": "user", "content": prompt}])
        raw = msg.content[0].text
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        return Invoice.model_validate(json.loads(m.group(0) if m else raw))


def build_engine(strategy: dict):
    """strategy = one entry from the model registry."""
    engine = strategy.get("engine", "mock")
    params = strategy.get("params", {})
    if engine == "llm" and os.environ.get("ANTHROPIC_API_KEY"):
        return LLMExtractor(params.get("model", "claude-haiku-4-5-20251001"),
                            params.get("prompt_style", "zero_shot"))
    return MockExtractor(params.get("ruleset", "v1"), params.get("error_rate", 0.0))
