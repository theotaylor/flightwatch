"""SQLite price history. Every search is kept, so prices can be compared over time."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from .models import Itinerary, Segment

SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    id          INTEGER PRIMARY KEY,
    origin      TEXT NOT NULL,
    destination TEXT NOT NULL,
    depart      TEXT NOT NULL,           -- YYYY-MM-DD
    fetched_at  TEXT NOT NULL,           -- UTC ISO timestamp
    status      TEXT NOT NULL,           -- ok | error
    error       TEXT
);
CREATE INDEX IF NOT EXISTS searches_route ON searches (origin, destination, depart, fetched_at);
CREATE TABLE IF NOT EXISTS itineraries (
    search_id   INTEGER NOT NULL REFERENCES searches(id),
    price       INTEGER NOT NULL,
    airlines    TEXT NOT NULL,           -- JSON list
    segments    TEXT NOT NULL,           -- JSON list
    total_min   INTEGER NOT NULL,
    stops       INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS itineraries_search ON itineraries (search_id);
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _seg_to_json(s: Segment) -> dict:
    return {
        "from": s.from_airport, "to": s.to_airport,
        "dep": s.departure.isoformat(), "arr": s.arrival.isoformat(),
        "dur": s.duration_min, "airline": s.airline, "flight": s.flight_number,
    }


def _seg_from_json(d: dict) -> Segment:
    return Segment(
        d["from"], d["to"], datetime.fromisoformat(d["dep"]), datetime.fromisoformat(d["arr"]),
        d["dur"], d.get("airline", ""), d.get("flight", ""),
    )


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def save(self, origin: str, destination: str, depart: date, itineraries: list[Itinerary],
             error: str | None = None, fetched_at: datetime | None = None) -> None:
        with self.db:
            cur = self.db.execute(
                "INSERT INTO searches (origin, destination, depart, fetched_at, status, error) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (origin, destination, depart.isoformat(), (fetched_at or _now()).isoformat(),
                 "error" if error else "ok", error),
            )
            self.db.executemany(
                "INSERT INTO itineraries (search_id, price, airlines, segments, total_min, stops) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (cur.lastrowid, it.price, json.dumps(list(it.airlines)),
                     json.dumps([_seg_to_json(s) for s in it.segments]), it.total_min, it.stops)
                    for it in itineraries
                ],
            )

    def prune(self, keep_days: int, now: datetime | None = None) -> int:
        """Delete searches older than ``keep_days`` (and their itineraries). Returns rows removed."""
        cutoff = ((now or _now()) - timedelta(days=keep_days)).isoformat()
        with self.db:
            self.db.execute(
                "DELETE FROM itineraries WHERE search_id IN (SELECT id FROM searches WHERE fetched_at < ?)",
                (cutoff,),
            )
            removed = self.db.execute("DELETE FROM searches WHERE fetched_at < ?", (cutoff,)).rowcount
        self.db.execute("VACUUM")
        return removed

    def is_fresh(self, origin: str, destination: str, depart: date, max_age_hours: float) -> bool:
        """True if a successful search for this route and date is recent enough."""
        since = (_now() - timedelta(hours=max_age_hours)).isoformat()
        row = self.db.execute(
            "SELECT 1 FROM searches WHERE origin=? AND destination=? AND depart=? "
            "AND status='ok' AND fetched_at >= ? LIMIT 1",
            (origin, destination, depart.isoformat(), since),
        ).fetchone()
        return row is not None

    def latest(self, origin: str, destination: str, depart: date) -> list[Itinerary] | None:
        """Itineraries from the most recent successful search, or None if never searched."""
        row = self.db.execute(
            "SELECT id FROM searches WHERE origin=? AND destination=? AND depart=? AND status='ok' "
            "ORDER BY fetched_at DESC LIMIT 1",
            (origin, destination, depart.isoformat()),
        ).fetchone()
        if row is None:
            return None
        return self.itineraries(row[0])

    def itineraries(self, search_id: int) -> list[Itinerary]:
        rows = self.db.execute(
            "SELECT price, airlines, segments FROM itineraries WHERE search_id=? ORDER BY price",
            (search_id,),
        ).fetchall()
        return [
            Itinerary(price, tuple(json.loads(a)), tuple(_seg_from_json(s) for s in json.loads(segs)))
            for price, a, segs in rows
        ]
