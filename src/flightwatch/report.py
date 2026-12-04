"""Plain-text report of the best group plans."""

from __future__ import annotations

from .config import Trip
from .planner import Choice, GroupPlan

SHAPE_LABEL = {"stop_first": "{stop} first", "stop_last": "{stop} last", None: "no group stop"}


def _hm(minutes: float) -> str:
    h, m = divmod(round(minutes), 60)
    return f"{h}h{m:02}"


def _leg(c: Choice, trip: Trip) -> str:
    it = c.itinerary
    route = " > ".join([it.origin] + [s.to_airport for s in it.segments])
    flags = []
    if c.note:
        flags.append(c.note)
    if c.hotel:
        flags.append(f"+${c.hotel} hotel night (odd hours + long transfer)")
    if any(a in trip.bag_warning_airlines for a in it.airlines):
        flags.append("personal item only?")
    tail = f" [{'; '.join(flags)}]" if flags else ""
    return (
        f"{c.date:%a %b %d}  ${it.price:<4} {'/'.join(it.airlines):24.24} {route:22} "
        f"{it.departure:%H:%M}->{it.arrival:%H:%M}{'+1' if it.arrival.date() > it.departure.date() else '  '} "
        f"{_hm(it.total_min):>6} | ground {c.airport} ${c.ground.cost} {c.ground.hours:g}h{tail}"
    )


def render(trip: Trip, plans: list[GroupPlan]) -> str:
    stop = trip.group_stop.name if trip.group_stop else ""
    lines = [f"# {trip.name}", ""]
    if not plans:
        lines.append("No feasible plan with the current data and limits.")
        return "\n".join(lines)
    for n, p in enumerate(plans, 1):
        head = SHAPE_LABEL[p.shape].format(stop=stop)
        if p.stop_start:
            head += f": {stop} {p.stop_start:%b %d} -> {p.stop_end:%b %d} ({p.stop_nights} nights)"
        lines.append(f"## Plan {n} — ${p.cost} total for {len(p.travelers)} — {head}")
        for t in p.travelers:
            lines.append(f"  {t.traveler}: ${t.cost} ({t.days} days)")
            lines.append(f"    out  {_leg(t.out, trip)}")
            lines.append(f"    back {_leg(t.ret, trip)}")
        lines.append("")
    return "\n".join(lines)
