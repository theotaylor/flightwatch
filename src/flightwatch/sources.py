"""Read Google Flights for free.

``HtmlSource`` makes one page request through fast-flights and parses the
results embedded in the page (about 10 per search). A live comparison with a
headless browser that read the full result list (Phase 1, 2026-12-04) found
the same cheapest option in all 9 test searches.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from fast_flights import FlightQuery, create_query, fetch_flights_html

from .models import Itinerary
from .parser import dedupe, parse_payload, payload_from_html

TripType = Literal["one-way", "round-trip"]


@dataclass(frozen=True)
class Search:
    """One Google Flights search. ``ret`` is set only for a round trip.

    Use airport codes, not cities: a city can have several airports
    (Mexico City is ``MEX`` and ``NLU``).
    """

    origin: str
    destination: str
    depart: str  # YYYY-MM-DD
    ret: str | None = None

    @property
    def trip(self) -> TripType:
        return "round-trip" if self.ret else "one-way"

    def label(self) -> str:
        r = f"/{self.ret}" if self.ret else ""
        return f"{self.origin}-{self.destination} {self.depart}{r}"

    def query(self):
        legs = [FlightQuery(date=self.depart, from_airport=self.origin, to_airport=self.destination)]
        if self.ret:
            legs.append(FlightQuery(date=self.ret, from_airport=self.destination, to_airport=self.origin))
        return create_query(flights=legs, trip=self.trip, currency="USD", language="en")

    def url(self) -> str:
        """Google Flights link for this search (for reports)."""
        return self.query().url() + "&gl=us"


class SourceError(RuntimeError):
    """The source returned no usable data (blocked, consent page, layout change)."""


class HtmlSource:
    name = "html"

    def search(self, s: Search) -> list[Itinerary]:
        """Return options sorted by price. An empty list means no flights that day."""
        html = fetch_flights_html(s.query())
        payload = payload_from_html(html)
        if payload is None:
            raise SourceError(f"{s.label()}: no results payload in page (blocked or layout change?)")
        return dedupe(parse_payload(payload, source=self.name))
