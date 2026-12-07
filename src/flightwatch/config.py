"""Trip configuration (one YAML file per trip idea)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Ground:
    hours: float
    cost: int


@dataclass(frozen=True)
class Traveler:
    name: str
    home: tuple[str, ...]
    trip_days: tuple[int, int]


@dataclass(frozen=True)
class GroupStop:
    name: str
    nights: tuple[int, int]
    shapes: tuple[str, ...]
    airports: dict[str, Ground]
    transfer_to_base: Ground


@dataclass(frozen=True)
class Limits:
    max_flight_hours: float = 14
    max_layover_hours: float = 5
    allow_overnight_layover: bool = False
    max_stops: int = 2


@dataclass(frozen=True)
class OddHours:
    """Add a hotel night when a long ground transfer meets a late or early flight."""

    late_arrival_hour: int = 21      # lands at or after this hour
    early_departure_hour: int = 8    # leaves before this hour
    min_ground_hours: float = 2.0
    hotel_cost: int = 60


@dataclass(frozen=True)
class Alerts:
    """When a check counts as a change worth telling someone about."""

    min_drop_dollars: int = 25     # best plan is at least this much cheaper...
    min_drop_percent: float = 5    # ...or at least this percent cheaper (the larger wins)
    top_n: int = 3                 # a new plan entering the top N is a change
    fare_drop_dollars: int = 40    # one route/date fell to a new low by at least this much...
    fare_drop_near_best: int = 50  # ...and is within this much of the cheapest fare that direction
    max_fare_drops: int = 10


@dataclass(frozen=True)
class Trip:
    name: str
    earliest_departure: date
    latest_return: date
    base_name: str
    base_min_nights: int
    base_airports: dict[str, Ground]
    group_stop: GroupStop | None
    travelers: tuple[Traveler, ...]
    limits: Limits = field(default_factory=Limits)
    odd_hours: OddHours = field(default_factory=OddHours)
    alerts: Alerts = field(default_factory=Alerts)
    bag_warning_airlines: tuple[str, ...] = ()
    weekly_summary_day: str | None = None   # for example "Monday"; None = alerts only
    scan_delay_seconds: float = 1.0
    scan_max_age_hours: float = 20
    scan_keep_days: int = 21

    @property
    def dates(self) -> list[date]:
        n = (self.latest_return - self.earliest_departure).days
        return [self.earliest_departure + timedelta(days=i) for i in range(n + 1)]

    @property
    def homes(self) -> set[str]:
        return {h for t in self.travelers for h in t.home}

    @property
    def destinations(self) -> set[str]:
        stop = set(self.group_stop.airports) if self.group_stop else set()
        return set(self.base_airports) | stop


def _ground(d: dict) -> dict[str, Ground]:
    return {code.upper(): Ground(float(v["hours"]), int(v["cost"])) for code, v in d.items()}


def load_trip(path: str | Path) -> Trip:
    raw = yaml.safe_load(Path(path).read_text())
    base = raw["base"]
    gs = raw.get("group_stop")
    group_stop = None
    if gs:
        shapes = tuple(gs.get("shapes", ["stop_first", "stop_last"]))
        bad = set(shapes) - {"stop_first", "stop_last"}
        if bad:
            raise ValueError(f"unknown group_stop shapes: {sorted(bad)}")
        t = gs.get("transfer_to_base", {"hours": 0, "cost": 0})
        group_stop = GroupStop(
            name=gs["name"],
            nights=tuple(gs["nights"]),
            shapes=shapes,
            airports=_ground(gs["airports"]),
            transfer_to_base=Ground(float(t["hours"]), int(t["cost"])),
        )
    travelers = tuple(
        Traveler(
            name=t["name"],
            home=tuple(h.upper() for h in t["home"]),
            trip_days=tuple(t["trip_days"]),
        )
        for t in raw["travelers"]
    )
    scan = raw.get("scan", {})
    trip = Trip(
        name=raw["name"],
        earliest_departure=raw["window"]["earliest_departure"],
        latest_return=raw["window"]["latest_return"],
        base_name=base["name"],
        base_min_nights=int(base.get("min_nights", 0)),
        base_airports=_ground(base["airports"]),
        group_stop=group_stop,
        travelers=travelers,
        limits=Limits(**raw.get("limits", {})),
        odd_hours=OddHours(**raw.get("odd_hours", {})),
        alerts=Alerts(**raw.get("alerts", {})),
        bag_warning_airlines=tuple(raw.get("bag_warning_airlines", [])),
        weekly_summary_day=(raw.get("notify") or {}).get("weekly_summary_day"),
        scan_delay_seconds=float(scan.get("delay_seconds", 1.0)),
        scan_max_age_hours=float(scan.get("max_age_hours", 20)),
        scan_keep_days=int(scan.get("keep_days", 21)),
    )
    if trip.latest_return <= trip.earliest_departure:
        raise ValueError("window.latest_return must be after window.earliest_departure")
    return trip
