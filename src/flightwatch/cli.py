"""flightwatch: scan flight prices, plan group trips, and report changes."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from . import notify
from .config import load_trip
from .history import History, compare_plans, fare_drops
from .html_report import render_html
from .planner import diverse, plan_trip
from .report import render, render_changes
from .scan import jobs_for, run_scan
from .store import Store


def _db_path(trip_file: str, db: str | None) -> Path:
    return Path(db) if db else Path("data") / f"{Path(trip_file).stem}.sqlite"


def _check(args, trip) -> int:
    today = date.today()
    store = Store(_db_path(args.trip, args.db))
    history = History(store)
    top = diverse(plan_trip(trip, store.latest), max(args.top, trip.alerts.top_n))
    prev = history.last_run(trip)
    changes = compare_plans(trip, prev, top)
    if prev is not None:
        changes += fare_drops(trip, store)

    shown = top[: args.top]
    text = render_changes(changes) + "\n\n" + render(trip, shown)
    print(text)
    html = render_html(trip, changes, shown, today)
    if args.html:
        Path(args.html).parent.mkdir(parents=True, exist_ok=True)
        Path(args.html).write_text(html)
        print(f"\nHTML report: {args.html}")

    if args.email or args.email_always:
        if args.email_always or notify.should_send(changes, today, trip.weekly_summary_day):
            user, password, to = notify.settings()
            subj = notify.subject(trip.name, changes, top[0].cost if top else None)
            notify.send(notify.build_message(user, to, subj, text, html), user, password)
            print(f"\nEmail sent to {len(to)} recipient(s).")
        else:
            print("\nNo email: no alerts, and today is not the weekly summary day.")

    # Save only after a successful email, so a failed email does not hide the change next time.
    if not args.no_save:
        history.save_run(trip, top)
    store.close()
    return 0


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
    cp.add_argument("--html", help="also write the report to this HTML file")
    cp.add_argument("--email", action="store_true",
                    help="email the report if there are alerts (or on the weekly summary day)")
    cp.add_argument("--email-always", action="store_true", help="email the report even without changes")

    args = ap.parse_args(argv)
    notify.load_dotenv()
    trip = load_trip(args.trip)

    if args.cmd == "check":
        return _check(args, trip)

    if args.cmd == "scan":
        jobs = jobs_for(trip)
        if args.dry_run:
            print(f"{len(jobs)} searches for {trip.name} "
                  f"(~{len(jobs) * (1 + trip.scan_delay_seconds) / 60:.0f} min)")
            return 0
        store = Store(_db_path(args.trip, args.db))
        stats = run_scan(trip, store, force=args.force)
        stats["pruned"] = store.prune(trip.scan_keep_days)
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
