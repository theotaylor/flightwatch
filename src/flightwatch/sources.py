"""Two free ways to read Google Flights.

* ``HtmlSource`` (fast): one page request through fast-flights. It returns
  only the ~10 options embedded in the first page, so it can miss low-cost
  airlines. Use it for the wide scan.
* ``BrowserSource`` (complete): opens the same page in headless Chromium,
  as a person would, and reads the full result list that the page loads.
  Use it for the short list of cheapest dates.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from fast_flights import FlightQuery, create_query, fetch_flights_html

from .models import Itinerary
from .parser import dedupe, parse_payload, payload_from_html, payloads_from_rpc

TripType = Literal["one-way", "round-trip"]


@dataclass(frozen=True)
class Search:
    """One Google Flights search. ``ret`` is set only for a round trip."""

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

    def url(self) -> str:
        return self.query().url() + "&gl=us"

    def query(self):
        legs = [FlightQuery(date=self.depart, from_airport=self.origin, to_airport=self.destination)]
        if self.ret:
            legs.append(FlightQuery(date=self.ret, from_airport=self.destination, to_airport=self.origin))
        return create_query(flights=legs, trip=self.trip, currency="USD", language="en")


class SourceError(RuntimeError):
    """The source returned no usable data (blocked, consent page, layout change)."""


class HtmlSource:
    name = "html"

    def search(self, s: Search) -> list[Itinerary]:
        html = fetch_flights_html(s.query())
        payload = payload_from_html(html)
        if payload is None:
            raise SourceError(f"{s.label()}: no results payload in page (blocked or layout change?)")
        return dedupe(parse_payload(payload, source=self.name))


class BrowserSource:
    """Headless Chromium. Use as a context manager so the browser closes."""

    name = "browser"

    def __init__(self, settle_seconds: float = 4.0, timeout_seconds: float = 30.0):
        self.settle_seconds = settle_seconds
        self.timeout_seconds = timeout_seconds
        self._pw = None
        self._browser = None

    def __enter__(self) -> BrowserSource:
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        return self

    def __exit__(self, *exc) -> None:
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def search(self, s: Search) -> list[Itinerary]:
        if self._browser is None:
            raise RuntimeError("use BrowserSource as a context manager")
        page = self._browser.new_page(locale="en-US")
        bodies: list[str] = []
        last_seen = [time.monotonic()]

        def on_response(resp) -> None:
            if "GetShoppingResults" in resp.url:
                try:
                    bodies.append(resp.text())
                    last_seen[0] = time.monotonic()
                except Exception:  # noqa: BLE001 - response can close early
                    pass

        page.on("response", on_response)
        try:
            page.goto(s.url(), wait_until="domcontentloaded", timeout=self.timeout_seconds * 1000)
            html = page.content()
            # Wait until result responses stop arriving for `settle_seconds`.
            deadline = time.monotonic() + self.timeout_seconds
            while time.monotonic() < deadline:
                page.wait_for_timeout(500)
                if bodies and time.monotonic() - last_seen[0] > self.settle_seconds:
                    break
        finally:
            page.close()

        found: list[Itinerary] = []
        payload = payload_from_html(html)
        if payload is not None:
            found += parse_payload(payload, source=self.name)
        for body in bodies:
            for p in payloads_from_rpc(body):
                found += parse_payload(p, source=self.name)
        if not found:
            raise SourceError(f"{s.label()}: browser page returned no results")
        return dedupe(found)
