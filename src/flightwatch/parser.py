"""Parse Google Flights result payloads.

Google Flights sends results as nested JSON arrays in two places:

* the first HTML page, inside ``<script class="ds:1">`` (about 10 options), and
* ``GetShoppingResults`` responses that the page loads afterwards (the full list).

Both use the same payload layout. Options are in ``payload[2][0]`` ("top
flights") and ``payload[3][0]`` ("other flights"). Field positions come from
the fast-flights project (https://github.com/AWeirdDev/fast-flights).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime

from selectolax.lexbor import LexborHTMLParser

from .models import Itinerary, Segment

RESULT_LISTS = (2, 3)


def _time(value) -> tuple[int, int]:
    # Google omits zero parts: [8] = 08:00, [None, 31] = 00:31.
    padded = [*(value or []), None, None]
    return padded[0] or 0, padded[1] or 0


def _dt(date_parts, time_parts) -> datetime:
    y, mo, d = date_parts
    h, mi = _time(time_parts)
    return datetime(y, mo, d, h, mi)


def _segment(raw: list) -> Segment:
    flight_no = ""
    if len(raw) > 22 and isinstance(raw[22], list) and len(raw[22]) > 1:
        flight_no = f"{raw[22][0]}{raw[22][1]}"
    return Segment(
        from_airport=raw[3],
        to_airport=raw[6],
        departure=_dt(raw[20], raw[8]),
        arrival=_dt(raw[21], raw[10]),
        duration_min=raw[11],
        airline=raw[22][3] if len(raw) > 22 and isinstance(raw[22], list) and len(raw[22]) > 3 else "",
        flight_number=flight_no,
    )


def parse_payload(payload: list, source: str = "") -> list[Itinerary]:
    """Extract itineraries from one decoded results payload."""
    out: list[Itinerary] = []
    for idx in RESULT_LISTS:
        block = payload[idx] if len(payload) > idx else None
        if not block or not block[0]:
            continue
        for item in block[0]:
            try:
                flight = item[0]
                price = item[1][0][1]
                segments = tuple(_segment(s) for s in flight[2])
            except (IndexError, TypeError, ValueError):
                continue  # incomplete entry (for example, no price shown)
            if price is None or not segments:
                continue
            out.append(Itinerary(price=price, airlines=tuple(flight[1]), segments=segments, source=source))
    return out


def payload_from_html(html: str) -> list | None:
    """Return the results payload embedded in the first HTML page, or None."""
    script = LexborHTMLParser(html).css_first(r"script.ds\:1")
    if script is None:
        return None
    data = script.text().split("data:", 1)[1].rsplit(",", 1)[0]
    if data.endswith("errorHasStatus: true"):
        return None
    return json.loads(data)


def payloads_from_rpc(body: str) -> Iterable[list]:
    """Yield results payloads from a ``GetShoppingResults`` response body.

    The body starts with ``)]}'`` and then has length-prefixed lines. Each JSON
    line is a list of frames; result frames look like ``["wrb.fr", id, "<json>"]``.
    """
    for line in body.splitlines():
        line = line.strip()
        if not line.startswith("[["):
            continue
        try:
            frames = json.loads(line)
        except json.JSONDecodeError:
            continue
        for frame in frames:
            if isinstance(frame, list) and len(frame) > 2 and frame[0] == "wrb.fr" and frame[2]:
                yield json.loads(frame[2])


def dedupe(itineraries: Iterable[Itinerary]) -> list[Itinerary]:
    """Keep the cheapest copy of each itinerary, sorted by price."""
    best: dict[tuple, Itinerary] = {}
    for it in itineraries:
        k = it.key()
        if k not in best or it.price < best[k].price:
            best[k] = it
    return sorted(best.values(), key=lambda i: (i.price, i.total_min))
