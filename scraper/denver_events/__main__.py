"""CLI:  python -m denver_events scrape [--days 30] [--only do303,dpl] [--db data/events.db]"""
import argparse
import os
import sys

from .pipeline import run
from .sources import CITIES


def main(argv=None):
    p = argparse.ArgumentParser(prog="denver_events")
    sub = p.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scrape", help="scrape all sources into SQLite")
    sc.add_argument("--city", default="denver", choices=sorted(CITIES))
    sc.add_argument("--days", type=int, default=60)
    sc.add_argument("--only", default="", help="comma-separated source keys")
    sc.add_argument("--db", default=os.environ.get("EVENTS_DB", "data/events.db"))
    sc.add_argument("--workers", type=int, default=12)
    sub.add_parser("sources", help="list configured sources")
    a = p.parse_args(argv)
    if a.cmd == "sources":
        for s in CITIES["denver"]:
            print(f"{s.key:16} {s.kind:11} {s.platform:30} {s.homepage}")
        return 0
    only = [x.strip() for x in a.only.split(",") if x.strip()] or None
    print(f"Scraping {a.city}: {len(CITIES[a.city]) if not only else len(only)} sources, {a.days} days -> {a.db}")
    summary = run(a.city, a.db, a.days, only, a.workers)
    if summary["sources_failed"]:
        print(f"WARNING: sources failed or returned nothing: {', '.join(summary['sources_failed'])}", file=sys.stderr)
    # non-zero exit so cron/CI notices when several sources break at once
    return 1 if len(summary["sources_failed"]) >= 3 or not summary["sources_live"] else 0


if __name__ == "__main__":
    sys.exit(main())
