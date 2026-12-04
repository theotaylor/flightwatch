"""Combine one-way flights into the cheapest group plans.

A plan has a shape, a start date and a length (nights) for the shared group
stop. The stop is the first or the last part of everyone's trip:

* ``stop_first``: a traveler flies into a stop airport 0-1 days before the
  stop starts (landing by the first night), or arrives early at the base and
  travels to the stop. After the stop, everyone goes to the base. Each traveler
  flies home from a base airport at least ``base_min_nights`` after the stop.
* ``stop_last``: a traveler flies into a base airport at least
  ``base_min_nights`` before the stop. After the stop, a traveler flies home
  from a stop airport on the day the stop ends, or goes back to the base and
  flies home later from a base airport.

Each traveler's trip length (return date minus departure date) must be in
their ``trip_days`` range. Cost = ticket + ground transfer (+ an extra
base<->stop transfer for an early or late base visit) + a hotel night when a
long ground transfer meets a late landing or an early flight. Travelers buy
separate tickets, so each traveler is optimized independently for a given
stop; the group total is the sum.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta

from .config import Ground, Limits, OddHours, Traveler, Trip
from .models import Itinerary

Fetch = Callable[[str, str, date], "list[Itinerary] | None"]


@dataclass(frozen=True)
class Choice:
    date: date
    airport: str
    itinerary: Itinerary
    ground: Ground
    hotel: int = 0
    note: str = ""

    @property
    def cost(self) -> int:
        return self.itinerary.price + self.ground.cost + self.hotel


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

    @property
    def flight_minutes(self) -> int:
        return self.out.itinerary.total_min + self.ret.itinerary.total_min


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
        """The day everyone leaves the stop."""
        return self.stop_start + timedelta(days=self.stop_nights) if self.stop_start else None


@dataclass(frozen=True)
class OutRule:
    airports: dict[str, Ground]
    depart_from: date
    arrive_by: date
    note: str = ""


@dataclass(frozen=True)
class RetRule:
    airports: dict[str, Ground]
    depart_from: date
    depart_to: date
    note: str = ""


def acceptable(it: Itinerary, limits: Limits) -> bool:
    if it.stops > limits.max_stops:
        return False
    if it.total_min > limits.max_flight_hours * 60:
        return False
    if any(m > limits.max_layover_hours * 60 for m in it.layovers_min):
        return False
    return not (it.overnight and not limits.allow_overnight_layover)


def hotel_night(it: Itinerary, ground: Ground, odd: OddHours, outbound: bool) -> int:
    if ground.hours < odd.min_ground_hours:
        return 0
    if outbound and it.arrival.hour >= odd.late_arrival_hour:
        return odd.hotel_cost
    if not outbound and it.departure.hour < odd.early_departure_hour:
        return odd.hotel_cost
    return 0


class FlightTable:
    """Cheapest acceptable flight per (direction, date, airport) for one traveler.

    For outbound flights it also keeps the cheapest same-day arrival, because a
    flight that lands after midnight can miss the first night of the stop.
    """

    def __init__(self, trip: Trip, traveler: Traveler, fetch: Fetch):
        self.trip = trip
        self.out_any: dict[tuple[date, str], list[Itinerary]] = {}
        self.out_same_day: dict[tuple[date, str], list[Itinerary]] = {}
        self.ret: dict[tuple[date, str], list[Itinerary]] = {}
        self._cache: dict = {}
        for d in trip.dates:
            for airport in trip.destinations:
                for home in traveler.home:
                    for it in fetch(home, airport, d) or []:
                        if acceptable(it, trip.limits):
                            self.out_any.setdefault((d, airport), []).append(it)
                            if it.arrival.date() <= d:
                                self.out_same_day.setdefault((d, airport), []).append(it)
                    for it in fetch(airport, home, d) or []:
                        if acceptable(it, trip.limits):
                            self.ret.setdefault((d, airport), []).append(it)

    def best_out(self, d: date, rule: OutRule) -> Choice | None:
        """Cheapest outbound on date ``d`` that lands no later than ``rule.arrive_by``."""
        if d > rule.arrive_by:
            return None
        table = self.out_same_day if d == rule.arrive_by else self.out_any
        return self._best(table, d, rule.airports, rule.note, outbound=True)

    def best_ret(self, d: date, rule: RetRule) -> Choice | None:
        return self._best(self.ret, d, rule.airports, rule.note, outbound=False)

    def _best(self, table, d, airports, note, outbound) -> Choice | None:
        # The same few airport sets are asked for many times; ids are stable for a run.
        key = (id(table), d, id(airports))
        if key not in self._cache:
            best = None
            for code, ground in airports.items():
                for it in table.get((d, code), []):
                    hotel = hotel_night(it, ground, self.trip.odd_hours, outbound)
                    c = Choice(d, code, it, ground, hotel, note)
                    if best is None or (c.cost, it.total_min) < (best.cost, best.itinerary.total_min):
                        best = c
            self._cache[key] = best
        return self._cache[key]


def _days(a: date, b: date):
    while a <= b:
        yield a
        a += timedelta(days=1)


def best_for_traveler(table: FlightTable, traveler: Traveler, trip: Trip,
                      outs: list[OutRule], rets: list[RetRule]) -> TravelerPlan | None:
    lo, hi = traveler.trip_days
    best: TravelerPlan | None = None
    for orule in outs:
        for d in _days(max(trip.earliest_departure, orule.depart_from), orule.arrive_by):
            out = table.best_out(d, orule)
            if out is None:
                continue
            for rrule in rets:
                first = max(rrule.depart_from, d + timedelta(days=lo))
                last = min(rrule.depart_to, trip.latest_return, d + timedelta(days=hi))
                for r in _days(first, last):
                    ret = table.best_ret(r, rrule)
                    if ret is None:
                        continue
                    plan = TravelerPlan(traveler.name, out, ret)
                    if best is None or (plan.cost, plan.flight_minutes) < (best.cost, best.flight_minutes):
                        best = plan
    return best


def _plus(airports: dict[str, Ground], extra: Ground) -> dict[str, Ground]:
    return {k: Ground(g.hours, g.cost + extra.cost) for k, g in airports.items()}


def plan_trip(trip: Trip, fetch: Fetch) -> list[GroupPlan]:
    """All feasible group plans, cheapest first."""
    tables = {t.name: FlightTable(trip, t, fetch) for t in trip.travelers}
    gs = trip.group_stop
    one_day = timedelta(days=1)
    gap = timedelta(days=trip.base_min_nights)

    if gs is None:
        members = []
        for t in trip.travelers:
            p = best_for_traveler(
                tables[t.name], t, trip,
                [OutRule(trip.base_airports, trip.earliest_departure, trip.latest_return)],
                [RetRule(trip.base_airports, trip.earliest_departure, trip.latest_return)],
            )
            if p is None:
                return []
            members.append(p)
        return [GroupPlan(None, None, 0, tuple(members))]

    # An early or late base visit adds one more base<->stop transfer.
    base_plus_transfer = _plus(trip.base_airports, gs.transfer_to_base)
    plans: list[GroupPlan] = []
    for shape in gs.shapes:
        for start in trip.dates:
            for nights in range(gs.nights[0], gs.nights[1] + 1):
                end = start + timedelta(days=nights)
                if end > trip.latest_return:
                    continue
                if shape == "stop_first":
                    outs = [OutRule(gs.airports, start - one_day, start),
                            OutRule(base_plus_transfer, trip.earliest_departure, start - one_day,
                                    note="arrives early at base")]
                    rets = [RetRule(trip.base_airports, end + gap, trip.latest_return)]
                else:
                    outs = [OutRule(trip.base_airports, trip.earliest_departure, start - gap)]
                    rets = [RetRule(gs.airports, end, end),
                            RetRule(base_plus_transfer, end + one_day, trip.latest_return,
                                    note="stays late at base")]
                members = []
                for t in trip.travelers:
                    p = best_for_traveler(tables[t.name], t, trip, outs, rets)
                    if p is None:
                        break
                    members.append(p)
                else:
                    plans.append(GroupPlan(shape, start, nights, tuple(members)))
    plans.sort(key=lambda p: (p.cost, sum(t.flight_minutes for t in p.travelers)))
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
