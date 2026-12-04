"""Compare today's plans and fares with earlier runs, and report what changed."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime

from .config import Alerts, Trip
from .planner import GroupPlan, acceptable
from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_runs (
    id      INTEGER PRIMARY KEY,
    trip    TEXT NOT NULL,
    run_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_items (
    run_id      INTEGER NOT NULL REFERENCES plan_runs(id),
    rank        INTEGER NOT NULL,
    shape       TEXT,
    stop_start  TEXT,
    nights      INTEGER NOT NULL,
    cost        INTEGER NOT NULL,
    summary     TEXT NOT NULL            -- JSON: per-traveler legs, for the report
);
"""


@dataclass(frozen=True)
class SavedPlan:
    rank: int
    shape: str | None
    stop_start: str | None
    nights: int
    cost: int

    @property
    def ident(self) -> tuple:
        return (self.shape, self.stop_start, self.nights)


@dataclass(frozen=True)
class Change:
    kind: str        # best_drop | best_rise | new_top | fare_drop | first_run
    severity: str    # alert | info
    message: str


def _ident(p: GroupPlan) -> tuple:
    return (p.shape, p.stop_start.isoformat() if p.stop_start else None, p.stop_nights)


def _describe(shape, stop_start, nights, stop_name) -> str:
    if shape is None:
        return "plan"
    where = "first" if shape == "stop_first" else "last"
    d = date.fromisoformat(stop_start)
    return f"{stop_name} {where}, {d:%b %d} ({nights} nights)"


class History:
    def __init__(self, store: Store):
        self.db = store.db
        self.db.executescript(SCHEMA)

    def last_run(self, trip: Trip) -> list[SavedPlan] | None:
        row = self.db.execute(
            "SELECT id FROM plan_runs WHERE trip=? ORDER BY run_at DESC, id DESC LIMIT 1", (trip.name,)
        ).fetchone()
        if row is None:
            return None
        rows = self.db.execute(
            "SELECT rank, shape, stop_start, nights, cost FROM plan_items WHERE run_id=? ORDER BY rank",
            (row[0],),
        ).fetchall()
        return [SavedPlan(*r) for r in rows]

    def save_run(self, trip: Trip, plans: list[GroupPlan], run_at: datetime | None = None) -> None:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO plan_runs (trip, run_at) VALUES (?, ?)",
                (trip.name, (run_at or datetime.now(UTC)).isoformat()),
            )
            self.db.executemany(
                "INSERT INTO plan_items (run_id, rank, shape, stop_start, nights, cost, summary) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (cur.lastrowid, i, p.shape, _ident(p)[1], p.stop_nights, p.cost,
                     json.dumps([{"traveler": t.traveler, "cost": t.cost,
                                  "out": [t.out.date.isoformat(), t.out.airport, t.out.itinerary.price],
                                  "ret": [t.ret.date.isoformat(), t.ret.airport, t.ret.itinerary.price]}
                                 for t in p.travelers]))
                    for i, p in enumerate(plans, 1)
                ],
            )


def compare_plans(trip: Trip, prev: list[SavedPlan] | None, cur: list[GroupPlan]) -> list[Change]:
    """Changes in the ranked plans since the previous run."""
    a: Alerts = trip.alerts
    stop = trip.group_stop.name if trip.group_stop else ""
    if prev is None:
        return [Change("first_run", "info", "First check for this trip; today's plans are the baseline.")]
    if not cur:
        return [Change("best_rise", "alert", "No feasible plan today (was available before).")] if prev else []
    changes: list[Change] = []
    best, old_best = cur[0], (prev[0] if prev else None)
    if old_best is not None:
        diff = old_best.cost - best.cost
        threshold = max(a.min_drop_dollars, old_best.cost * a.min_drop_percent / 100)
        label = _describe(best.shape, _ident(best)[1], best.stop_nights, stop)
        if diff >= threshold:
            changes.append(Change(
                "best_drop", "alert",
                f"Best plan is ${diff} cheaper: ${best.cost} (was ${old_best.cost}) — {label}."))
        elif -diff >= a.min_drop_dollars:
            changes.append(Change(
                "best_rise", "info",
                f"Best plan is ${-diff} more expensive: ${best.cost} (was ${old_best.cost}) — {label}."))
    old_top = {p.ident for p in prev[: a.top_n]}
    for p in cur[: a.top_n]:
        if _ident(p) not in old_top:
            changes.append(Change(
                "new_top", "alert",
                f"New top-{a.top_n} plan: ${p.cost} — "
                f"{_describe(p.shape, _ident(p)[1], p.stop_nights, stop)}."))
    return changes


def fare_drops(trip: Trip, store: Store) -> list[Change]:
    """Routes and dates whose cheapest acceptable fare fell to a new low.

    Compares the latest successful search with all earlier successful searches
    for the same route and date.
    """
    a: Alerts = trip.alerts
    rows = store.db.execute(
        "SELECT s.origin, s.destination, s.depart, s.id, s.fetched_at FROM searches s "
        "WHERE s.status='ok' ORDER BY s.origin, s.destination, s.depart, s.fetched_at"
    ).fetchall()
    by_route: dict[tuple, list[int]] = {}
    for o, d, dep, sid, _ in rows:
        by_route.setdefault((o, d, dep), []).append(sid)

    def cheapest(sid: int) -> int | None:
        best = None
        for it in store.itineraries(sid):
            if acceptable(it, trip.limits) and (best is None or it.price < best):
                best = it.price
        return best

    homes = trip.homes
    latest_by_direction: dict[str, list[int]] = {"out": [], "ret": []}
    candidates = []
    for (o, d, dep), sids in by_route.items():
        now = cheapest(sids[-1])
        if now is None:
            continue
        latest_by_direction["out" if o in homes else "ret"].append(now)
        if len(sids) < 2:
            continue
        earlier = [p for p in (cheapest(s) for s in sids[:-1]) if p is not None]
        if not earlier:
            continue
        prev = cheapest(sids[-2]) or min(earlier)
        if now < min(earlier) and prev - now >= a.fare_drop_dollars:
            candidates.append((prev - now, o, d, dep, now, prev))

    # Only report drops that are close to the best fare in the same direction;
    # a new low that is still far more expensive than other days is not a better option.
    best = {k: min(v) for k, v in latest_by_direction.items() if v}
    found = [
        c for c in candidates
        if c[4] <= best["out" if c[1] in homes else "ret"] + a.fare_drop_near_best
    ]
    found.sort(reverse=True)
    return [
        Change("fare_drop", "alert",
               f"{o}->{d} {date.fromisoformat(dep):%a %b %d}: ${now} (was ${prev}, new low).")
        for _, o, d, dep, now, prev in found[: a.max_fare_drops]
    ]
