"""FastAPI serving layer.

- POST /api/extract routes each request champion-vs-challenger by the canary
  fraction, extracts, judge-scores, and logs everything.
- Registry endpoints expose canary control and gated promotion (eval gate +
  live canary metrics must both hold, unless force=true).
- Corrections flow back into the golden set (human-in-the-loop).
- Serves the built React dashboard from dashboard/dist when present.
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from evals.judge import judge_production
from extraction import registry
from extraction.engines import build_engine
from monitoring import drift as drift_mod
from monitoring.retrain_trigger import resolve_triggers
from serving import store

ROOT = Path(__file__).resolve().parents[1]
CORRECTIONS_PATH = ROOT / "data" / "golden" / "corrections.jsonl"

app = FastAPI(title="Invoice extraction — champion/challenger")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])

_rng = random.Random()


@app.on_event("startup")
def _startup():
    store.init_db()
    registry.init_if_missing()


# --------------------------------------------------------------- extraction

class ExtractRequest(BaseModel):
    text: str
    doc_id: Optional[str] = None


def _serve_one(text: str, doc_id: Optional[str]) -> dict:
    reg = registry.load()
    role = "challenger" if _rng.random() < reg["canary_fraction"] else "champion"
    strategy = reg[role]
    engine = build_engine(strategy)
    t0 = time.perf_counter()
    try:
        extraction = engine.extract(text, doc_key=doc_id or text[:64]).model_dump()
        parse_ok = True
    except Exception:
        extraction, parse_ok = None, False
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    judge_score = judge_production(text, extraction)
    request_id = store.log_request(role, strategy["id"], doc_id, text, extraction,
                                   parse_ok, judge_score, latency_ms)
    return {"request_id": request_id, "model_role": role, "model_id": strategy["id"],
            "extraction": extraction, "parse_ok": parse_ok,
            "judge_score": judge_score, "latency_ms": latency_ms}


@app.post("/api/extract")
def extract(req: ExtractRequest):
    return _serve_one(req.text, req.doc_id)


class SimulateRequest(BaseModel):
    n: int = 30
    drifted: bool = False
    seed: Optional[int] = None


@app.post("/api/simulate")
def simulate(req: SimulateRequest):
    """Generate synthetic traffic server-side (demo convenience)."""
    from datagen.invoice_generator import generate
    seed = req.seed if req.seed is not None else _rng.randint(0, 10 ** 6)
    docs = generate(min(req.n, 200), seed=seed, drifted=req.drifted,
                    noise=0.01, id_prefix="live")
    results = [_serve_one(d["text"], d["id"]) for d in docs]
    scores = [r["judge_score"] for r in results if r["judge_score"] is not None]
    return {"sent": len(results), "drifted": req.drifted,
            "avg_judge_score": round(sum(scores) / len(scores), 4) if scores else None}


# ----------------------------------------------------------------- registry

class CanaryRequest(BaseModel):
    fraction: float


class PromoteRequest(BaseModel):
    force: bool = False


MIN_CANARY_REQUESTS = 20
LIVE_EPSILON = 0.05  # challenger live judge score may trail champion by at most this


def _live_stats(limit: int = 300) -> dict:
    rows = store.rows(
        "SELECT model_role, COUNT(*) AS n, AVG(judge_score) AS judge, "
        "AVG(parse_ok) AS parse_rate, AVG(latency_ms) AS latency FROM "
        "(SELECT * FROM requests ORDER BY id DESC LIMIT ?) GROUP BY model_role",
        (limit,))
    return {r["model_role"]: {"n": r["n"], "judge": round(r["judge"] or 0, 4),
                              "parse_rate": round(r["parse_rate"] or 0, 4),
                              "latency_ms": round(r["latency"] or 0, 2)}
            for r in rows}


@app.get("/api/registry")
def get_registry():
    return registry.load()


@app.post("/api/registry/canary")
def set_canary(req: CanaryRequest):
    return registry.set_canary_fraction(req.fraction)


@app.post("/api/registry/promote")
def promote(req: PromoteRequest):
    """Canary promotion: needs a passing eval gate AND live metrics holding."""
    gates = store.rows(
        "SELECT payload_json FROM events WHERE type='gate' ORDER BY id DESC LIMIT 1")
    gate = json.loads(gates[0]["payload_json"]) if gates else None
    live = _live_stats()
    checks = {
        "eval_gate_passed": bool(gate and gate.get("passed")),
        "canary_volume_ok": live.get("challenger", {}).get("n", 0) >= MIN_CANARY_REQUESTS,
        "live_quality_ok": (
            "challenger" in live and "champion" in live and
            live["challenger"]["judge"] >= live["champion"]["judge"] - LIVE_EPSILON),
    }
    if not req.force and not all(checks.values()):
        raise HTTPException(status_code=409, detail={
            "message": "promotion blocked", "checks": checks,
            "latest_gate": gate, "live": live})
    reg = registry.promote_challenger(
        reason="forced promotion" if req.force and not all(checks.values())
        else "eval gate + live canary metrics passed",
        eval_summary={"gate": gate, "live": live, "checks": checks})
    resolved = resolve_triggers()
    store.log_event("promotion", {"checks": checks, "forced": req.force,
                                  "resolved_triggers": resolved,
                                  "new_champion": reg["champion"]["id"]})
    return {"registry": reg, "checks": checks, "resolved_triggers": resolved}


# --------------------------------------------------------------- monitoring

@app.get("/api/metrics/live")
def metrics_live(limit: int = 300):
    timeline = store.rows(
        "SELECT id, ts, model_role, model_id, judge_score, parse_ok, latency_ms "
        "FROM requests ORDER BY id DESC LIMIT ?", (limit,))
    return {"summary": _live_stats(limit), "timeline": list(reversed(timeline)),
            "judge_decay": drift_mod.judge_score_decay()}


@app.get("/api/drift")
def drift_history(limit: int = 100):
    checks = store.rows(
        "SELECT * FROM drift_checks ORDER BY id DESC LIMIT ?", (limit,))
    return {"threshold": drift_mod.DRIFT_THRESHOLD,
            "checks": list(reversed(checks))}


@app.post("/api/drift/check")
def drift_check_now():
    return drift_mod.check_drift()


@app.get("/api/evals")
def evals(limit: int = 100):
    runs = store.rows("SELECT * FROM eval_runs ORDER BY id DESC LIMIT ?", (limit,))
    return {"runs": list(reversed(runs))}


@app.get("/api/events")
def events(limit: int = 100):
    evs = store.rows("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
    for e in evs:
        e["payload"] = json.loads(e.pop("payload_json") or "{}")
    return {"events": evs}


# -------------------------------------------------------------- corrections

class CorrectionRequest(BaseModel):
    request_id: int
    corrected: dict
    note: str = ""


@app.get("/api/requests")
def recent_requests(limit: int = 50, below_judge: float = 1.01):
    rows = store.rows(
        "SELECT id, ts, model_role, model_id, doc_id, input_text, output_json, "
        "parse_ok, judge_score FROM requests WHERE judge_score < ? "
        "ORDER BY id DESC LIMIT ?", (below_judge, limit))
    for r in rows:
        r["output"] = json.loads(r.pop("output_json") or "null")
    return {"requests": rows}


@app.post("/api/corrections")
def submit_correction(req: CorrectionRequest):
    """Human-in-the-loop: a fixed extraction becomes a new golden example."""
    rows = store.rows("SELECT * FROM requests WHERE id = ?", (req.request_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="request not found")
    from extraction.schema import Invoice
    try:
        truth = Invoice.model_validate(req.corrected).model_dump()
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"invalid correction: {e}")
    correction_id = store.save_correction(req.request_id, truth, req.note)
    CORRECTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CORRECTIONS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"id": f"corr-{req.request_id}",
                            "text": rows[0]["input_text"], "truth": truth}) + "\n")
    store.log_event("correction", {"request_id": req.request_id,
                                   "correction_id": correction_id})
    n_corrections = store.rows("SELECT COUNT(*) AS n FROM corrections")[0]["n"]
    return {"correction_id": correction_id, "added_to_golden_set": True,
            "total_corrections": n_corrections}


# ---------------------------------------------------------------- dashboard

DIST = ROOT / "dashboard" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="dashboard")
