"""Champion/challenger model registry.

Single JSON file (models/registry.json) holding the current champion, the
current challenger, the canary traffic fraction, and full promotion history.
MLflow tracks runs; this file tracks *deployment* state.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "models" / "registry.json"
_LOCK = threading.Lock()

DEFAULT_REGISTRY = {
    "task": "invoice-extraction",
    "canary_fraction": 0.2,
    "champion": {
        "id": "champ-zero-shot-v1",
        "display_name": "Zero-shot strict (ruleset v1)",
        "engine": "mock",  # switch to "llm" when ANTHROPIC_API_KEY is available
        "params": {"ruleset": "v1", "error_rate": 0.10,
                   "model": "claude-haiku-4-5-20251001", "prompt_style": "zero_shot"},
        "promoted_at": None,
    },
    "challenger": {
        "id": "chal-few-shot-v2",
        "display_name": "Few-shot multi-locale (ruleset v2)",
        "engine": "mock",
        "params": {"ruleset": "v2", "error_rate": 0.04,
                   "model": "claude-sonnet-5", "prompt_style": "few_shot"},
        "promoted_at": None,
    },
    "history": [],
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load() -> dict:
    if REGISTRY_PATH.exists():
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    return json.loads(json.dumps(DEFAULT_REGISTRY))


def save(reg: dict) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(json.dumps(reg, indent=2), encoding="utf-8")


def init_if_missing() -> dict:
    with _LOCK:
        if not REGISTRY_PATH.exists():
            save(DEFAULT_REGISTRY)
        return load()


def set_canary_fraction(fraction: float) -> dict:
    with _LOCK:
        reg = load()
        reg["canary_fraction"] = max(0.0, min(1.0, fraction))
        save(reg)
        return reg


def promote_challenger(reason: str, eval_summary: dict | None = None) -> dict:
    """Challenger becomes champion; old champion is retained as the new
    challenger slot's baseline (demoted)."""
    with _LOCK:
        reg = load()
        old_champ, new_champ = reg["champion"], reg["challenger"]
        new_champ["promoted_at"] = _now()
        reg["history"].append({
            "at": _now(),
            "action": "promote",
            "promoted": new_champ["id"],
            "demoted": old_champ["id"],
            "reason": reason,
            "eval_summary": eval_summary or {},
        })
        reg["champion"], reg["challenger"] = new_champ, old_champ
        save(reg)
        return reg
