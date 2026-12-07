# flightwatch

A free, reusable flight-price watcher for group trips. It reads Google Flights,
keeps a price history, and finds the cheapest way for several travelers — each
with their own dates and home airport — to meet up.

[![CI](https://github.com/theotaylor/flightwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/theotaylor/flightwatch/actions/workflows/ci.yml)

## How it works

1. **Describe a trip** in a YAML file (`trips/mexico-2027.yaml` is an example):
   the date window, the base and the airports that serve it (with ground time and
   cost), an optional shared stop (for example, two nights in Mexico City at the
   start or the end), the travelers, and travel-time limits.
2. **`scan`** searches one-way flights for every home airport, destination airport
   and date, and stores every result in SQLite. Fresh results are skipped.
3. **`plan`** combines the stored flights into group plans. For each shape (shared
   stop first or last), stop start date and stop length, it picks the cheapest
   valid flights for each traveler (ticket + ground transfer), then ranks plans by
   group total.
4. **`check`** compares today's plans and fares with the last check and saves
   today's as the new reference. It reports a cheaper best plan (by `$25` or
   `5%`, whichever is larger), a new plan in the top 3, and any route/date that
   fell to a new low by at least `$40`. Thresholds are in the trip file.

One-way prices are searched once per route and date, and every traveler's plan is
built from the same table, so adding a traveler costs no extra searches.

```sh
uv sync
uv run flightwatch scan trips/mexico-2027.yaml --dry-run   # how many searches
uv run flightwatch scan trips/mexico-2027.yaml             # collect prices
uv run flightwatch plan trips/mexico-2027.yaml --top 5     # best group plans
uv run flightwatch check trips/mexico-2027.yaml            # what changed since last check
uv run pytest
```

## Email recap

`check --email` sends an HTML email (with a plain-text copy) when there is an
alert, and a summary on the trip's `notify.weekly_summary_day` even without
changes. `check --html FILE` writes the same report to a file.

Credentials and recipients are environment variables, never in the trip file:

```sh
cp .env.example .env   # git ignores .env
# FLIGHTWATCH_SMTP_USER      Gmail address that sends
# FLIGHTWATCH_SMTP_PASSWORD  Gmail app password (https://myaccount.google.com/apppasswords)
# FLIGHTWATCH_EMAIL_TO       comma-separated recipients
uv run flightwatch check trips/mexico-2027.yaml --email
```

If the email fails, the check is not saved, so the same change is reported again
next time.

## Running it every day (GitHub Actions)

- **`ci.yml`** runs lint (ruff) and tests (pytest) on every push and pull request.
- **`daily.yml`** runs every morning (and on demand from the Actions tab). For each
  file in `trips/`, it scans prices, runs `check --email`, and saves an HTML report.
  The SQLite price history is kept between runs as a workflow artifact (30 days),
  restored from the last successful run, so the database never enters git history.

Add three repository secrets (Settings → Secrets and variables → Actions), or
from a filled-in `.env`:

```sh
gh secret set -f .env
```

To start a run now: `gh workflow run daily.yml`.

## Data source

`HtmlSource` makes one page request (~1 s) via
[fast-flights](https://github.com/AWeirdDev/fast-flights) and parses both result
lists embedded in the page (fast-flights itself reads only one). In a live check
against a headless browser that read the full result list, it found the same
cheapest option in 9 of 9 searches.

Search by **airport code**. A city can have several airports — for Mexico City,
search both `MEX` and `NLU` (Felipe Ángeles), where some low-cost carriers land.

## Limits

- One-way tickets only for now. A round trip on one airline is sometimes cheaper.
- Flight times are airport to airport; ground time is shown separately.

## Note

This reads Google Flights automatically, which Google's terms do not allow.
It is for low-volume personal use; Google can block or change it at any time.
