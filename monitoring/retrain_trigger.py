"""When drift fires, open a retrain trigger:

1. Persist an event (dashboard shows it).
2. Write a trigger artifact under data/triggers/ (what an orchestration
   pick-up job would consume).
3. Best-effort: dispatch the GitHub Actions retrain workflow if GITHUB_TOKEN
   and GITHUB_REPOSITORY are configured.

De-duplicates: no new trigger while one is still open.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from serving import store

ROOT = Path(__file__).resolve().parents[1]
TRIGGER_DIR = ROOT / "data" / "triggers"


def _open_triggers() -> list[Path]:
    if not TRIGGER_DIR.exists():
        return []
    return [p for p in TRIGGER_DIR.glob("retrain-*.json")
            if json.loads(p.read_text(encoding="utf-8")).get("status") == "open"]


def open_retrain_trigger(drift_result: dict) -> dict:
    existing = _open_triggers()
    if existing:
        return {"created": False, "reason": "trigger already open",
                "trigger": existing[0].name}

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    payload = {
        "id": f"retrain-{ts}",
        "status": "open",
        "opened_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cause": drift_result,
        "suggested_action": ("Refresh golden set with recent production docs + "
                             "human corrections, retrain/re-tune challenger, "
                             "re-run eval gate."),
    }
    TRIGGER_DIR.mkdir(parents=True, exist_ok=True)
    path = TRIGGER_DIR / f"{payload['id']}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    store.log_event("retrain_trigger", payload)
    _dispatch_github_workflow(payload)
    return {"created": True, "trigger": path.name}


def resolve_triggers() -> int:
    """Mark all open triggers resolved (called after a successful retrain/promotion)."""
    n = 0
    for p in _open_triggers():
        data = json.loads(p.read_text(encoding="utf-8"))
        data["status"] = "resolved"
        data["resolved_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
        n += 1
    return n


def _dispatch_github_workflow(payload: dict) -> None:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        return
    try:
        import httpx
        httpx.post(
            f"https://api.github.com/repos/{repo}/actions/workflows/retrain.yml/dispatches",
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json"},
            json={"ref": "main", "inputs": {"trigger_id": payload["id"]}},
            timeout=10)
    except Exception:
        pass  # trigger artifact + event are the source of truth; dispatch is best-effort
