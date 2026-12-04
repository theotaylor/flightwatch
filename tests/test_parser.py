import json
from datetime import datetime
from pathlib import Path

from flightwatch.models import Itinerary, Segment
from flightwatch.parser import dedupe, parse_payload, payloads_from_rpc

FIXTURE = Path(__file__).parent / "fixtures" / "QRO-BOS-2027-01-28.json"


def load():
    return json.loads(FIXTURE.read_text())


def test_parses_both_result_lists():
    payload = load()
    expected = len(payload[2][0] or []) + len(payload[3][0] or [])
    its = parse_payload(payload, source="t")
    assert len(its) == expected
    assert all(it.origin == "QRO" and it.destination == "BOS" for it in its)
    assert all(it.price > 0 for it in its)


def test_segment_fields():
    its = parse_payload(load())
    aa = next(it for it in its if it.segments[0].flight_number == "AA2027")
    seg = aa.segments[0]
    assert (seg.from_airport, seg.to_airport) == ("QRO", "DFW")
    assert seg.departure == datetime(2027, 1, 28, 6, 0)
    assert seg.arrival == datetime(2027, 1, 28, 8, 40)
    assert seg.duration_min == 160
    assert seg.airline == "American"


def test_dedupe_keeps_cheapest_and_sorts():
    its = parse_payload(load())
    doubled = its + [Itinerary(i.price + 50, i.airlines, i.segments) for i in its]
    out = dedupe(doubled)
    assert len(out) == len({i.key() for i in its})
    assert [i.price for i in out] == sorted(i.price for i in out)


def test_rpc_body_framing():
    payload = load()
    frame = json.dumps([["wrb.fr", None, json.dumps(payload)]])
    body = ")]}'\n\n" + str(len(frame)) + "\n" + frame + '\n57\n[["di",128]]\n'
    payloads = list(payloads_from_rpc(body))
    assert len(payloads) == 1
    assert len(parse_payload(payloads[0])) == len(parse_payload(payload))


def _seg(a, b, dep, arr, dur):
    return Segment(a, b, datetime.fromisoformat(dep), datetime.fromisoformat(arr), dur)


def test_total_time_uses_air_time_plus_layover_across_time_zones():
    # QRO 06:00 (UTC-6) -> DFW 08:40 (UTC-6); DFW 10:00 -> BOS 14:45 (UTC-5): 3h45 air.
    it = Itinerary(300, ("AA",), (
        _seg("QRO", "DFW", "2027-01-28T06:00", "2027-01-28T08:40", 160),
        _seg("DFW", "BOS", "2027-01-28T10:00", "2027-01-28T14:45", 225),
    ))
    assert it.layovers_min == [80]
    assert it.total_min == 160 + 80 + 225
    assert it.stops == 1
    assert not it.overnight


def test_overnight_layover():
    it = Itinerary(300, ("AC",), (
        _seg("BOS", "YYZ", "2027-01-15T18:00", "2027-01-15T19:45", 105),
        _seg("YYZ", "MEX", "2027-01-16T08:00", "2027-01-16T11:30", 270),
    ))
    assert it.overnight
