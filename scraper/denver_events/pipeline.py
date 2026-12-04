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

from .adapters import aggregators, base, conventions, platforms, venues, underground
from .http import Http
from .models import Event, Source
from .geo import enrich_neighborhoods, in_metro
from .normalize import TZ, absorb_into_ongoing, classify_categories, classify_price, clean_address, clean_title, merge_duplicates, now
from .sources import CITIES

ADAPTERS = {
    "jsonld": base.jsonld,
    "jsonld_pages": aggregators.jsonld_pages,
    "do303": aggregators.do303,
    "eventbrite": aggregators.eventbrite,
    "westword": aggregators.westword,
    "tribe": platforms.tribe,
    "squarespace": platforms.squarespace,
    "rhp": platforms.rhp,
    "libcal": platforms.libcal,
    "bibliocommons": platforms.bibliocommons,
    "nhl": platforms.nhl,
    "mlb": platforms.mlb,
    "convention_center": conventions.convention_center,
    "milehicon": conventions.milehicon,
    "nandesukan": conventions.nandesukan,
    "nineteenhz": underground.nineteenhz,
    "pdga": underground.pdga,
    "meetup_groups": underground.meetup_groups,
    "nightly_tours": underground.nightly_tours,
    "rino": underground.rino,
    "weekly_tours": underground.weekly_tours,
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


# Listings that are not events people can attend.
JUNK = re.compile(
    r"\b(gift cards?|for rent|for lease|space available|book your (holiday )?party|private (event|party)|"
    r"punch card|cyber monday|black friday sale|sale ends|last day to \w+|self-register|waitlist|"
    r"full-semester classes|census date|"
    r"(add|drop) deadline|tuition (due|deadline)|registration (opens|closes|deadline)|financial aid deadline|"
    r"faculty (and|&) staff|staff only|employees only|closed for (the )?holidays?|office closed|campus closed|"
    r"no classes|classes (begin|end|resume)|grades (due|available)|grade available|holiday hours|"
    r"management holiday party|(payment|application|waiver|appeal|withdrawal|enrollment|registration|petition|filing|submission) deadline|tuition payment|\d+% off|"
    r"birthday (brunch )?deal|membership$|we create real estate investors|real estate investing (seminar|class)|"
    r"(staff|faculty)\s*(/|and|&)\s*(staff|faculty)|for (department )?(staff|faculty)|financial aid (disbursement|refund)|"
    r"disbursement begins|executive board meeting|board of (directors|trustees) meeting|commission update|ce credits?|"
    r"continuing education credits?|banner (schedule|training)|museum closure|(museum|library|branch|park) closed|"
    r"\bclosure\b|closed (for|on|to the public)|early closure|reduced hours|colorado gives day|giving tuesday|"
    r"donation drive|donate (now|today|anytime))\b",
    re.I)
ONLINE = re.compile(r"^(online|zoom|virtual|livestream|webinar|online event|google meet|microsoft teams)\b|"
                    r"\b(online|virtual|zoom) (only|event|webinar|class|session)\b|\bwebinar\b", re.I)


def is_ongoing(ev: Event) -> bool:
    span = (ev.end - ev.start) if ev.end else timedelta(0)
    return span > timedelta(days=1) or ("run" in ev.tags and span > timedelta(hours=12))


def _title_date_fix(ev: Event) -> None:
    from .normalize import MONTHS
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", ev.title, re.I) \
        or re.search(r"\b(\d{1,2})/(\d{1,2})\b(?!/)", ev.title)
    if not m:
        return
    try:
        mon = MONTHS[m.group(1)[:3].lower()] if not m.group(1).isdigit() else int(m.group(1))
        day = int(m.group(2))
        td = ev.start.replace(month=mon, day=day)
    except (ValueError, KeyError):
        return
    if abs((td.date() - ev.start.date()).days) == 1:
        shift = td - ev.start
        ev.start = td
        if ev.end:
            ev.end = ev.end + shift


_DAYNAMES = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _weekly_occurrences(ev: Event, window_end: datetime, window_start: datetime | None = None) -> list:
    """'MindFree Friday', Dec 4 – Feb 12, 7 pm: a weekly series, not a ten-week run. One event per week."""
    import copy
    if not ev.end or ev.all_day or ev.end - ev.start <= timedelta(days=6):
        return [ev]
    span = ev.end - ev.start
    if ev.start.weekday() != ev.end.weekday() or span.days % 7 or span.seconds:
        return [ev]
    wd = _DAYNAMES[ev.start.weekday()]
    text = f"{ev.title} {ev.description}"
    if not (re.search(rf"\b{wd}s?\b", ev.title, re.I) or
            re.search(rf"\b(every|each)\s+{wd}\b|\bweekly\b|\bevery week\b", text, re.I)):
        return [ev]
    out, d = [], ev.start
    while d <= ev.end and d <= window_end:
        o = copy.copy(ev)
        o.tags = list(ev.tags) + (["recurring"] if "recurring" not in ev.tags else [])
        o.start, o.end = d, None
        o.source_id = f"{ev.source_id or ev.url}#{d.date().isoformat()}"
        out.append(o)
        d += timedelta(days=7)
    if window_start is not None:
        out = [o for o in out if o.start.date() >= window_start.date()] or out[-1:]
    return out or [ev]


def _row_to_event(r: sqlite3.Row) -> Event:
    from .normalize import parse_dt
    ev = Event(source=r["source"], title=r["title"], start=parse_dt(r["start"]), url=r["url"],
               end=parse_dt(r["end"]), all_day=bool(r["all_day"]), description=r["description"], image=r["image"],
               venue=r["venue"], address=r["address"], neighborhood=r["neighborhood"], lat=r["lat"], lng=r["lng"],
               price_min=r["price_min"], price_max=r["price_max"], price_text=r["price_text"],
               is_free=True if r["price_type"] == "free" else False if r["price_type"] == "paid" else None,
               ticket_url=r["ticket_url"], categories=json.loads(r["categories"]), tags=json.loads(r["tags"]),
               source_id=r["source_id"], age_restriction=r["age_restriction"], price_inferred=bool(r["price_inferred"]))
    ev.id, ev.price_type = r["id"], r["price_type"]
    ev.also_on = json.loads(r["also_on"] or "[]") if "also_on" in r.keys() else []
    return ev


def _previous_events(db_path: str, source: str, today: str) -> list[Event]:
    """Rows from the last good run for a source, so one bad run doesn't wipe it from the calendar."""
    if not os.path.exists(db_path):
        return []
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM events WHERE source = ? AND COALESCE(substr(end,1,10), day) >= ?",
                           (source, today)).fetchall()
        return [_row_to_event(r) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        con.close()


def run_source(src: Source, http: Http, start: datetime, end: datetime) -> dict:
    if src.config.get("horizon_days"):      # long-lead sources (conventions) look further ahead
        end = max(end, start + timedelta(days=src.config["horizon_days"]))
    if src.config.get("host_delay"):         # sites that rate-limit (Meetup) get a gentler pace than the default
        from urllib.parse import urlparse
        host = urlparse(src.homepage).netloc
        http._host_delay[host] = max(http._host_delay.get(host, 0), src.config["host_delay"])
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
            if src.config.get("require_address") and not (ev.address or "").strip() and ev.lat is None:
                continue   # region-wide calendars: an event with no stated place can't be shown to be in Denver
            if re.search(r"\b(cancel+ed|postponed)\b", ev.title, re.I) or JUNK.search(ev.title):
                ctx.stats["junk"] = ctx.stats.get("junk", 0) + 1
                continue
            if not base.within(ctx, ev):
                continue
            if re.search(r"\b(?:held|meets?|meeting|hosted|takes place|join us)\b[^.]{0,40}\b(?:via|on|over) zoom\b|"
                         r"\bonline only\b|\bvirtual only\b", ev.description or "", re.I) \
                    and not re.search(r"\bin[- ]person\b|\bhybrid\b", ev.description or "", re.I):
                ctx.stats["online"] = ctx.stats.get("online", 0) + 1
                continue
            if ONLINE.search(ev.venue or "") or ONLINE.search(ev.title) or \
                    re.search(r"\b(online|via zoom|zoom meeting|virtual(ly)?|livestream)\b", ev.address or "", re.I):
                ctx.stats["online"] = ctx.stats.get("online", 0) + 1
                continue
            ev.venue = re.sub(r"^hosted by\s+", "", ev.venue or "", flags=re.I).strip()
            if re.match(r"^\d{2,6}\s+(?:[NSEW]\.?\s+|north |south |east |west )?[\w.']+", ev.venue, re.I) and (
                    re.search(r"\b(st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|pkwy|parkway|way|pl|place|ct|"
                              r"court|ln|lane|cir|circle|hwy|highway|broadway|colfax|suite|ste|unit|#)\b", ev.venue, re.I)
                    or re.match(r"^\d+\s+[NSEW]\.?\s", ev.venue)) \
                    and not re.search(r"\b(brewing|brewery|club|bar|center|centre|theat(er|re)|lounge|grill|cafe|"
                                      r"church|hall|studio|gallery|tavern|kitchen|market|hotel|arena|stadium)\b", ev.venue, re.I):
                ev.address, ev.venue = ev.address or ev.venue, ""    # a street address isn't a venue name
            if not ev.venue and not (src.config.get("no_default_venue_if") and
                                     re.search(src.config["no_default_venue_if"], ev.title, re.I)):
                ev.venue = src.default_venue
            if not ev.url:
                ev.url = src.homepage   # always give people somewhere to click
            if ev.image and not ev.image.startswith(("http://", "https://")):
                from urllib.parse import urljoin
                ev.image = urljoin(ev.url or src.homepage, ev.image) if not ev.image.startswith("data:") else ""
            if re.fullmatch(r"\s*-?\d+\.\d+\s*,\s*-?\d+\.\d+\s*", ev.address or ""):
                ev.address = ""           # raw coordinates are not an address
            from .normalize import canonical_venue as _cv
            _generic_words = {"denver", "colorado", "center", "centre", "campus", "theatre", "theater", "music", "hall"}
            _src_tokens = {w for w in re.findall(r"[a-z]{4,}", f"{src.name} {src.default_venue}".lower())} - _generic_words
            own_venue = not ev.venue or ev.venue == src.default_venue \
                or bool(_src_tokens & set(re.findall(r"[a-z]{4,}", _cv(ev.venue)))) \
                or (ev.venue.lower() in src.name.lower())
            ev.address = clean_address(ev.address or (src.default_address if ev.venue and own_venue else ""))
            # "Doors: 7PM Show: 8PM" in the description while we show 7 pm: use the show time
            ds = re.search(r"doors?\s*(?:open)?\s*(?:at|@)?\s*:?\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?).{0,40}?"
                           r"(?:show|music|performance|concert)\s*(?:starts?|begins?)?\s*(?:at|@)?\s*:?\s*"
                           r"(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)", ev.description or "", re.I | re.S)
            if ds and not ev.all_day:
                from .normalize import parse_time as _pt
                d_t, s_t = _pt(ds.group(1)), _pt(ds.group(2))
                if d_t and s_t and (ev.start.hour, ev.start.minute) == (d_t.hour, d_t.minute) and s_t > d_t:
                    ev.start = ev.start.replace(hour=s_t.hour, minute=s_t.minute)
                    if "doors" in ev.tags:
                        ev.tags.remove("doors")
            if ev.end is None and not ev.all_day and "no_end" not in ev.tags:
                rg = re.search(r"(\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\.?)\s*(?:–|—|-|to)\s*"
                               r"(\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\.?|midnight)", ev.description or "", re.I)
                if rg:
                    from .normalize import parse_time as _pt2
                    rt0 = _pt2(rg.group(1).replace(" ", ""))
                    if rt0 and (rt0.hour, rt0.minute) == (ev.start.hour, ev.start.minute):
                        if rg.group(2).lower() == "midnight":
                            ev.end = ev.start.replace(hour=23, minute=59)
                        else:
                            rt1 = _pt2(rg.group(2).replace(" ", ""))
                            if rt1 and (rt1.hour, rt1.minute) > (rt0.hour, rt0.minute):
                                ev.end = ev.start.replace(hour=rt1.hour, minute=rt1.minute)
            if ev.end and ev.end <= ev.start:
                ev.end = None                  # e.g. a date-only end ("…T00:00") on the start day
            # "00:00" with no real end time is a placeholder for "time not given"
            if not ev.all_day and (ev.start.hour, ev.start.minute) == (0, 0) and \
                    (ev.end is None or (ev.end.hour, ev.end.minute) in ((0, 0), (23, 59))):
                ev.all_day = True
            _title_date_fix(ev)
            if "run" in ev.tags and src.key == "dcpa" and ev.end and ev.end - ev.start > timedelta(days=1):
                ev.all_day = True      # matinees and evenings: no single daily time is right
            if re.fullmatch(r"\s*(denver|aurora|lakewood|englewood|littleton|arvada|westminster|golden|centennial)"
                            r"(,?\s*(co|colorado))?(,?\s*(us|usa|united states))?\s*", ev.venue or "", re.I):
                ev.venue = ""
            if re.fullmatch(r"\s*(tba|tbd|tba location|location tba|secret location|undisclosed( location)?|"
                            r"location (to be )?announced( later)?|announced (soon|later))\s*", ev.venue or "", re.I):
                ev.venue = ""      # 19hz's secret-location raves: not a shared venue to merge or map on
            ev.venue = re.sub(r",\s*denver(,?\s*co(lorado)?)?\s*$", "", ev.venue or "", flags=re.I)   # "Tracks, Denver"
            classify_price(ev, src)
            classify_categories(ev, src)
            for occ in _weekly_occurrences(ev, end, start):
                occ.compute_id()
                events.append(occ)
    except Exception as e:  # noqa: BLE001 - one bad source must not sink the run
        error = f"{type(e).__name__}: {e}"
        ctx.warn(traceback.format_exc(limit=3))
    # within-source dedupe (same id)
    uniq = {ev.id: ev for ev in events}
    # a link shared by several events is a schedule/home page, not the event's own page
    titles_per_url: dict[str, set] = {}
    for ev in uniq.values():
        titles_per_url.setdefault(ev.url, set()).add(ev.title.lower())
    for ev in uniq.values():   # recurring dates of one event share a link legitimately; different events don't
        ev.generic_url = len(titles_per_url[ev.url]) > 2 or ev.url.rstrip("/") == src.homepage.rstrip("/")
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

    # A source that errored (or unexpectedly returned nothing) keeps its previous rows, marked stale.
    today = start.date().isoformat()
    for r in results:
        s = r["source"]
        r["stale"] = False
        if r["error"] or (not r["events"] and not s.seasonal):
            prev = _previous_events(db_path, s.key, today)
            if prev:
                r["events"], r["stale"] = prev, True
                for ev in prev:
                    ev.also_on = []

    all_events = [ev for r in results for ev in r["events"]]
    raw_total = len(all_events)
    if only:
        # A partial run must still merge against what the other sources already hold, or re-scraping one
        # source duplicates every event it shares with them. Reload their saved rows and rebuild the table.
        for s in CITIES[city]:
            if s.key not in only:
                for ev in _previous_events(db_path, s.key, today):
                    # keep where else it was listed, minus the sources being re-scraped (they re-merge below)
                    ev.also_on = [a for a in ev.also_on if a.get("source") not in only]
                    all_events.append(ev)
    enrich_neighborhoods(all_events)            # learn venue coordinates first, then judge location
    out_of_area: dict[str, int] = {}
    kept_events = []
    for ev in all_events:
        if in_metro(ev):
            kept_events.append(ev)
        else:
            out_of_area[ev.source] = out_of_area.get(ev.source, 0) + 1
    kind = {s.key: s.kind for s in CITIES[city]}
    prio = {k: PRIORITY.get(v, 1) for k, v in kind.items()}
    from .normalize import drop_redundant_runs
    merged = drop_redundant_runs(absorb_into_ongoing(merge_duplicates(kept_events, prio), prio), prio)
    enrich_neighborhoods(merged)
    kept_by_source: dict[str, list[Event]] = {}
    for ev in merged:
        kept_by_source.setdefault(ev.source, []).append(ev)

    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    cur = con.execute(
        "INSERT INTO runs (started, city, window_start, window_end) VALUES (?,?,?,?)",
        (started.isoformat(), city, start.isoformat(), end.isoformat()))
    run_id = cur.lastrowid
    con.execute("DELETE FROM events")         # partial runs re-merged every source's rows above
    if not only:
        # forget sources that were removed from the registry
        keys = [x.key for x in sources]
        con.execute(f"DELETE FROM sources WHERE key NOT IN ({','.join('?' * len(keys))})", keys)
    rows = []
    for ev in merged:
        ongoing = is_ongoing(ev)
        rows.append((ev.id, ev.source, ev.source_id, ev.title, ev.start.isoformat(),
                     ev.end.isoformat() if ev.end else None, ev.start.date().isoformat(), int(ev.all_day), ev.url,
                     ev.description, ev.image, ev.venue, ev.address, ev.neighborhood, ev.lat, ev.lng, ev.price_min,
                     ev.price_max, ev.price_text, ev.price_type, int(ev.price_inferred), ev.ticket_url,
                     json.dumps(ev.categories), json.dumps(ev.tags), ev.age_restriction, json.dumps(ev.also_on),
                     int(ongoing), run_id))
    con.executemany(f"INSERT OR REPLACE INTO events VALUES ({','.join('?' * 28)})", rows)
    from .scenes import rebuild as rebuild_scenes
    rebuild_scenes(con)                      # subculture tags for the Scenes coverage report
    ok = 0
    failed = []
    for r in results:
        s = r["source"]
        kept = kept_by_source.get(s.key, [])
        if r["events"] and not r["error"] and out_of_area.get(s.key, 0) == len(r["events"]):
            # every listing was outside the metro: almost certainly a misconfigured source
            r["error"] = f"all {len(r['events'])} listings are outside the Denver metro — check the source configuration"
        if r["stale"]:
            status = "stale"
        elif r["error"]:
            status = "error"
        elif r["events"]:
            status = "ok"
        else:
            status = "seasonal" if s.seasonal else "empty"
        if status == "ok":
            ok += 1
        elif status != "seasonal":
            failed.append(s.key)
        warn = r["warnings"] + ([f"{out_of_area[s.key]} listings outside the Denver metro dropped"]
                                if out_of_area.get(s.key) else []) + \
            ([f"{r['stats']['junk']} non-event listings filtered"] if r["stats"].get("junk") else [])
        con.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            s.key, s.name, s.homepage, s.platform, s.kind, int(s.seasonal), status, len(r["events"]), len(kept),
            sum(e.price_type == "free" for e in r["events"]), sum(e.price_type == "paid" for e in r["events"]),
            sum(e.price_type == "unknown" for e in r["events"]), r["duration"], r["error"],
            json.dumps(warn), now().isoformat()))
    con.execute("UPDATE runs SET finished=?, raw_total=?, deduped_total=?, sources_ok=?, sources_total=?, "
                "http_requests=? WHERE id=?", (now().isoformat(), raw_total, len(merged), ok, len(sources),
                                               http.requests_made, run_id))
    con.commit()
    con.close()
    summary = {"raw": raw_total, "out_of_area": sum(out_of_area.values()), "deduped": len(merged),
               "sources_live": ok, "sources_seasonal": sum(r["source"].seasonal and not r["events"] for r in results),
               "sources_failed": failed, "sources_total": len(sources),
               "requests": http.requests_made, "seconds": round((now() - started).total_seconds(), 1)}
    if verbose:
        print(f"\n{summary}")
    return summary
