"""Collect one-way prices for every route and date a trip needs."""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass
from datetime import date, timedelta

from .config import Trip
from .sources import HtmlSource, Search, SourceError
from .store import Store


@dataclass(frozen=True)
class Job:
    origin: str
    destination: str
    depart: date


def jobs_for(trip: Trip) -> list[Job]:
    """Outbound flights (home -> destination) and return flights (destination -> home).

    Outbound dates stop early enough for the shortest trip; return dates start
    late enough for it.
    """
    shortest = min(t.trip_days[0] for t in trip.travelers)
    last_out = trip.latest_return - timedelta(days=shortest)
    first_ret = trip.earliest_departure + timedelta(days=shortest)
    jobs = []
    for d in trip.dates:
        for home in sorted(trip.homes):
            for dest in sorted(trip.destinations):
                if d <= last_out:
                    jobs.append(Job(home, dest, d))
                if d >= first_ret:
                    jobs.append(Job(dest, home, d))
    return jobs


def run_scan(trip: Trip, store: Store, *, source: HtmlSource | None = None, retries: int = 2,
             force: bool = False, log=print) -> dict:
    source = source or HtmlSource()
    jobs = jobs_for(trip)
    stats = {"total": len(jobs), "skipped_fresh": 0, "ok": 0, "no_flights": 0, "errors": 0}
    started = time.monotonic()
    for i, job in enumerate(jobs, 1):
        if not force and store.is_fresh(job.origin, job.destination, job.depart, trip.scan_max_age_hours):
            stats["skipped_fresh"] += 1
            continue
        search = Search(job.origin, job.destination, job.depart.isoformat())
        error = None
        results = []
        for attempt in range(retries + 1):
            try:
                results = source.search(search)
                error = None
                break
            except (SourceError, Exception) as e:  # noqa: BLE001 - network errors vary
                error = f"{type(e).__name__}: {e}"[:300]
                time.sleep(trip.scan_delay_seconds * (2 ** (attempt + 1)))
        store.save(job.origin, job.destination, job.depart, results, error=error)
        if error:
            stats["errors"] += 1
        elif results:
            stats["ok"] += 1
        else:
            stats["no_flights"] += 1
        if i % 25 == 0 or i == len(jobs):
            mins = (time.monotonic() - started) / 60
            log(f"  {i}/{len(jobs)} searches ({mins:.1f} min) {stats}", file=sys.stderr)
        time.sleep(trip.scan_delay_seconds)
    return stats
