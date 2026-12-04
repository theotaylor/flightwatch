"""Command line: ``flightwatch scan TRIP`` and ``flightwatch plan TRIP``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import load_trip
from .history import History, compare_plans, fare_drops
from .planner import diverse, plan_trip
from .report import render, render_changes
from .scan import jobs_for, run_scan
from .store import Store


def _db_path(trip_file: str, db: str | None) -> Path:
    return Path(db) if db else Path("data") / f"{Path(trip_file).stem}.sqlite"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="flightwatch", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("scan", help="search and store prices for every route and date the trip needs")
    sp.add_argument("trip")
    sp.add_argument("--db")
    sp.add_argument("--force", action="store_true", help="search again even if results are fresh")
    sp.add_argument("--dry-run", action="store_true", help="only print how many searches are needed")

    pp = sub.add_parser("plan", help="print the cheapest group plans from stored prices")
    pp.add_argument("trip")
    pp.add_argument("--db")
    pp.add_argument("--top", type=int, default=5)

    cp = sub.add_parser("check", help="compare today's plans and fares with the last check")
    cp.add_argument("trip")
    cp.add_argument("--db")
    cp.add_argument("--top", type=int, default=5)
    cp.add_argument("--no-save", action="store_true", help="do not record this check")

    args = ap.parse_args(argv)
    trip = load_trip(args.trip)

    if args.cmd == "check":
        store = Store(_db_path(args.trip, args.db))
        history = History(store)
        top = diverse(plan_trip(trip, store.latest), max(args.top, trip.alerts.top_n))
        prev = history.last_run(trip)
        changes = compare_plans(trip, prev, top)
        if prev is not None:
            changes += fare_drops(trip, store)
        if not args.no_save:
            history.save_run(trip, top)
        store.close()
        print(render_changes(changes))
        print()
        print(render(trip, top[: args.top]))
        return 0

    if args.cmd == "scan":
        jobs = jobs_for(trip)
        if args.dry_run:
            print(f"{len(jobs)} searches for {trip.name} "
                  f"(~{len(jobs) * (1 + trip.scan_delay_seconds) / 60:.0f} min)")
            return 0
        store = Store(_db_path(args.trip, args.db))
        stats = run_scan(trip, store, force=args.force)
        store.close()
        print(stats)
        return 1 if stats["errors"] > stats["total"] // 2 else 0

    store = Store(_db_path(args.trip, args.db))
    plans = plan_trip(trip, store.latest)
    store.close()
    print(render(trip, diverse(plans, args.top)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
