"""SQLite persistence: production request log, eval history, drift checks,
corrections, and pipeline events. stdlib-only, safe for the single-process dev
server (one connection per call)."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "app.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    model_role TEXT NOT NULL,          -- champion | challenger
    model_id TEXT NOT NULL,
    doc_id TEXT,
    input_text TEXT NOT NULL,
    output_json TEXT,
    parse_ok INTEGER NOT NULL,
    judge_score REAL,
    latency_ms REAL
);
CREATE TABLE IF NOT EXISTS eval_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    role TEXT NOT NULL,
    model_id TEXT NOT NULL,
    dataset TEXT NOT NULL,
    n_docs INTEGER,
    exact_acc REAL,
    field_f1 REAL,
    line_item_f1 REAL,
    fuzzy_score REAL,
    overall REAL,
    mlflow_run_id TEXT,
    detail_json TEXT
);
CREATE TABLE IF NOT EXISTS drift_checks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    threshold REAL NOT NULL,
    fired INTEGER NOT NULL,
    window_size INTEGER
);
CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    request_id INTEGER NOT NULL,
    corrected_json TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    type TEXT NOT NULL,               -- eval | gate | promotion | drift_alert | retrain_trigger | correction
    payload_json TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    with connect() as con:
        con.executescript(SCHEMA)


def log_request(model_role: str, model_id: str, doc_id: str | None, input_text: str,
                output: dict | None, parse_ok: bool, judge_score: float | None,
                latency_ms: float) -> int:
    with connect() as con:
        cur = con.execute(
            "INSERT INTO requests (ts, model_role, model_id, doc_id, input_text, "
            "output_json, parse_ok, judge_score, latency_ms) VALUES (?,?,?,?,?,?,?,?,?)",
            (_now(), model_role, model_id, doc_id, input_text,
             json.dumps(output) if output is not None else None,
             int(parse_ok), judge_score, latency_ms))
        return cur.lastrowid


def log_eval_run(role: str, model_id: str, dataset: str, report: dict,
                 mlflow_run_id: str | None = None) -> None:
    with connect() as con:
        con.execute(
            "INSERT INTO eval_runs (ts, role, model_id, dataset, n_docs, exact_acc, "
            "field_f1, line_item_f1, fuzzy_score, overall, mlflow_run_id, detail_json) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (_now(), role, model_id, dataset, report["n_docs"], report["exact_acc"],
             report["field_f1"], report["line_item_f1"], report["fuzzy_score"],
             report["overall"], mlflow_run_id, json.dumps(report)))


def log_drift_check(metric: str, value: float, threshold: float, fired: bool,
                    window_size: int) -> None:
    with connect() as con:
        con.execute(
            "INSERT INTO drift_checks (ts, metric, value, threshold, fired, window_size) "
            "VALUES (?,?,?,?,?,?)",
            (_now(), metric, value, threshold, int(fired), window_size))


def log_event(type_: str, payload: dict) -> None:
    with connect() as con:
        con.execute("INSERT INTO events (ts, type, payload_json) VALUES (?,?,?)",
                    (_now(), type_, json.dumps(payload)))


def save_correction(request_id: int, corrected: dict, note: str = "") -> int:
    with connect() as con:
        cur = con.execute(
            "INSERT INTO corrections (ts, request_id, corrected_json, note) VALUES (?,?,?,?)",
            (_now(), request_id, json.dumps(corrected), note))
        return cur.lastrowid


def rows(query: str, params: tuple = ()) -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute(query, params).fetchall()]
