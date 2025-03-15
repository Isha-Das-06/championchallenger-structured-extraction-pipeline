"""LLM-as-judge, in two roles:

1. Eval-time (gold available): score fuzzy fields against the gold label.
2. Production (no gold): score extraction *plausibility* against the raw
   document — this is the live quality signal tracked over time.

Both fall back to deterministic heuristics when no ANTHROPIC_API_KEY is set,
so the whole pipeline runs offline. Crucially the production heuristic checks
real properties (field coverage, values grounded in the text, arithmetic
consistency), so quality decay on drifted documents is genuine.
"""
from __future__ import annotations

import os
import re
from typing import Optional

from evals.metrics import fuzzy_similarity
from extraction.schema import SCALAR_FIELDS

JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "claude-haiku-4-5-20251001")


def _llm_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY")) and \
        os.environ.get("DISABLE_LLM_JUDGE", "") != "1"


def _ask_score(prompt: str) -> Optional[float]:
    try:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.messages.create(model=JUDGE_MODEL, max_tokens=10,
                                     messages=[{"role": "user", "content": prompt}])
        m = re.search(r"(?:0?\.\d+|[01](?:\.0+)?)", msg.content[0].text)
        return min(1.0, max(0.0, float(m.group(0)))) if m else None
    except Exception:
        return None


def judge_field(field: str, gold, pred) -> float:
    """Eval-time fuzzy-field score in [0,1]."""
    if _llm_available():
        score = _ask_score(
            f"Rate 0.0-1.0 whether these two values refer to the same {field.replace('_', ' ')} "
            f"(1.0 = same entity, 0.0 = different). Reply with just the number.\n"
            f"A: {gold}\nB: {pred}")
        if score is not None:
            return score
    return fuzzy_similarity(gold, pred)


def _grounded(value, text: str) -> bool:
    """Is this value plausibly present in the source document?"""
    if value is None:
        return False
    if isinstance(value, float):
        for cand in (f"{value:,.2f}",
                     f"{value:,.2f}".replace(",", "§").replace(".", ",").replace("§", "."),
                     f"{value:.2f}"):
            if cand in text:
                return True
        return False
    s = str(value)
    if s in text:
        return True
    # tolerate case/whitespace differences for names
    return re.sub(r"\s+", " ", s.lower()) in re.sub(r"\s+", " ", text.lower())


def judge_production(text: str, extraction: dict | None) -> float:
    """Reference-free quality score in [0,1] for a live extraction."""
    if extraction is None:
        return 0.0
    if _llm_available():
        import json
        score = _ask_score(
            "You are a QA judge for invoice extraction. Given the document and the "
            "extracted JSON, rate extraction quality 0.0-1.0 (coverage + correctness). "
            "Reply with just the number.\n\nDOCUMENT:\n" + text[:4000] +
            "\n\nEXTRACTION:\n" + json.dumps(extraction))
        if score is not None:
            return score

    # Heuristic: coverage of scalar fields, groundedness of extracted values,
    # and subtotal + tax == total arithmetic.
    filled = [f for f in SCALAR_FIELDS if extraction.get(f) is not None]
    coverage = len(filled) / len(SCALAR_FIELDS)
    grounded = (sum(_grounded(extraction[f], text) for f in filled) / len(filled)) if filled else 0.0
    sub, tax, tot = (extraction.get(k) for k in ("subtotal", "tax", "total"))
    if None in (sub, tax, tot):
        arithmetic = 0.0
    else:
        try:
            arithmetic = 1.0 if abs((float(sub) + float(tax)) - float(tot)) < 0.02 else 0.3
        except (TypeError, ValueError):
            arithmetic = 0.0
    items_bonus = 1.0 if extraction.get("line_items") else 0.0
    return round(0.4 * coverage + 0.3 * grounded + 0.2 * arithmetic + 0.1 * items_bonus, 4)
