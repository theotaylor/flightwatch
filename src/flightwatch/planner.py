"""Combine one-way flights into the cheapest group plans.

A plan has a shape, a start date and a length for the shared group stop:

* ``stop_first``: everyone flies into a stop airport and arrives by the first
  stop night. After the stop, the group goes to the base. Each traveler flies
  home from any base airport, at least ``base_min_nights`` after the stop.
* ``stop_last``: each traveler flies into any base airport, at least
  ``base_min_nights`` before the stop. Everyone flies home from a stop airport
  on or after the day the stop ends.

Each traveler's trip length (return date minus departure date) must be in
their ``trip_days`` range. Cost = ticket price + ground transfer for that
airport. Travelers buy separate tickets, so each traveler is optimized
independently for a given stop; the group total is the sum.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from .config import Ground, Limits, Traveler, Trip
from .models import Itinerary

Fetch = Callable[[str, str, date], "list[Itinerary] | None"]


@dataclass(frozen=True)
class Choice:
    date: date
    airport: str
    itinerary: Itinerary
    ground: Ground

    @property
    def cost(self) -> int:
        return self.itinerary.price + self.ground.cost


@dataclass(frozen=True)
class TravelerPlan:
    traveler: str
    out: Choice
    ret: Choice

    @property
    def cost(self) -> int:
        return self.out.cost + self.ret.cost

    @property
    def days(self) -> int:
        return (self.ret.date - self.out.date).days


@dataclass(frozen=True)
class GroupPlan:
    shape: str | None
    stop_start: date | None   # first night of the group stop
    stop_nights: int
    travelers: tuple[TravelerPlan, ...]

    @property
    def cost(self) -> int:
        return sum(t.cost for t in self.travelers)

    @property
    def stop_end(self) -> date | None:
        return self.stop_start + timedelta(days=self.stop_nights) if self.stop_start else None


def acceptable(it: Itinerary, limits: Limits) -> bool:
    if it.stops > limits.max_stops:
        return False
    if it.total_min > limits.max_flight_hours * 60:
        return False
    if any(m > limits.max_layover_hours * 60 for m in it.layovers_min):
        return False
    return not (it.overnight and not limits.allow_overnight_layover)


class FlightTable:
    """Cheapest acceptable flight per (direction, date, airport) for one traveler.

    For outbound flights it also keeps the cheapest same-day arrival, because a
    flight that lands after midnight can miss the first night of the stop.
    """

    def __init__(self, trip: Trip, traveler: Traveler, fetch: Fetch):
        self.trip = trip
        self.out_any: dict[tuple[date, str], Itinerary] = {}
        self.out_same_day: dict[tuple[date, str], Itinerary] = {}
        self.ret: dict[tuple[date, str], Itinerary] = {}
        self._cache: dict = {}
        for d in trip.dates:
            for airport in trip.destinations:
                for home in traveler.home:
                    for it in fetch(home, airport, d) or []:
                        if not acceptable(it, trip.limits):
                            continue
                        self._keep(self.out_any, (d, airport), it)
                        if it.arrival.date() <= d:
                            self._keep(self.out_same_day, (d, airport), it)
                    for it in fetch(airport, home, d) or []:
                        if acceptable(it, trip.limits):
                            self._keep(self.ret, (d, airport), it)

    @staticmethod
    def _keep(table: dict, key, it: Itinerary) -> None:
        cur = table.get(key)
        if cur is None or (it.price, it.total_min) < (cur.price, cur.total_min):
            table[key] = it

    def best_out(self, d: date, airports: dict[str, Ground], arrive_by: date) -> Choice | None:
        """Cheapest outbound on date ``d`` that lands no later than ``arrive_by``."""
        if d > arrive_by:
            return None
        table = self.out_same_day if d == arrive_by else self.out_any
        return self._best(table, d, airports)

    def best_ret(self, d: date, airports: dict[str, Ground]) -> Choice | None:
        return self._best(self.ret, d, airports)

    def _best(self, table: dict, d: date, airports: dict[str, Ground]) -> Choice | None:
        # The same few airport sets are asked for many times; ids are stable for a run.
        key = (id(table), d, id(airports))
        if key not in self._cache:
            self._cache[key] = self._compute_best(table, d, airports)
        return self._cache[key]

    @staticmethod
    def _compute_best(table: dict, d: date, airports: dict[str, Ground]) -> Choice | None:
        best = None
        for code, ground in airports.items():
            it = table.get((d, code))
            if it is None:
                continue
            c = Choice(d, code, it, ground)
            if best is None or (c.cost, it.total_min) < (best.cost, best.itinerary.total_min):
                best = c
        return best


def best_for_traveler(
    table: FlightTable, traveler: Traveler, trip: Trip, *,
    out_airports: dict[str, Ground], arrive_by: date,
    ret_airports: dict[str, Ground], ret_from: date,
) -> TravelerPlan | None:
    lo, hi = traveler.trip_days
    best: TravelerPlan | None = None
    d = trip.earliest_departure
    while d <= arrive_by:
        out = table.best_out(d, out_airports, arrive_by)
        if out is not None:
            first = max(ret_from, d + timedelta(days=lo))
            last = min(trip.latest_return, d + timedelta(days=hi))
            r = first
            while r <= last:
                ret = table.best_ret(r, ret_airports)
                if ret is not None:
                    plan = TravelerPlan(traveler.name, out, ret)
                    if best is None or plan.cost < best.cost:
                        best = plan
                r += timedelta(days=1)
        d += timedelta(days=1)
    return best


def plan_trip(trip: Trip, fetch: Fetch) -> list[GroupPlan]:
    """All feasible group plans, cheapest first."""
    tables = {t.name: FlightTable(trip, t, fetch) for t in trip.travelers}
    plans: list[GroupPlan] = []
    gs = trip.group_stop
    base_gap = timedelta(days=trip.base_min_nights)

    if gs is None:
        members = []
        for t in trip.travelers:
            p = best_for_traveler(
                tables[t.name], t, trip, out_airports=trip.base_airports,
                arrive_by=trip.latest_return, ret_airports=trip.base_airports,
                ret_from=trip.earliest_departure,
            )
            if p is None:
                return []
            members.append(p)
        return [GroupPlan(None, None, 0, tuple(members))]

    for shape in gs.shapes:
        for start in trip.dates:
            for nights in range(gs.nights[0], gs.nights[1] + 1):
                end = start + timedelta(days=nights)
                if end > trip.latest_return:
                    continue
                if shape == "stop_first":
                    kw = {"out_airports": gs.airports, "arrive_by": start,
                              "ret_airports": trip.base_airports, "ret_from": end + base_gap}
                else:
                    kw = {"out_airports": trip.base_airports, "arrive_by": start - base_gap,
                              "ret_airports": gs.airports, "ret_from": end}
                members = []
                for t in trip.travelers:
                    p = best_for_traveler(tables[t.name], t, trip, **kw)
                    if p is None:
                        break
                    members.append(p)
                else:
                    plans.append(GroupPlan(shape, start, nights, tuple(members)))
    plans.sort(key=lambda p: (p.cost, sum(t.out.itinerary.total_min + t.ret.itinerary.total_min
                                          for t in p.travelers)))
    return plans


def diverse(plans: list[GroupPlan], n: int, min_gap_days: int = 3) -> list[GroupPlan]:
    """Top ``n`` plans, skipping near-copies (same shape, start within ``min_gap_days``)."""
    picked: list[GroupPlan] = []
    for p in plans:
        if any(q.shape == p.shape and q.stop_start and p.stop_start
               and abs((q.stop_start - p.stop_start).days) < min_gap_days for q in picked):
            continue
        picked.append(p)
        if len(picked) == n:
            break
    return picked
