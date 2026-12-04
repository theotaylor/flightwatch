# flightwatch

A free, reusable flight-price watcher for group trips. It reads Google Flights,
keeps a price history, and (later) emails a recap only when better options appear.

Status: **Phase 1 — data source.** The scanner, trip config, history and email are next.

## Data sources

| Source | How | Speed | Use |
|---|---|---|---|
| `HtmlSource` | One page request via [fast-flights](https://github.com/AWeirdDev/fast-flights); parses both result lists embedded in the page | ~1 s | Wide scan |
| `BrowserSource` | Headless Chromium (Playwright) loads the page and reads the full result list | ~6 s | Spot checks of the cheapest dates |

Search by **airport code**. A city can have several airports — for Mexico City,
search both `MEX` and `NLU` (Felipe Ángeles), where some low-cost carriers land.

## Setup

```sh
uv sync
uv run playwright install chromium
uv run pytest
uv run python scripts/compare_sources.py   # live comparison of both sources
```

## Note

This reads Google Flights automatically, which Google's terms do not allow.
It is for low-volume personal use; Google can block or change it at any time.
