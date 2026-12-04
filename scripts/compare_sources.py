"""Phase 1 check: compare the fast HTML source with the full browser source.

Usage: uv run python scripts/compare_sources.py
"""

import time

from flightwatch.sources import BrowserSource, HtmlSource, Search, SourceError

SEARCHES = [
    Search("BOS", "MEX", "2027-01-15"),
    Search("BOS", "NLU", "2027-01-15"),
    Search("MEX", "BOS", "2027-01-25"),
    Search("NLU", "BOS", "2027-01-25"),
    Search("BOS", "QRO", "2027-01-20"),
    Search("QRO", "BOS", "2027-01-28"),
    Search("BOS", "BJX", "2027-01-20"),
    Search("BOS", "MEX", "2027-01-17", "2027-01-31"),
]


def run(source, s: Search):
    t0 = time.time()
    try:
        res = source.search(s)
        return res, time.time() - t0, None
    except SourceError as e:
        return [], time.time() - t0, str(e)


def main() -> None:
    html = HtmlSource()
    with BrowserSource() as browser:
        for s in SEARCHES:
            print(f"\n== {s.label()}  {s.url()}")
            for src in (html, browser):
                res, secs, err = run(src, s)
                if err:
                    print(f"  {src.name:7} {secs:5.1f}s ERROR {err}")
                    continue
                print(f"  {src.name:7} {secs:5.1f}s {len(res):3} options, cheapest:")
                for it in res[:3]:
                    print(f"           {it.summary()}")
            time.sleep(1)


if __name__ == "__main__":
    main()
