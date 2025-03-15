"""Run a strategy (champion / challenger / both) over the golden set.

Logs params + metrics to MLflow (if installed) and appends a row to the local
eval_runs table that the dashboard reads.

Usage:
    python -m evals.run_eval --role both
    python -m evals.run_eval --role challenger --dataset data/golden/golden_set.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from evals.judge import judge_field
from evals.metrics import score_dataset
from extraction import registry
from extraction.engines import build_engine
from serving import store

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "data" / "golden" / "golden_set.jsonl"
CORRECTIONS = ROOT / "data" / "golden" / "corrections.jsonl"
EDGE_CASES = ROOT / "data" / "golden" / "edge_cases.jsonl"


def load_golden(path: Path = GOLDEN, include_extras: bool = True) -> list[dict]:
    docs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if include_extras:
        for extra in (EDGE_CASES, CORRECTIONS):
            if extra.exists():
                docs += [json.loads(l) for l in extra.read_text(encoding="utf-8").splitlines() if l.strip()]
    # corrections may re-label an id that's already present; last write wins
    by_id = {d["id"]: d for d in docs}
    return list(by_id.values())


def evaluate_strategy(strategy: dict, docs: list[dict], dataset_name: str,
                      role: str, log: bool = True) -> dict:
    engine = build_engine(strategy)
    preds = []
    for d in docs:
        try:
            preds.append(engine.extract(d["text"], doc_key=d["id"]).model_dump())
        except Exception:
            preds.append({})
    golds = [d["truth"] for d in docs]
    report = score_dataset(golds, preds,
                           fuzzy_scorer=lambda f, g, p, i: judge_field(f, g, p))
    report["model_id"] = strategy["id"]
    report["role"] = role

    mlflow_run_id = None
    if log:
        mlflow_run_id = _log_mlflow(strategy, report, dataset_name)
        store.init_db()
        store.log_eval_run(role, strategy["id"], dataset_name, report, mlflow_run_id)
        store.log_event("eval", {"role": role, "model_id": strategy["id"],
                                 "overall": report["overall"], "dataset": dataset_name})
    return report


def _log_mlflow(strategy: dict, report: dict, dataset_name: str):
    try:
        import mlflow
        mlflow.set_tracking_uri(os.environ.get(
            "MLFLOW_TRACKING_URI", f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}"))
        mlflow.set_experiment("invoice-extraction")
        with mlflow.start_run(run_name=f"{report['role']}:{strategy['id']}") as run:
            mlflow.log_params({"model_id": strategy["id"], "engine": strategy["engine"],
                               "dataset": dataset_name,
                               **{f"param_{k}": v for k, v in strategy.get("params", {}).items()}})
            mlflow.log_metrics({k: report[k] for k in
                                ("exact_acc", "field_f1", "line_item_f1", "fuzzy_score", "overall")})
            for f, acc in report["per_field_acc"].items():
                mlflow.log_metric(f"field_acc_{f}", acc)
            return run.info.run_id
    except Exception as e:  # mlflow not installed / tracking issue — never block evals
        print(f"[mlflow] skipped: {e}")
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["champion", "challenger", "both"], default="both")
    ap.add_argument("--dataset", default=str(GOLDEN))
    ap.add_argument("--no-log", action="store_true")
    args = ap.parse_args()

    docs = load_golden(Path(args.dataset))
    reg = registry.init_if_missing()
    roles = ["champion", "challenger"] if args.role == "both" else [args.role]
    for role in roles:
        rep = evaluate_strategy(reg[role], docs, Path(args.dataset).name, role,
                                log=not args.no_log)
        print(f"\n=== {role}: {reg[role]['id']} on {len(docs)} docs ===")
        for k in ("exact_acc", "field_f1", "line_item_f1", "fuzzy_score", "overall"):
            print(f"  {k:14s} {rep[k]:.4f}")


if __name__ == "__main__":
    main()
