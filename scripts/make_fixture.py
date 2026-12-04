"""Save a trimmed real Google Flights payload as a parser test fixture.

Usage: uv run python scripts/make_fixture.py QRO BOS 2027-01-28
"""

import json
import sys
from pathlib import Path

from fast_flights import fetch_flights_html

from flightwatch.parser import payload_from_html
from flightwatch.sources import Search

origin, dest, date = sys.argv[1:4]
payload = payload_from_html(fetch_flights_html(Search(origin, dest, date).query()))
# Keep only the result lists; replace everything else with None to keep the file small.
trimmed = [payload[i] if i in (2, 3) else None for i in range(len(payload))]
out = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / f"{origin}-{dest}-{date}.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(trimmed))
print(out, out.stat().st_size, "bytes")
