"""Eval gate: the challenger may only be promoted if it beats the champion on
the golden set by at least MARGIN on the overall score. Run in CI on every PR;
exit code 1 fails the build (i.e. blocks promotion/deploy).

Usage:
    python -m evals.gate            # evaluate both, print verdict, exit 0/1
    python -m evals.gate --promote  # additionally promote in the registry on pass
"""
from __future__ import annotations

import argparse
import json
import sys

from evals.run_eval import evaluate_strategy, load_golden
from extraction import registry
from serving import store

MARGIN = 0.01  # challenger must beat champion by this much on `overall`


def run_gate(promote: bool = False) -> dict:
    docs = load_golden()
    reg = registry.init_if_missing()
    champ = evaluate_strategy(reg["champion"], docs, "gate", "champion")
    chal = evaluate_strategy(reg["challenger"], docs, "gate", "challenger")

    delta = round(chal["overall"] - champ["overall"], 4)
    passed = delta >= MARGIN
    result = {
        "passed": passed,
        "margin_required": MARGIN,
        "delta": delta,
        "champion": {"id": reg["champion"]["id"], "overall": champ["overall"]},
        "challenger": {"id": reg["challenger"]["id"], "overall": chal["overall"]},
        "n_docs": len(docs),
    }
    store.init_db()
    store.log_event("gate", result)

    if passed and promote:
        registry.promote_challenger(
            reason=f"eval gate passed: +{delta} overall on {len(docs)} golden docs",
            eval_summary=result)
        store.log_event("promotion", result)
        result["promoted"] = True
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--promote", action="store_true",
                    help="promote challenger in the registry if the gate passes")
    args = ap.parse_args()
    result = run_gate(promote=args.promote)
    print(json.dumps(result, indent=2))
    if result["passed"]:
        print(f"\nGATE PASSED: challenger beats champion by {result['delta']} "
              f"(required margin {MARGIN}).")
        sys.exit(0)
    print(f"\nGATE FAILED: delta {result['delta']} < required margin {MARGIN}. "
          "Challenger is NOT eligible for promotion.")
    sys.exit(1)


if __name__ == "__main__":
    main()
