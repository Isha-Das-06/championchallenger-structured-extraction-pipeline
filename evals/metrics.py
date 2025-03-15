"""Scoring for structured extraction.

- Exact-match fields: normalized equality, plus micro field-level F1
  (a predicted non-null value is a TP if correct, FP if wrong; a missed
  non-null gold value is an FN).
- Line items: greedy tuple matching -> precision/recall/F1.
- Fuzzy fields (names): judge score in [0, 1] (LLM judge or similarity fallback).
- overall: weighted blend used by the promotion gate.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from extraction.schema import EXACT_FIELDS, FUZZY_FIELDS

OVERALL_WEIGHTS = {"field_f1": 0.5, "line_item_f1": 0.3, "fuzzy_score": 0.2}


def _norm(field: str, value: Any) -> Any:
    if value is None:
        return None
    if field in ("subtotal", "tax", "total"):
        try:
            return round(float(value), 2)
        except (TypeError, ValueError):
            return str(value)
    s = str(value).strip().lower()
    if field == "currency":
        s = s.upper()
    return re.sub(r"\s+", " ", s)


def exact_field_stats(gold: dict, pred: dict) -> dict:
    """Per-doc TP/FP/FN over EXACT_FIELDS + per-field correctness."""
    tp = fp = fn = 0
    correct = {}
    for f in EXACT_FIELDS:
        g, p = _norm(f, gold.get(f)), _norm(f, pred.get(f))
        ok = g == p
        correct[f] = ok
        if p is not None and g is not None:
            tp += ok
            fp += not ok
            fn += not ok
        elif p is not None and g is None:
            fp += 1
        elif p is None and g is not None:
            fn += 1
    return {"tp": tp, "fp": fp, "fn": fn, "correct": correct}


def _item_key(item: dict) -> tuple:
    return (
        re.sub(r"\s+", " ", str(item.get("description", "")).strip().lower()),
        round(float(item.get("quantity") or 0), 2),
        round(float(item.get("unit_price") or 0), 2),
        round(float(item.get("amount") or 0), 2),
    )


def line_item_stats(gold_items: list, pred_items: list) -> dict:
    gold_keys = [_item_key(i) for i in gold_items]
    pred_keys = [_item_key(i) for i in pred_items]
    tp = 0
    remaining = list(gold_keys)
    for pk in pred_keys:
        if pk in remaining:
            remaining.remove(pk)
            tp += 1
    return {"tp": tp, "fp": len(pred_keys) - tp, "fn": len(gold_keys) - tp}


def f1(tp: int, fp: int, fn: int) -> float:
    denom = 2 * tp + fp + fn
    return (2 * tp / denom) if denom else 1.0


def fuzzy_similarity(gold: Optional[str], pred: Optional[str]) -> float:
    """Deterministic fallback for the LLM judge on gold-labelled data."""
    import difflib
    if gold is None and pred is None:
        return 1.0
    if gold is None or pred is None:
        return 0.0
    a = re.sub(r"[^a-z0-9 ]", "", str(gold).lower()).strip()
    b = re.sub(r"[^a-z0-9 ]", "", str(pred).lower()).strip()
    return difflib.SequenceMatcher(None, a, b).ratio()


def score_dataset(golds: list[dict], preds: list[dict],
                  fuzzy_scorer=None) -> dict:
    """golds/preds are aligned lists of Invoice-shaped dicts.
    fuzzy_scorer(field, gold_val, pred_val, doc_index) -> [0,1]; defaults to
    fuzzy_similarity."""
    assert len(golds) == len(preds)
    etp = efp = efn = 0
    ltp = lfp = lfn = 0
    exact_correct_docs = 0
    per_field_correct: dict[str, int] = {f: 0 for f in EXACT_FIELDS}
    fuzzy_scores = []
    for i, (g, p) in enumerate(zip(golds, preds)):
        es = exact_field_stats(g, p)
        etp += es["tp"]; efp += es["fp"]; efn += es["fn"]
        for f, ok in es["correct"].items():
            per_field_correct[f] += ok
        if all(es["correct"].values()):
            exact_correct_docs += 1
        ls = line_item_stats(g.get("line_items") or [], p.get("line_items") or [])
        ltp += ls["tp"]; lfp += ls["fp"]; lfn += ls["fn"]
        for f in FUZZY_FIELDS:
            if fuzzy_scorer:
                fuzzy_scores.append(fuzzy_scorer(f, g.get(f), p.get(f), i))
            else:
                fuzzy_scores.append(fuzzy_similarity(g.get(f), p.get(f)))

    n = len(golds) or 1
    report = {
        "n_docs": len(golds),
        "exact_acc": exact_correct_docs / n,
        "field_f1": f1(etp, efp, efn),
        "line_item_f1": f1(ltp, lfp, lfn),
        "fuzzy_score": (sum(fuzzy_scores) / len(fuzzy_scores)) if fuzzy_scores else 1.0,
        "per_field_acc": {f: c / n for f, c in per_field_correct.items()},
    }
    report["overall"] = round(sum(report[k] * w for k, w in OVERALL_WEIGHTS.items()), 4)
    return report
