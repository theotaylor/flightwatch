from datetime import date
from pathlib import Path

from flightwatch.config import load_trip
from flightwatch.scan import jobs_for

TRIP = Path(__file__).parents[1] / "trips" / "mexico-2027.yaml"


def test_loads_example_trip():
    trip = load_trip(TRIP)
    assert trip.earliest_departure == date(2027, 1, 8)
    assert {t.name for t in trip.travelers} == {"Theo", "Dev", "Shane"}
    assert {"MEX", "NLU"} <= set(trip.group_stop.airports)
    assert {"QRO", "BJX", "TLC"} <= trip.destinations
    assert trip.homes == {"BOS"}


def test_scan_jobs_cover_both_directions_and_trim_dates():
    trip = load_trip(TRIP)
    jobs = jobs_for(trip)
    out = [j for j in jobs if j.origin == "BOS"]
    back = [j for j in jobs if j.destination == "BOS"]
    shortest = 7
    assert max(j.depart for j in out) == date(2027, 2, 28 - shortest)
    assert min(j.depart for j in back) == date(2027, 1, 8 + shortest)
    assert len(jobs) == len(set(jobs))
