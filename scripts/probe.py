"""Phase 1 probe: can fast-flights return reliable Google Flights prices for free?

Compares results with prices seen manually in Google Flights on 2026-12-01.
Usage: uv run python scripts/probe.py
"""

import json
import time

from selectolax.lexbor import LexborHTMLParser

from fast_flights import FlightQuery, create_query, fetch_flights_html
from fast_flights.parser import parse

# (label, trip, legs, price seen manually in browser on 2026-12-01)
CASES = [
    ("BOS-MEX 01-15 OW", "one-way", [("2027-01-15", "BOS", "MEX")], 229),
    ("BOS-QRO 01-20 OW", "one-way", [("2027-01-20", "BOS", "QRO")], 351),
    ("MEX-BOS 01-25 OW", "one-way", [("2027-01-25", "MEX", "BOS")], 273),
    ("QRO-BOS 01-28 OW", "one-way", [("2027-01-28", "QRO", "BOS")], 378),
    ("BOS-MEX RT 01-17/31", "round-trip", [("2027-01-17", "BOS", "MEX"), ("2027-01-31", "MEX", "BOS")], 600),
]


def raw_lists(html: str) -> dict:
    """Count itineraries in each result list of the embedded JS payload."""
    script = LexborHTMLParser(html).css_first(r"script.ds\:1")
    if script is None:
        return {"error": "no ds:1 script (blocked or consent page?)"}
    data = script.text().split("data:", 1)[1].rsplit(",", 1)[0]
    payload = json.loads(data)
    out = {}
    for idx in (2, 3):
        block = payload[idx] if len(payload) > idx else None
        items = block[0] if block and block[0] else []
        prices = sorted(k[1][0][1] for k in items if k and k[1] and k[1][0])
        out[f"payload[{idx}]"] = {"count": len(items), "min": prices[0] if prices else None}
    return out


def fmt(f) -> str:
    legs = " > ".join(f"{s.from_airport.code}-{s.to_airport.code}" for s in f.flights)
    dep = f.flights[0].departure.time
    arr = f.flights[-1].arrival.time
    total = sum(s.duration for s in f.flights)
    return f"${f.price} {'/'.join(f.airlines)} {legs} dep {dep[0]:02}:{dep[1]:02} arr {arr[0]:02}:{arr[1]:02} air {total // 60}h{total % 60:02}"


def main() -> None:
    for label, trip, legs, expected in CASES:
        q = create_query(
            flights=[FlightQuery(date=d, from_airport=a, to_airport=b) for d, a, b in legs],
            trip=trip,
            currency="USD",
            language="en",
        )
        t0 = time.time()
        try:
            html = fetch_flights_html(q)
            secs = time.time() - t0
            lists = raw_lists(html)
            flights = sorted(parse(html), key=lambda f: f.price)
            best = fmt(flights[0]) if flights else "none"
            print(f"{label:22} {secs:4.1f}s expected ${expected} | parsed {len(flights)} | best {best}")
            print(f"{'':22} raw lists: {lists}")
        except Exception as e:  # noqa: BLE001 - probe script, report everything
            print(f"{label:22} ERROR {type(e).__name__}: {e}")
        time.sleep(2)


if __name__ == "__main__":
    main()
