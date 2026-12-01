"""Whole-database consistency sweep: flag records whose labels contradict their own stored text.

Run: python tools/consistency.py [path/to/events.db]
Unlike a sampled audit, this checks every event, so whole classes of errors show up at once.
"""
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from denver_events.normalize import parse_time, price_evidence  # noqa: E402

DB = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[2] / "data" / "events.db")
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
rows = c.execute("SELECT * FROM events").fetchall()

TIME_RANGE = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)\s*(?:–|—|-|to)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)", re.I)
flags: dict[str, list] = {}


def flag(kind, r, detail=""):
    flags.setdefault(kind, []).append((r["id"], r["source"], r["title"][:60], detail[:90]))


for r in rows:
    desc = r["description"] or ""
    text = f"{r['title']}. {r['price_text']}. {desc}"
    evd = price_evidence(text)
    pt = r["price_type"]
    if pt == "unknown" and evd:
        flag("price unknown but text states it", r, str(evd))
    if pt == "free" and evd and evd[0] == "paid" and evd[1] and min(evd[1]) > 0:
        flag("labelled free but text has a ticket price", r, str(evd))
    if pt == "paid" and evd and evd[0] in ("free",) and not r["price_min"]:
        flag("labelled paid but text says free", r, str(evd))
    if pt == "paid" and r["price_min"] is None and evd and evd[0] == "paid" and evd[1]:
        flag("paid without amount but text has one", r, str(evd))
    if r["all_day"] and not r["ongoing"]:
        m = TIME_RANGE.search(desc)
        if m:
            flag("'time not listed' but description has a time range", r, m.group(0))
    if r["end"] and r["end"] < r["start"]:
        flag("end before start", r, f"{r['start']} > {r['end']}")
    tags = json.loads(r["tags"] or "[]")
    if "doors" in tags and re.search(r"\bshow\b\s*(?:at|:)?\s*\d", desc, re.I):
        flag("doors-only time but description has the show time", r)
    if r["venue"] and r["address"] and re.match(r"\d", r["venue"]):
        flag("venue looks like a street address", r, r["venue"])

print(f"{len(rows)} events checked\n")
for kind, items in sorted(flags.items(), key=lambda x: -len(x[1])):
    by_src = Counter(s for _, s, _, _ in items)
    print(f"{len(items):5d}  {kind}   ({', '.join(f'{k} {v}' for k, v in by_src.most_common(5))})")
    for it in items[:3]:
        print("          ", it)
