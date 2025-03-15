"""Input drift monitoring.

One drift metric, chosen to actually fire: embed every input document with a
256-dim hashed bag-of-tokens embedding (stdlib-only, deterministic), keep the
golden set's centroid as the reference, and measure the cosine distance
between the reference centroid and the centroid of the most recent production
window. Distance above DRIFT_THRESHOLD => drift alert => retrain trigger.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from serving import store

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "data" / "drift_reference.json"

DIM = 256
DRIFT_THRESHOLD = 0.15
WINDOW = 50           # most recent N production requests
MIN_WINDOW = 20       # don't evaluate drift on fewer requests than this


def embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    for tok in re.findall(r"[a-zA-Zà-üÀ-Ü]{2,}|\d+[.,]\d+", text.lower()):
        h = int(hashlib.md5(tok.encode()).hexdigest()[:8], 16)
        vec[h % DIM] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def centroid(vectors: list[list[float]]) -> list[float]:
    n = len(vectors)
    c = [sum(v[i] for v in vectors) / n for i in range(DIM)]
    norm = math.sqrt(sum(x * x for x in c)) or 1.0
    return [x / norm for x in c]


def cosine_distance(a: list[float], b: list[float]) -> float:
    return 1.0 - sum(x * y for x, y in zip(a, b))


def build_reference(texts: list[str]) -> None:
    ref = centroid([embed(t) for t in texts])
    REFERENCE_PATH.parent.mkdir(parents=True, exist_ok=True)
    REFERENCE_PATH.write_text(json.dumps({"centroid": ref, "n": len(texts)}),
                              encoding="utf-8")


def check_drift(log: bool = True) -> dict:
    """Compare recent production inputs to the golden reference."""
    if not REFERENCE_PATH.exists():
        return {"status": "no_reference"}
    ref = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))["centroid"]
    recent = store.rows(
        "SELECT input_text FROM requests ORDER BY id DESC LIMIT ?", (WINDOW,))
    if len(recent) < MIN_WINDOW:
        return {"status": "insufficient_data", "window_size": len(recent),
                "min_window": MIN_WINDOW}
    cur = centroid([embed(r["input_text"]) for r in recent])
    value = round(cosine_distance(ref, cur), 4)
    fired = value > DRIFT_THRESHOLD
    result = {"status": "ok", "metric": "embedding_cosine_distance",
              "value": value, "threshold": DRIFT_THRESHOLD,
              "fired": fired, "window_size": len(recent)}
    if log:
        store.log_drift_check(result["metric"], value, DRIFT_THRESHOLD,
                              fired, len(recent))
        if fired:
            store.log_event("drift_alert", result)
            from monitoring.retrain_trigger import open_retrain_trigger
            result["retrain_trigger"] = open_retrain_trigger(result)
    return result


def judge_score_decay(window: int = 50) -> dict:
    """Secondary signal shown on the dashboard: rolling judge score vs the
    first `window` production requests."""
    first = store.rows(
        "SELECT AVG(judge_score) AS s FROM (SELECT judge_score FROM requests "
        "WHERE judge_score IS NOT NULL ORDER BY id ASC LIMIT ?)", (window,))
    last = store.rows(
        "SELECT AVG(judge_score) AS s FROM (SELECT judge_score FROM requests "
        "WHERE judge_score IS NOT NULL ORDER BY id DESC LIMIT ?)", (window,))
    return {"baseline_judge": first[0]["s"], "recent_judge": last[0]["s"]}
