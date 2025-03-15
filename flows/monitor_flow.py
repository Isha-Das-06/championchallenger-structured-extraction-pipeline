"""Scheduled monitoring: run the drift check on an interval.

With Prefect installed:   python -m flows.monitor_flow --serve
Without Prefect (plain):  python -m flows.monitor_flow --interval 60
"""
from __future__ import annotations

import argparse
import time

from monitoring.drift import check_drift
from serving import store


def monitor_once() -> dict:
    store.init_db()
    result = check_drift()
    print(f"[monitor] drift check: {result}")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true",
                    help="serve as a Prefect deployment (requires prefect)")
    ap.add_argument("--interval", type=int, default=60, help="seconds between checks")
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    if args.once:
        monitor_once()
        return

    if args.serve:
        from prefect import flow
        prefect_flow = flow(name="drift-monitor")(monitor_once)
        prefect_flow.serve(name="drift-monitor-every-minute",
                           interval=args.interval)
        return

    while True:  # dependency-free fallback loop
        monitor_once()
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
