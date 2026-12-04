from datetime import UTC, date, datetime, timedelta

import pytest

from flightwatch.config import Alerts, Ground, GroupStop, Limits, Traveler, Trip
from flightwatch.history import History, compare_plans, fare_drops
from flightwatch.models import Itinerary, Segment
from flightwatch.planner import Choice, GroupPlan, TravelerPlan
from flightwatch.store import Store

D = date(2027, 1, 15)


def it(price, o="BOS", d="MEX", on=D):
    dep = datetime(on.year, on.month, on.day, 10)
    return Itinerary(price, ("XX",), (Segment(o, d, dep, dep + timedelta(hours=5), 300),))


def trip(**alerts) -> Trip:
    return Trip(
        name="t", earliest_departure=D, latest_return=D + timedelta(days=30),
        base_name="B", base_min_nights=3, base_airports={"QRO": Ground(1, 0)},
        group_stop=GroupStop("City", (2, 2), ("stop_first",), {"MEX": Ground(1, 0)}, Ground(4, 0)),
        travelers=(Traveler("A", ("BOS",), (7, 9)),), limits=Limits(), alerts=Alerts(**alerts),
    )


def plan(cost, start_offset=0) -> GroupPlan:
    out = Choice(D, "MEX", it(cost - 100), Ground(1, 0))
    ret = Choice(D + timedelta(days=8), "QRO", it(100, "QRO", "BOS", D + timedelta(days=8)), Ground(1, 0))
    return GroupPlan("stop_first", D + timedelta(days=start_offset), 2, (TravelerPlan("A", out, ret),))


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.sqlite")
    yield s
    s.close()


def kinds(changes):
    return sorted(c.kind for c in changes)


def test_first_run_is_baseline(store):
    t = trip()
    h = History(store)
    assert kinds(compare_plans(t, h.last_run(t), [plan(600)])) == ["first_run"]


def test_best_drop_uses_larger_of_dollars_and_percent(store):
    t = trip(min_drop_dollars=25, min_drop_percent=5)
    h = History(store)
    h.save_run(t, [plan(1000)])
    prev = h.last_run(t)
    assert kinds(compare_plans(t, prev, [plan(960)])) == []            # $40 < 5% of $1000
    assert kinds(compare_plans(t, prev, [plan(950)])) == ["best_drop"]


def test_best_rise_is_info(store):
    t = trip()
    h = History(store)
    h.save_run(t, [plan(600)])
    changes = compare_plans(t, h.last_run(t), [plan(640)])
    assert kinds(changes) == ["best_rise"] and changes[0].severity == "info"


def test_new_plan_in_top_n(store):
    t = trip(top_n=2)
    h = History(store)
    h.save_run(t, [plan(600, 0), plan(610, 5)])
    prev = h.last_run(t)
    assert kinds(compare_plans(t, prev, [plan(600, 0), plan(610, 5)])) == []
    assert kinds(compare_plans(t, prev, [plan(600, 0), plan(605, 10)])) == ["new_top"]


def test_last_run_returns_latest(store):
    t = trip()
    h = History(store)
    h.save_run(t, [plan(700)], run_at=datetime(2026, 12, 1, tzinfo=UTC))
    h.save_run(t, [plan(650)], run_at=datetime(2026, 12, 2, tzinfo=UTC))
    assert h.last_run(t)[0].cost == 650


def _scan(store, prices, o="BOS", d="MEX"):
    for n, p in enumerate(prices):
        store.save(o, d, D, [it(p, o, d)], fetched_at=datetime(2026, 12, 1 + n, tzinfo=UTC))


def test_fare_drop_to_new_low(store):
    _scan(store, [300, 250])
    assert kinds(fare_drops(trip(fare_drop_dollars=40), store)) == ["fare_drop"]


def test_small_fare_drop_ignored(store):
    _scan(store, [300, 280])
    assert fare_drops(trip(fare_drop_dollars=40), store) == []


def test_fare_drop_ignored_when_far_above_best_fare_that_direction(store):
    _scan(store, [482, 434], o="GDL", d="BOS")           # new low, but...
    _scan(store, [294], o="QRO", d="BOS")                # ...another return is much cheaper
    assert fare_drops(trip(fare_drop_dollars=40, fare_drop_near_best=50), store) == []
    assert kinds(fare_drops(trip(fare_drop_dollars=40, fare_drop_near_best=200), store)) == ["fare_drop"]


def test_fare_drop_must_be_a_new_low(store):
    _scan(store, [300, 200, 250, 205])
    assert fare_drops(trip(fare_drop_dollars=40), store) == []
