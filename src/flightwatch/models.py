"""Data model for flight search results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Segment:
    """One flight (takeoff to landing). Times are local to each airport."""

    from_airport: str
    to_airport: str
    departure: datetime
    arrival: datetime
    duration_min: int
    airline: str = ""
    flight_number: str = ""


@dataclass(frozen=True)
class Itinerary:
    """One bookable option for one direction of a search.

    For a round-trip search, Google prices the whole round trip but lists the
    outbound options; ``price`` is then the round-trip total.
    """

    price: int
    airlines: tuple[str, ...]
    segments: tuple[Segment, ...]
    source: str = ""
    extras: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def origin(self) -> str:
        return self.segments[0].from_airport

    @property
    def destination(self) -> str:
        return self.segments[-1].to_airport

    @property
    def departure(self) -> datetime:
        return self.segments[0].departure

    @property
    def arrival(self) -> datetime:
        return self.segments[-1].arrival

    @property
    def stops(self) -> int:
        return len(self.segments) - 1

    @property
    def layovers_min(self) -> list[int]:
        # A layover is at one airport, so both times share a time zone.
        return [
            int((nxt.departure - prev.arrival).total_seconds() // 60)
            for prev, nxt in zip(self.segments, self.segments[1:])
        ]

    @property
    def total_min(self) -> int:
        """Door-to-door at the airports: air time plus layovers (time-zone safe)."""
        return sum(s.duration_min for s in self.segments) + sum(self.layovers_min)

    @property
    def overnight(self) -> bool:
        """True if any layover crosses midnight."""
        return any(
            nxt.departure.date() > prev.arrival.date()
            for prev, nxt in zip(self.segments, self.segments[1:])
        )

    def key(self) -> tuple:
        """Identity of the itinerary, independent of price and source."""
        return tuple((s.from_airport, s.to_airport, s.departure, s.flight_number) for s in self.segments)

    def summary(self) -> str:
        route = " > ".join([self.origin] + [s.to_airport for s in self.segments])
        h, m = divmod(self.total_min, 60)
        return (
            f"${self.price:>4} {'/'.join(self.airlines):28.28} {route:17} "
            f"{self.departure:%m-%d %H:%M} -> {self.arrival:%m-%d %H:%M} {h}h{m:02}"
            f"{' overnight' if self.overnight else ''}"
        )
