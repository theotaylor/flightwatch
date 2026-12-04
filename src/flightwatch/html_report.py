"""HTML report (email body and standalone file)."""

from __future__ import annotations

from datetime import date
from html import escape

from .config import Trip
from .planner import Choice, GroupPlan
from .sources import Search

CSS = """
body{font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1f2328;max-width:860px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:0 0 4px} h2{font-size:16px;margin:24px 0 6px}
.muted{color:#656d76;font-size:13px}
.alert{background:#fff8c5;border:1px solid #d4a72c;border-radius:6px;padding:8px 12px;margin:4px 0}
.note{background:#f6f8fa;border:1px solid #d0d7de;border-radius:6px;padding:8px 12px;margin:4px 0}
table{border-collapse:collapse;width:100%;font-size:13px;margin:4px 0 12px}
th,td{border-bottom:1px solid #d0d7de;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f6f8fa} .num{text-align:right;white-space:nowrap}
.tag{display:inline-block;background:#ddf4ff;border-radius:10px;padding:0 6px;font-size:11px;margin-left:4px}
.warn{background:#ffebe9}
a{color:#0969da}
"""


def _hm(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h}h{m:02}"


def _leg_cells(c: Choice, trip: Trip) -> str:
    it = c.itinerary
    route = " → ".join([it.origin] + [s.to_airport for s in it.segments])
    plus = "+1" if it.arrival.date() > it.departure.date() else ""
    tags = []
    if c.note:
        tags.append(f'<span class="tag">{escape(c.note)}</span>')
    if c.hotel:
        tags.append(f'<span class="tag warn">+${c.hotel} hotel night</span>')
    if any(a in trip.bag_warning_airlines for a in it.airlines):
        tags.append('<span class="tag warn">personal item only?</span>')
    link = Search(it.origin, it.destination, c.date.isoformat()).url()
    return (
        f"<td>{c.date:%a %b %d}</td>"
        f'<td><a href="{escape(link)}">{escape(route)}</a><br>'
        f'<span class="muted">{escape("/".join(it.airlines))} · '
        f"{it.departure:%H:%M}–{it.arrival:%H:%M}{plus} · {_hm(it.total_min)}</span>{''.join(tags)}</td>"
        f'<td class="num">${it.price}</td>'
        f'<td class="num">${c.ground.cost}<br><span class="muted">{c.ground.hours:g}h {escape(c.airport)}</span></td>'
    )


def _plan(n: int, p: GroupPlan, trip: Trip) -> str:
    stop = trip.group_stop.name if trip.group_stop else ""
    if p.shape:
        where = "first" if p.shape == "stop_first" else "last"
        head = f"{stop} {where}: {p.stop_start:%b %d} → {p.stop_end:%b %d} ({p.stop_nights} nights)"
    else:
        head = "Plan"
    rows = []
    for t in p.travelers:
        rows.append(
            f'<tr><td rowspan="2"><b>{escape(t.traveler)}</b><br>'
            f'<span class="muted">{t.days} days · ${t.cost}</span></td>'
            f"<td>out</td>{_leg_cells(t.out, trip)}</tr>"
            f"<tr><td>back</td>{_leg_cells(t.ret, trip)}</tr>"
        )
    return (
        f"<h2>Plan {n} — ${p.cost} for {len(p.travelers)} · {escape(head)}</h2>"
        "<table><tr><th>Traveler</th><th></th><th>Date</th><th>Flight</th>"
        '<th class="num">Ticket</th><th class="num">Ground</th></tr>'
        + "".join(rows) + "</table>"
    )


def render_html(trip: Trip, changes, plans: list[GroupPlan], today: date) -> str:
    alerts = [c for c in changes if c.severity == "alert"]
    notes = [c for c in changes if c.severity != "alert"]
    parts = [
        (f"<!doctype html><html><head><meta charset='utf-8'><title>{escape(trip.name)}</title>"
        f"<style>{CSS}</style></head><body>"),
        f"<h1>{escape(trip.name)}</h1>",
        (f'<div class="muted">Check of {today:%a %b %d, %Y}. Prices are one-way fares from Google '
        "Flights; totals include ground transfers. Prices change often — confirm before booking.</div>"),
        "<h2>What changed</h2>",
    ]
    if not changes:
        parts.append('<div class="note">No changes since the last check.</div>')
    parts += [f'<div class="alert">{escape(c.message)}</div>' for c in alerts]
    parts += [f'<div class="note">{escape(c.message)}</div>' for c in notes]
    if plans:
        parts += [_plan(i, p, trip) for i, p in enumerate(plans, 1)]
    else:
        parts.append("<p>No feasible plan with the current data and limits.</p>")
    parts.append("</body></html>")
    return "".join(parts)
