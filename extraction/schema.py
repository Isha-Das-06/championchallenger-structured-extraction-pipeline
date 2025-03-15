"""Target schema for the one extraction task: invoices."""
from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str = ""
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    amount: Optional[float] = None


class Invoice(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None  # ISO yyyy-mm-dd
    due_date: Optional[str] = None      # ISO yyyy-mm-dd
    vendor_name: Optional[str] = None
    customer_name: Optional[str] = None
    currency: Optional[str] = None      # ISO 4217, e.g. USD
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    line_items: List[LineItem] = Field(default_factory=list)


# Fields scored by exact match after normalization.
EXACT_FIELDS = [
    "invoice_number", "invoice_date", "due_date",
    "currency", "subtotal", "tax", "total",
]
# Free-text fields scored by LLM-as-judge (fuzzy similarity fallback).
FUZZY_FIELDS = ["vendor_name", "customer_name"]

SCALAR_FIELDS = EXACT_FIELDS + FUZZY_FIELDS

JSON_SCHEMA_HINT = """{
  "invoice_number": "string or null",
  "invoice_date": "yyyy-mm-dd or null",
  "due_date": "yyyy-mm-dd or null",
  "vendor_name": "string or null",
  "customer_name": "string or null",
  "currency": "ISO 4217 code or null",
  "subtotal": "number or null",
  "tax": "number or null",
  "total": "number or null",
  "line_items": [{"description": "string", "quantity": 1.0, "unit_price": 0.0, "amount": 0.0}]
}"""
