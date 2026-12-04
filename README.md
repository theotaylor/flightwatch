# flightwatch

A free, reusable flight-price watcher for group trips. It reads Google Flights,
keeps a price history, and (later) emails a recap only when better options appear.

Status: **Phase 1 — data source.** The scanner, trip config, history and email are next.

## Data source

`HtmlSource` makes one page request (~1 s) via
[fast-flights](https://github.com/AWeirdDev/fast-flights) and parses both result
lists embedded in the page (fast-flights itself reads only one). In a live check
against a headless browser that read the full result list, it found the same
cheapest option in 9 of 9 searches.

Search by **airport code**. A city can have several airports — for Mexico City,
search both `MEX` and `NLU` (Felipe Ángeles), where some low-cost carriers land.

## Setup

```sh
uv sync
uv run pytest
```

## Note

This reads Google Flights automatically, which Google's terms do not allow.
It is for low-volume personal use; Google can block or change it at any time.
