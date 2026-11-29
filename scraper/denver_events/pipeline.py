"""Run every source concurrently, normalize, dedupe, and persist to SQLite."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

from .adapters import aggregators, base, platforms, venues
from .http import Http
from .models import Event, Source
from .normalize import TZ, classify_categories, classify_price, clean_address, clean_title, merge_duplicates, now
from .sources import CITIES

ADAPTERS = {
    "jsonld": base.jsonld,
    "jsonld_pages": aggregators.jsonld_pages,
    "do303": aggregators.do303,
    "eventbrite": aggregators.eventbrite,
    "meetup": aggregators.meetup,
    "westword": aggregators.westword,
    "tribe": platforms.tribe,
    "squarespace": platforms.squarespace,
    "rhp": platforms.rhp,
    "libcal": platforms.libcal,
    "nhl": platforms.nhl,
    "mlb": platforms.mlb,
    "redrocks": venues.redrocks,
    "denverzoo": venues.denverzoo,
    "dcpa": venues.dcpa,
    "butterfly": venues.butterfly,
    "swallowhill": venues.swallowhill,
    "clyffordstill": venues.clyffordstill,
    "improv": venues.improv,
}

# venue-owned sources are more authoritative than aggregators when merging duplicates
PRIORITY = {"aggregator": 0, "library": 3, "university": 2, "sports": 4, "venue": 3}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY, source TEXT, source_id TEXT, title TEXT, start TEXT, end TEXT, day TEXT, all_day INT,
  url TEXT, description TEXT, image TEXT, venue TEXT, address TEXT, neighborhood TEXT, lat REAL, lng REAL,
  price_min REAL, price_max REAL, price_text TEXT, price_type TEXT, price_inferred INT, ticket_url TEXT,
  categories TEXT, tags TEXT, age_restriction TEXT, also_on TEXT, ongoing INT, run_id INT
);
CREATE INDEX IF NOT EXISTS ix_events_day ON events(day);
CREATE INDEX IF NOT EXISTS ix_events_price ON events(price_type);
CREATE TABLE IF NOT EXISTS sources (
  key TEXT PRIMARY KEY, name TEXT, homepage TEXT, platform TEXT, kind TEXT, seasonal INT,
  status TEXT, raw_count INT, kept_count INT, free_count INT, paid_count INT, unknown_count INT,
  duration_s REAL, error TEXT, warnings TEXT, last_run TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, city TEXT, raw_total INT,
  deduped_total INT, sources_ok INT, sources_total INT, http_requests INT, window_start TEXT, window_end TEXT
);
"""


def run_source(src: Source, http: Http, start: datetime, end: datetime) -> dict:
    ctx = base.Ctx(http=http, start=start, end=end)
    t0 = time.time()
    events: list[Event] = []
    error = ""
    try:
        excl = re.compile(src.config["exclude"], re.I) if src.config.get("exclude") else None
        for ev in ADAPTERS[src.adapter](ctx, src):
            ev.title = clean_title(ev.title)
            if not ev.title or (excl and excl.search(ev.title)):
                continue
            if re.search(r"\b(cancel+ed|postponed)\b", ev.title, re.I):
                continue
            if not base.within(ctx, ev):
                continue
            if not ev.venue:
                ev.venue = src.default_venue
            ev.address = clean_address(ev.address or src.default_address)
            classify_price(ev, src)
            classify_categories(ev, src)
            ev.compute_id()
            events.append(ev)
    except Exception as e:  # noqa: BLE001 - one bad source must not sink the run
        error = f"{type(e).__name__}: {e}"
        ctx.warn(traceback.format_exc(limit=3))
    # within-source dedupe (same id)
    uniq = {ev.id: ev for ev in events}
    return {"source": src, "events": list(uniq.values()), "error": error, "warnings": ctx.log[-8:],
            "duration": round(time.time() - t0, 2), "stats": ctx.stats}


def run(city: str = "denver", db_path: str = "data/events.db", days: int = 60, only: list[str] | None = None,
        workers: int = 12, verbose: bool = True) -> dict:
    sources = [s for s in CITIES[city] if not only or s.key in only]
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=days)
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    http = Http(cache_path=os.path.join(os.path.dirname(db_path) or ".", "http_cache.db"))
    started = now()
    results = []
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(run_source, s, http, start, end): s for s in sources}
        for f in as_completed(futs):
            r = f.result()
            results.append(r)
            if verbose:
                s = r["source"]
                flag = "ERR " if r["error"] else ("ok  " if r["events"] else "EMPTY")
                print(f"  [{flag}] {s.key:16} {len(r['events']):5d} events  {r['duration']:6.1f}s  {r['error'][:90]}",
                      flush=True)

    all_events = [ev for r in results for ev in r["events"]]
    kind = {s.key: s.kind for s in sources}
    merged = merge_duplicates(all_events, {k: PRIORITY.get(v, 1) for k, v in kind.items()})
    kept_by_source: dict[str, list[Event]] = {}
    for ev in merged:
        kept_by_source.setdefault(ev.source, []).append(ev)

    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    cur = con.execute(
        "INSERT INTO runs (started, city, window_start, window_end) VALUES (?,?,?,?)",
        (started.isoformat(), city, start.isoformat(), end.isoformat()))
    run_id = cur.lastrowid
    if only:
        con.execute(f"DELETE FROM events WHERE source IN ({','.join('?' * len(only))})", only)
    else:
        con.execute("DELETE FROM events")
    rows = []
    for ev in merged:
        span = (ev.end - ev.start) if ev.end else timedelta(0)
        ongoing = span > timedelta(days=1) or "recurring" in ev.tags or "run" in ev.tags
        rows.append((ev.id, ev.source, ev.source_id, ev.title, ev.start.isoformat(),
                     ev.end.isoformat() if ev.end else None, ev.start.date().isoformat(), int(ev.all_day), ev.url,
                     ev.description, ev.image, ev.venue, ev.address, ev.neighborhood, ev.lat, ev.lng, ev.price_min,
                     ev.price_max, ev.price_text, ev.price_type, int(ev.price_inferred), ev.ticket_url,
                     json.dumps(ev.categories), json.dumps(ev.tags), ev.age_restriction, json.dumps(ev.also_on),
                     int(ongoing), run_id))
    con.executemany(f"INSERT OR REPLACE INTO events VALUES ({','.join('?' * 28)})", rows)
    ok = 0
    for r in results:
        s = r["source"]
        kept = kept_by_source.get(s.key, [])
        if not r["error"] and (r["events"] or s.seasonal):
            ok += 1
        status = "error" if r["error"] else ("ok" if r["events"] else ("seasonal" if s.seasonal else "empty"))
        con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            s.key, s.name, s.homepage, s.platform, s.kind, int(s.seasonal), status, len(r["events"]), len(kept),
            sum(e.price_type == "free" for e in r["events"]), sum(e.price_type == "paid" for e in r["events"]),
            sum(e.price_type == "unknown" for e in r["events"]), r["duration"], r["error"],
            json.dumps(r["warnings"]), now().isoformat()))
    con.execute("UPDATE runs SET finished=?, raw_total=?, deduped_total=?, sources_ok=?, sources_total=?, "
                "http_requests=? WHERE id=?", (now().isoformat(), len(all_events), len(merged), ok, len(sources),
                                               http.requests_made, run_id))
    con.commit()
    con.close()
    summary = {"raw": len(all_events), "deduped": len(merged), "sources_ok": ok, "sources_total": len(sources),
               "requests": http.requests_made, "seconds": round((now() - started).total_seconds(), 1)}
    if verbose:
        print(f"\n{summary}")
    return summary
