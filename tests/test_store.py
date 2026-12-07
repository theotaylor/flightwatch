from datetime import UTC, date, datetime, timedelta

from flightwatch.models import Itinerary, Segment
from flightwatch.store import Store

D = date(2027, 1, 15)
NOW = datetime(2026, 12, 30, tzinfo=UTC)


def it(price):
    dep = datetime(2027, 1, 15, 10)
    return Itinerary(price, ("XX",), (Segment("BOS", "MEX", dep, dep + timedelta(hours=5), 300),))


def test_prune_removes_old_searches_and_their_itineraries(tmp_path):
    s = Store(tmp_path / "t.sqlite")
    s.save("BOS", "MEX", D, [it(300)], fetched_at=NOW - timedelta(days=30))
    s.save("BOS", "MEX", D, [it(250)], fetched_at=NOW - timedelta(days=1))
    assert s.prune(21, now=NOW) == 1
    assert s.db.execute("SELECT COUNT(*) FROM searches").fetchone()[0] == 1
    assert s.db.execute("SELECT COUNT(*) FROM itineraries").fetchone()[0] == 1
    assert s.latest("BOS", "MEX", D)[0].price == 250
    s.close()


def test_round_trip_through_store(tmp_path):
    s = Store(tmp_path / "t.sqlite")
    s.save("BOS", "MEX", D, [it(300), it(200)])
    got = s.latest("BOS", "MEX", D)
    assert [i.price for i in got] == [200, 300]
    assert got[0].segments[0].from_airport == "BOS"
    assert s.latest("BOS", "QRO", D) is None
    s.close()
