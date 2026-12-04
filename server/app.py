"""HTTP API + static frontend for the Denver events calendar."""
from __future__ import annotations

import json
import re
import os
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
DB = os.environ.get("EVENTS_DB", str(ROOT / "data" / "events.db"))
DIST = ROOT / "web" / "dist"
TZ = ZoneInfo("America/Denver")

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(_app):
    REFRESH.start()        # defined below; looked up when the app starts
    yield


app = FastAPI(title="Mile High Happenings API", version="1.0", lifespan=_lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def _security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src * data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; connect-src 'self' https://fonts.googleapis.com https://fonts.gstatic.com; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    return resp


def db() -> sqlite3.Connection:
    if not os.path.exists(DB):
        raise HTTPException(503, "No data yet – run the scraper first: python -m denver_events scrape")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


LIST_FIELDS = ("id, source, title, start, end, day, all_day, url, image, venue, address, neighborhood, lat, lng, "
               "price_min, price_max, price_text, price_type, price_inferred, ticket_url, categories, tags, "
               "age_restriction, also_on, ongoing, substr(description, 1, 160) AS description")


def _like(term: str) -> str:
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def row_to_event(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("categories", "tags", "also_on"):
        d[k] = json.loads(d[k] or "[]")
    d["all_day"] = bool(d["all_day"])
    d["ongoing"] = bool(d["ongoing"])
    d["price_inferred"] = bool(d["price_inferred"])
    d.pop("run_id", None)
    return d


TIME_RANGES = {"morning": [("05", "11")], "afternoon": [("12", "16")], "evening": [("17", "20")],
               "night": [("21", "23"), ("00", "04")]}


def _filters(price: str, category: list[str], source: list[str], q: str, neighborhood: str, venue: str,
             time_of_day: str = "", scene: list[str] = ()):
    where, args = [], []
    if scene:      # any of the selected subcultures
        where.append(f"id IN (SELECT id FROM event_scenes WHERE scene IN ({','.join('?' * len(scene))}))")
        args += list(scene)
    if price in ("free", "paid", "unknown"):
        where.append("price_type = ?")
        args.append(price)
    if category:   # any of the selected categories
        where.append("(" + " OR ".join("categories LIKE ?" for _ in category) + ")")
        args += [f'%"{c}"%' for c in category]
    if source:
        where.append(f"(source IN ({','.join('?' * len(source))}) OR " +
                     " OR ".join("also_on LIKE ?" for _ in source) + ")")
        args += source + [f'%"source": "{s}"%' for s in source]
    if q:
        for term in q.split()[:6]:
            where.append("(title LIKE ? ESCAPE '\\' OR venue LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\' "
                         "OR neighborhood LIKE ? ESCAPE '\\')")
            args += [_like(term)] * 4
    if neighborhood:
        where.append("neighborhood = ?")
        args.append(neighborhood)
    if venue:
        where.append("venue = ?")
        args.append(venue)
    if time_of_day in TIME_RANGES:
        rng = TIME_RANGES[time_of_day]
        where.append("(all_day = 0 AND (" + " OR ".join("substr(start,12,2) BETWEEN ? AND ?" for _ in rng) + "))")
        for a, b in rng:
            args += [a, b]
    return where, args


def _parse_day(s: Optional[str], default: date) -> date:
    if not s:
        return default
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(400, f"bad date: {s}")


@app.get("/api/events")
def events(
    start: Optional[str] = Query(None, alias="from"), end: Optional[str] = Query(None, alias="to"),
    price: str = "all", category: list[str] = Query(default=[]), source: list[str] = Query(default=[]),
    q: str = "", neighborhood: str = "", venue: str = "", time_of_day: str = "", scene: list[str] = Query(default=[]),
    sort: str = "time", limit: int = Query(5000, ge=1, le=10000), offset: int = Query(0, ge=0), ids: list[str] = Query(default=[]),
):
    if ids:   # refresh specific events (e.g. a viewer's saved list)
        with db() as con:
            rows = con.execute(f"SELECT {LIST_FIELDS} FROM events WHERE id IN ({','.join('?' * len(ids[:200]))})",
                               ids[:200]).fetchall()
        return {"total": len(rows), "events": [row_to_event(r) for r in rows]}
    today = datetime.now(TZ).date()
    d0 = _parse_day(start, today)
    d1 = _parse_day(end, d0)
    if d1 < d0:
        d1 = d0
    where, args = _filters(price, category, source, q, neighborhood, venue, time_of_day, scene)
    # single-day events in range, plus multi-day/ongoing events overlapping the range
    span = ("((ongoing = 0 AND day BETWEEN ? AND ?) OR "
            "(ongoing = 1 AND day <= ? AND COALESCE(substr(end,1,10), day) >= ?))")
    where.insert(0, span)
    args = [d0.isoformat(), d1.isoformat(), d1.isoformat(), d0.isoformat()] + args
    if d0 <= today <= d1:   # hide single events that already ended today
        cutoff = (datetime.now(TZ) - timedelta(hours=2)).isoformat()[:19]
        where.append("(ongoing = 1 OR all_day = 1 OR day != ? OR start >= ? OR COALESCE(end, '') >= ?)")
        args += [today.isoformat(), cutoff, cutoff]
    order = {"time": "start", "price": "price_type = 'free' DESC, COALESCE(price_min, 9999), start",
             "title": "title COLLATE NOCASE"}.get(sort, "start")
    w = " AND ".join(where)
    with db() as con:
        rows = con.execute(f"SELECT {LIST_FIELDS} FROM events WHERE {w} ORDER BY ongoing, {order} LIMIT ? OFFSET ?",
                           args + [limit, offset]).fetchall()
        t = con.execute(f"SELECT COUNT(*), SUM(ongoing = 1), SUM(ongoing = 0 AND price_type = 'free') "
                        f"FROM events WHERE {w}", args).fetchone()
    total, ongoing, free = t[0] or 0, t[1] or 0, t[2] or 0
    return {"total": total, "dated_total": total - ongoing, "ongoing_total": ongoing, "free_total": free,
            "from": d0.isoformat(), "to": d1.isoformat(), "truncated": total > offset + len(rows),
            "events": [row_to_event(r) for r in rows]}


@app.get("/api/days")
def days(start: Optional[str] = Query(None, alias="from"), end: Optional[str] = Query(None, alias="to"),
         price: str = "all", category: list[str] = Query(default=[]), source: list[str] = Query(default=[]),
         q: str = "", neighborhood: str = "", time_of_day: str = "", scene: list[str] = Query(default=[])):
    """Per-day counts (single-day events only) for the calendar heatmap."""
    today = datetime.now(TZ).date()
    d0 = _parse_day(start, today)
    d1 = _parse_day(end, d0 + timedelta(days=41))
    where, args = _filters(price, category, source, q, neighborhood, "", time_of_day, scene)
    where = ["ongoing = 0", "day BETWEEN ? AND ?"] + where
    args = [d0.isoformat(), d1.isoformat()] + args
    if d0 <= today:   # same "already ended" cutoff as /api/events so the strip matches the list
        cutoff = (datetime.now(TZ) - timedelta(hours=2)).isoformat()[:19]
        where.append("(all_day = 1 OR day != ? OR start >= ? OR COALESCE(end, '') >= ?)")
        args += [today.isoformat(), cutoff, cutoff]
    with db() as con:
        rows = con.execute(f"SELECT day, COUNT(*) n, SUM(price_type='free') free, SUM(price_type='paid') paid "
                           f"FROM events WHERE {' AND '.join(where)} GROUP BY day ORDER BY day", args).fetchall()
    return {"days": [dict(r) for r in rows]}


@app.get("/api/facets")
def facets():
    with db() as con:
        cats: dict[str, int] = {}
        for (c,) in con.execute("SELECT categories FROM events"):
            for x in json.loads(c or "[]"):
                cats[x] = cats.get(x, 0) + 1
        hoods = con.execute("SELECT neighborhood, COUNT(*) n FROM events WHERE neighborhood != '' "
                            "GROUP BY neighborhood ORDER BY n DESC").fetchall()
        prices = con.execute("SELECT price_type, COUNT(*) n FROM events GROUP BY price_type").fetchall()
        srcs = con.execute("SELECT key, name, kind, kept_count, status FROM sources ORDER BY name").fetchall()
        rng = con.execute("SELECT MIN(day), MAX(day) FROM events").fetchone()
    return {
        "categories": sorted(({"name": k, "count": v} for k, v in cats.items()), key=lambda x: -x["count"]),
        "neighborhoods": [dict(r) for r in hoods],
        "prices": {r["price_type"]: r["n"] for r in prices},
        "sources": [dict(r) for r in srcs],
        "sources_live": sum(1 for r in srcs if r["status"] in ("ok", "stale")),
        "range": {"min": rng[0], "max": rng[1]},
    }


import sys as _sys
_sys.path.insert(0, str(ROOT / "scraper"))
from denver_events.scenes import SCENES  # noqa: E402

SCENE_LABELS = {s.key: s.label for s in SCENES}


@app.get("/api/scenes")
def scenes():
    """Coverage report: every Denver subculture, how many upcoming events the sources reach for it, and the gaps."""
    today = datetime.now(TZ).date().isoformat()
    with db() as con:
        has = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'event_scenes'").fetchone()
        stats: dict[str, dict] = {}
        if has:
            for r in con.execute(
                    "SELECT es.scene, COUNT(*) n, MIN(CASE WHEN e.ongoing = 0 THEN e.day END) next_day, "
                    "COUNT(DISTINCT e.venue) venues, COUNT(DISTINCT e.source) sources "
                    "FROM event_scenes es JOIN events e USING (id) "
                    "WHERE e.day >= ? OR COALESCE(e.end, '') >= ? GROUP BY es.scene", (today, today)):
                stats[r["scene"]] = dict(r)
            samples: dict[str, list[str]] = {}
            for r in con.execute(
                    "SELECT es.scene, e.title FROM event_scenes es JOIN events e USING (id) "
                    "WHERE e.day >= ? OR COALESCE(e.end, '') >= ? ORDER BY e.ongoing, e.start", (today, today)):
                lst = samples.setdefault(r["scene"], [])
                if len(lst) < 3 and r["title"] not in lst:
                    lst.append(r["title"])
    out = []
    for sc in SCENES:
        st = stats.get(sc.key, {})
        n = st.get("n", 0)
        out.append({"key": sc.key, "label": sc.label, "group": sc.group, "count": n,
                    "next_day": st.get("next_day"), "venues": st.get("venues", 0), "sources": st.get("sources", 0),
                    "samples": samples.get(sc.key, []) if has else [],
                    "status": "gap" if n == 0 else "thin" if n < 5 else "covered"})
    return {"scenes": out, "tagged": bool(has),
            "summary": {k: sum(1 for x in out if x["status"] == k) for k in ("covered", "thin", "gap")}}


@app.get("/api/sources")
def sources():
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM sources ORDER BY kind, name")]
        run = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        total = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    for r in rows:
        r["warnings"] = json.loads(r["warnings"] or "[]")
    return {"sources": rows, "last_run": dict(run) if run else None, "events_total": total}


@app.get("/api/events/{event_id}")
def event(event_id: str):
    with db() as con:
        r = con.execute("SELECT * FROM events WHERE id = ?", (event_id.removesuffix(".ics"),)).fetchone()
    if not r:
        raise HTTPException(404, "event not found")
    ev = row_to_event(r)
    if event_id.endswith(".ics"):
        return Response(ics(ev), media_type="text/calendar",
                        headers={"Content-Disposition": f'attachment; filename="event-{ev["id"]}.ics"'})
    return ev


def _ics_escape(s: str) -> str:
    s = (s or "").replace("\r\n", "\n").replace("\r", "\n")
    s = "".join(ch for ch in s if ch == "\n" or ch == "\t" or ord(ch) >= 32)   # RFC 5545 TEXT: no control chars
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _safe_url(u: str) -> str:
    u = (u or "").strip()
    return u if re.match(r"^https?://[^\s]+$", u) else ""


def _fold(line: str) -> str:
    """RFC 5545: lines longer than 75 octets are folded with CRLF + space."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode())
            cur = b""
        cur += b
    out.append(cur.decode())
    return "\r\n ".join(out)


def _vevent(ev: dict, stamp: str) -> list[str]:
    st = datetime.fromisoformat(ev["start"])
    en = datetime.fromisoformat(ev["end"]) if ev["end"] else st + timedelta(hours=2)
    if ev["all_day"] or ev.get("ongoing"):
        end_day = min(en.date(), st.date() + timedelta(days=13)) if ev.get("ongoing") else st.date()
        dt = [f"DTSTART;VALUE=DATE:{st:%Y%m%d}", f"DTEND;VALUE=DATE:{(end_day + timedelta(days=1)):%Y%m%d}"]
    else:
        fmt = lambda d: d.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        dt = [f"DTSTART:{fmt(st)}", f"DTEND:{fmt(en)}"]
    loc = ", ".join(x for x in (ev["venue"], ev["address"]) if x)
    desc = (ev.get("description") or "")[:800]
    price = {"free": "Free", "paid": ev.get("price_text") or "Ticketed"}.get(ev.get("price_type"), "")
    return ["BEGIN:VEVENT", f"UID:{ev['id']}@milehighhappenings", f"DTSTAMP:{stamp}", *dt,
            f"SUMMARY:{_ics_escape(ev['title'])}", f"LOCATION:{_ics_escape(loc)}",
            f"DESCRIPTION:{_ics_escape((price + chr(10) if price else '') + desc + chr(10) + _safe_url(ev['url']))}",
            *([f"URL:{_safe_url(ev['url'])}"] if _safe_url(ev.get("url", "")) else []), "END:VEVENT"]


def ics_calendar(events: list[dict], name: str = "Mile High Happenings") -> str:
    stamp = datetime.now(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Mile High Happenings//EN", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{_ics_escape(name)}", "X-WR-TIMEZONE:America/Denver",
             "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H"]
    for ev in events:
        lines += _vevent(ev, stamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def ics(ev: dict) -> str:
    return ics_calendar([ev], ev["title"])


FEED_MAX = 1500


@app.get("/api/calendar.ics")
def calendar_feed(
    ids: list[str] = Query(default=[]), price: str = "all", category: list[str] = Query(default=[]),
    source: list[str] = Query(default=[]), q: str = "", neighborhood: str = "", time_of_day: str = "",
    scene: list[str] = Query(default=[]), days: int = Query(14, ge=1, le=60), name: str = "",
):
    """A subscribable calendar: either specific events (a viewer's saved list) or any filtered view.
    Calendar apps re-fetch the same URL, so the feed stays current as listings change."""
    with db() as con:
        if ids:
            rows = con.execute(f"SELECT * FROM events WHERE id IN ({','.join('?' * len(ids[:300]))}) ORDER BY start",
                               ids[:300]).fetchall()
            title = name or "My saved Denver events"
        else:
            today = datetime.now(TZ).date()
            where, args = _filters(price, category, source, q, neighborhood, "", time_of_day, scene)
            where = ["ongoing = 0", "day BETWEEN ? AND ?"] + where
            args = [today.isoformat(), (today + timedelta(days=days)).isoformat()] + args
            rows = con.execute(f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY start LIMIT {FEED_MAX + 1}",
                               args).fetchall()
            if len(rows) > FEED_MAX:
                raise HTTPException(413, f"This view has more than {FEED_MAX} events in the next {days} days — "
                                         "add a filter (price, category, neighborhood…) or a shorter range.")
            bits = [x for x in (("Free" if price == "free" else "Paid" if price == "paid" else ""), *category,
                                *(SCENE_LABELS.get(k, k) for k in scene), q) if x]
            title = name or ("Denver events" + (f" – {', '.join(bits)}" if bits else ""))
    return Response(ics_calendar([row_to_event(r) for r in rows], re.sub(r"[\x00-\x1f]", " ", title)[:80]), media_type="text/calendar",
                    headers={"Content-Disposition": 'inline; filename="denver-events.ics"', "Cache-Control": "max-age=1800"})


@app.get("/api/health")
def health():
    """Liveness plus data freshness, for uptime monitors and container health checks."""
    if not os.path.exists(DB):
        return JSONResponse({"ok": False, "reason": "no data yet"}, status_code=503)
    with db() as con:
        run = con.execute("SELECT finished, sources_ok, sources_total, deduped_total FROM runs "
                          "WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    if not run:
        return {"ok": True, "fresh": False, "reason": "no completed scrape"}
    age_h = (datetime.now(TZ) - datetime.fromisoformat(run["finished"])).total_seconds() / 3600
    return {"ok": True, "fresh": age_h < 36, "data_age_hours": round(age_h, 1), "last_refresh": run["finished"],
            "sources_live": run["sources_ok"], "sources_total": run["sources_total"], "events": run["deduped_total"],
            "refreshing": REFRESH.running, "auto_refresh": REFRESH.hours > 0, "next_refresh": REFRESH.next_run,
            "refresh_error": REFRESH.last_error or None}


# ----------------------------------------------------------------------------- built-in daily refresh

class _Refresher:
    """Runs the scraper in a subprocess every REFRESH_HOURS (default off; the Docker image sets 24).
    A file lock next to the database ensures only one scrape runs even with several server workers."""

    def __init__(self):
        self.hours = float(os.environ.get("REFRESH_HOURS", "0") or 0)
        self.running = False
        self.next_run: Optional[str] = None
        self.last_error = ""
        self._thread = None

    def start(self):
        import threading
        if self.hours <= 0 or self._thread:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="refresher")
        self._thread.start()

    def _last_finished(self) -> Optional[datetime]:
        try:
            with db() as con:
                r = con.execute("SELECT finished FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            return datetime.fromisoformat(r["finished"]) if r else None
        except Exception:  # noqa: BLE001 - no DB yet
            return None

    def _scrape_once(self):
        import fcntl
        import subprocess
        import sys
        lock_path = os.path.join(os.path.dirname(DB) or ".", ".scrape.lock")
        with open(lock_path, "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return   # another worker is already scraping
            self.running = True
            try:
                subprocess.run([sys.executable, "-m", "denver_events", "scrape", "--db", DB],
                               cwd=str(ROOT / "scraper"), timeout=3 * 3600, check=False)
            finally:
                self.running = False
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _loop(self):
        import time as _t
        while True:
            try:
                last = self._last_finished()
                due = last + timedelta(hours=self.hours) if last else datetime.now(TZ)
                self.next_run = due.isoformat(timespec="minutes")
                if datetime.now(TZ) >= due:
                    self._scrape_once()
                    last = self._last_finished()
                    self.next_run = (last + timedelta(hours=self.hours)).isoformat(timespec="minutes") if last else None
                self.last_error = ""
            except Exception as e:  # noqa: BLE001 - never let the refresher thread die
                self.last_error = f"{type(e).__name__}: {e}"
            _t.sleep(600)


REFRESH = _Refresher()


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    DIST_ROOT = DIST.resolve()

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "unknown API endpoint")
        # Serve only real files inside the build folder; everything else gets the SPA shell.
        # (resolve() + is_relative_to blocks "../" and encoded traversal such as "..%2f..%2fetc/passwd")
        if path:
            f = (DIST_ROOT / path).resolve()
            if f.is_relative_to(DIST_ROOT) and f.is_file():
                return FileResponse(f)
        return FileResponse(DIST_ROOT / "index.html")
else:
    @app.get("/")
    def root():
        return JSONResponse({"message": "Frontend not built. cd web && npm run build"})
