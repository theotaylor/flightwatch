import itertools
from datetime import date, datetime, timedelta

from flightwatch.config import Ground, GroupStop, Limits, Traveler, Trip
from flightwatch.models import Itinerary, Segment
from flightwatch.planner import acceptable, diverse, plan_trip

D0 = date(2027, 1, 10)


def day(n: int) -> date:
    return D0 + timedelta(days=n)


def flight(price, o, d, on: date, dep_hour=10, hours=5, via=None, layover_h=1):
    start = datetime(on.year, on.month, on.day, dep_hour)
    if via is None:
        segs = (Segment(o, d, start, start + timedelta(hours=hours), hours * 60),)
    else:
        a1 = start + timedelta(hours=2)
        d2 = a1 + timedelta(hours=layover_h)
        segs = (
            Segment(o, via, start, a1, 120),
            Segment(via, d, d2, d2 + timedelta(hours=hours - 2), (hours - 2) * 60),
        )
    return Itinerary(price, ("XX",), segs)


def make_trip(**over) -> Trip:
    kw = {
        "name": "t", "earliest_departure": day(0), "latest_return": day(30),
        "base_name": "Base", "base_min_nights": 3,
        "base_airports": {"QRO": Ground(1, 35), "MEX": Ground(4, 40)},
        "group_stop": GroupStop("City", (2, 2), ("stop_first", "stop_last"),
                             {"MEX": Ground(0.75, 15)}, Ground(4, 40)),
        "travelers": (Traveler("A", ("BOS",), (7, 9)),),
        "limits": Limits(),
    }
    kw.update(over)
    return Trip(**kw)


def fetcher(flights):
    table = {}
    for it, on in flights:
        table.setdefault((it.origin, it.destination, on), []).append(it)
    return lambda o, d, on: table.get((o, d, on), [])


def test_stop_first_picks_cheapest_valid_combo():
    trip = make_trip(group_stop=GroupStop("City", (2, 2), ("stop_first",),
                                          {"MEX": Ground(0.75, 15)}, Ground(4, 40)))
    flights = [(flight(300, "BOS", "MEX", day(5)), day(5)),
               (flight(200, "BOS", "MEX", day(6)), day(6)),
               (flight(250, "QRO", "BOS", day(13)), day(13)),
               (flight(150, "QRO", "BOS", day(20)), day(20))]   # too long a trip (14 days)
    best = plan_trip(trip, fetcher(flights))[0]
    t = best.travelers[0]
    assert (t.out.date, t.ret.date) == (day(6), day(13))
    assert best.stop_start == day(6) and best.shape == "stop_first"
    # Return is at least stop end (day 8) + 3 base nights.
    assert t.ret.date >= best.stop_end + timedelta(days=3)
    assert best.cost == 200 + 15 + 250 + 35


def test_late_arrival_cannot_make_first_stop_night():
    trip = make_trip(group_stop=GroupStop("City", (2, 2), ("stop_first",),
                                          {"MEX": Ground(0.75, 15)}, Ground(4, 40)))
    red_eye = flight(100, "BOS", "MEX", day(6), dep_hour=22, hours=5)  # lands day 7
    flights = [(red_eye, day(6)), (flight(250, "QRO", "BOS", day(13)), day(13))]
    plans = plan_trip(trip, fetcher(flights))
    assert plans and all(p.stop_start >= day(7) for p in plans)


def test_stop_last_returns_from_stop_airport():
    trip = make_trip(group_stop=GroupStop("City", (2, 2), ("stop_last",),
                                          {"MEX": Ground(0.75, 15)}, Ground(4, 40)))
    flights = [(flight(200, "BOS", "QRO", day(2)), day(2)),
               (flight(220, "MEX", "BOS", day(10)), day(10)),
               (flight(100, "QRO", "BOS", day(10)), day(10))]   # wrong airport for stop_last
    best = plan_trip(trip, fetcher(flights))[0]
    t = best.travelers[0]
    assert t.ret.airport == "MEX" and t.out.airport == "QRO"
    assert t.out.date <= best.stop_start - timedelta(days=3)
    assert t.ret.date >= best.stop_end


def test_each_traveler_keeps_their_own_trip_length():
    trip = make_trip(travelers=(Traveler("Long", ("BOS",), (12, 21)),
                                Traveler("Short", ("BOS",), (7, 9))),
                     group_stop=GroupStop("City", (2, 2), ("stop_first",),
                                          {"MEX": Ground(0.75, 15)}, Ground(4, 40)))
    flights = [(flight(200, "BOS", "MEX", day(n)), day(n)) for n in range(10)]
    flights += [(flight(200, "QRO", "BOS", day(n)), day(n)) for n in range(5, 30)]
    for p in plan_trip(trip, fetcher(flights))[:20]:
        days = {t.traveler: t.days for t in p.travelers}
        assert 12 <= days["Long"] <= 21 and 7 <= days["Short"] <= 9


def test_limits_reject_long_layover_and_overnight():
    lim = Limits(max_flight_hours=14, max_layover_hours=5)
    assert acceptable(flight(1, "BOS", "MEX", D0, via="IAH", layover_h=2, hours=8), lim)
    assert not acceptable(flight(1, "BOS", "MEX", D0, via="IAH", layover_h=6, hours=8), lim)
    overnight = flight(1, "BOS", "MEX", D0, dep_hour=20, via="YYZ", layover_h=4, hours=8)
    assert overnight.overnight and not acceptable(overnight, lim)


def test_no_plan_when_a_traveler_has_no_flights():
    trip = make_trip(travelers=(Traveler("A", ("BOS",), (7, 9)), Traveler("B", ("PVD",), (7, 9))))
    flights = [(flight(200, "BOS", "MEX", day(5)), day(5)), (flight(200, "QRO", "BOS", day(12)), day(12))]
    assert plan_trip(trip, fetcher(flights)) == []


def test_diverse_skips_near_copies():
    trip = make_trip(group_stop=GroupStop("City", (2, 2), ("stop_first",),
                                          {"MEX": Ground(0.75, 15)}, Ground(4, 40)))
    flights = [(flight(200, "BOS", "MEX", day(n)), day(n)) for n in range(20)]
    flights += [(flight(200, "QRO", "BOS", day(n)), day(n)) for n in range(5, 30)]
    top = diverse(plan_trip(trip, fetcher(flights)), 3)
    starts = sorted(p.stop_start for p in top)
    assert all((b - a).days >= 3 for a, b in itertools.pairwise(starts))
