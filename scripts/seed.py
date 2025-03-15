"""Bootstrap everything: golden set, edge cases, drift reference, DB,
registry, and (unless --data-only) the initial champion/challenger evals.

    python -m scripts.seed
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from datagen.edge_cases import generate_edge_cases
from datagen.invoice_generator import generate
from extraction import registry
from monitoring.drift import build_reference
from serving import store

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "data" / "golden"


def write_jsonl(path: Path, docs: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs) + "\n",
                    encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-golden", type=int, default=60)
    ap.add_argument("--n-edge", type=int, default=10)
    ap.add_argument("--data-only", action="store_true",
                    help="skip the initial eval runs (CI does its own)")
    args = ap.parse_args()

    golden = generate(args.n_golden, seed=7, noise=0.01, id_prefix="gold")
    write_jsonl(GOLDEN_DIR / "golden_set.jsonl", golden)
    print(f"golden set: {len(golden)} docs -> data/golden/golden_set.jsonl")

    edge = generate_edge_cases(args.n_edge)
    write_jsonl(GOLDEN_DIR / "edge_cases.jsonl", edge)
    print(f"edge cases: {len(edge)} docs -> data/golden/edge_cases.jsonl")

    build_reference([d["text"] for d in golden])
    print("drift reference centroid -> data/drift_reference.json")

    store.init_db()
    registry.init_if_missing()
    print("db + model registry initialized")

    if not args.data_only:
        from evals.run_eval import evaluate_strategy, load_golden
        docs = load_golden()
        reg = registry.load()
        for role in ("champion", "challenger"):
            rep = evaluate_strategy(reg[role], docs, "golden_set.jsonl", role)
            print(f"initial eval [{role}] {reg[role]['id']}: "
                  f"overall={rep['overall']:.4f} field_f1={rep['field_f1']:.4f}")


if __name__ == "__main__":
    main()
