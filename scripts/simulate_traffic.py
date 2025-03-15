"""Send synthetic production traffic at the running API.

    python -m scripts.simulate_traffic --n 60                # normal traffic
    python -m scripts.simulate_traffic --n 60 --drifted      # EU-style drifted docs
"""
from __future__ import annotations

import argparse

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--drifted", action="store_true")
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

    r = httpx.post(f"{args.api}/api/simulate",
                   json={"n": args.n, "drifted": args.drifted, "seed": args.seed},
                   timeout=300)
    r.raise_for_status()
    print(r.json())

    check = httpx.post(f"{args.api}/api/drift/check", timeout=60)
    print("drift:", check.json())


if __name__ == "__main__":
    main()
