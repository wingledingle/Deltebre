"""HTTP API + static frontend for the Denver events calendar."""
from __future__ import annotations

import json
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

app = FastAPI(title="Mile High Happenings API", version="1.0")
app.add_middleware(GZipMiddleware, minimum_size=1024)


def db() -> sqlite3.Connection:
    if not os.path.exists(DB):
        raise HTTPException(503, "No data yet – run the scraper first: python -m denver_events scrape")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def row_to_event(r: sqlite3.Row) -> dict:
    d = dict(r)
    for k in ("categories", "tags", "also_on"):
        d[k] = json.loads(d[k] or "[]")
    d["all_day"] = bool(d["all_day"])
    d["ongoing"] = bool(d["ongoing"])
    d["price_inferred"] = bool(d["price_inferred"])
    d.pop("run_id", None)
    return d


def _filters(price: str, category: list[str], source: list[str], q: str, neighborhood: str, venue: str):
    where, args = [], []
    if price in ("free", "paid", "unknown"):
        where.append("price_type = ?")
        args.append(price)
    for c in category:
        where.append("categories LIKE ?")
        args.append(f'%"{c}"%')
    if source:
        where.append(f"(source IN ({','.join('?' * len(source))}) OR " +
                     " OR ".join("also_on LIKE ?" for _ in source) + ")")
        args += source + [f'%"source": "{s}"%' for s in source]
    if q:
        for term in q.split()[:6]:
            where.append("(title LIKE ? OR venue LIKE ? OR description LIKE ? OR neighborhood LIKE ?)")
            args += [f"%{term}%"] * 4
    if neighborhood:
        where.append("neighborhood = ?")
        args.append(neighborhood)
    if venue:
        where.append("venue = ?")
        args.append(venue)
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
    q: str = "", neighborhood: str = "", venue: str = "", time_of_day: str = "",
    sort: str = "time", limit: int = Query(2000, le=5000), offset: int = 0,
):
    today = datetime.now(TZ).date()
    d0 = _parse_day(start, today)
    d1 = _parse_day(end, d0)
    where, args = _filters(price, category, source, q, neighborhood, venue)
    # single-day events in range, plus multi-day/ongoing events overlapping the range
    span = ("((ongoing = 0 AND day BETWEEN ? AND ?) OR "
            "(ongoing = 1 AND day <= ? AND COALESCE(substr(end,1,10), day) >= ?))")
    where.insert(0, span)
    args = [d0.isoformat(), d1.isoformat(), d1.isoformat(), d0.isoformat()] + args
    if time_of_day in ("morning", "afternoon", "evening", "night"):
        rng = {"morning": ("05", "11"), "afternoon": ("12", "16"), "evening": ("17", "20"), "night": ("21", "23")}
        a, b = rng[time_of_day]
        where.append("all_day = 0 AND substr(start,12,2) BETWEEN ? AND ?")
        args += [a, b]
    if d0 == today:   # hide single events that already ended today
        cutoff = (datetime.now(TZ) - timedelta(hours=2)).isoformat()
        where.append("(ongoing = 1 OR all_day = 1 OR day > ? OR start >= ? OR COALESCE(end, '') >= ?)")
        args += [today.isoformat(), cutoff[:19], cutoff[:19]]
    order = {"time": "start", "price": "price_type = 'free' DESC, COALESCE(price_min, 9999), start",
             "title": "title COLLATE NOCASE"}.get(sort, "start")
    sql = f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ? OFFSET ?"
    with db() as con:
        rows = con.execute(sql, args + [limit, offset]).fetchall()
        total = con.execute(f"SELECT COUNT(*) FROM events WHERE {' AND '.join(where)}", args).fetchone()[0]
    return {"total": total, "from": d0.isoformat(), "to": d1.isoformat(), "events": [row_to_event(r) for r in rows]}


@app.get("/api/days")
def days(start: Optional[str] = Query(None, alias="from"), end: Optional[str] = Query(None, alias="to"),
         price: str = "all", category: list[str] = Query(default=[]), source: list[str] = Query(default=[]),
         q: str = ""):
    """Per-day counts (single-day events only) for the calendar heatmap."""
    today = datetime.now(TZ).date()
    d0 = _parse_day(start, today)
    d1 = _parse_day(end, d0 + timedelta(days=41))
    where, args = _filters(price, category, source, q, "", "")
    where = ["ongoing = 0", "day BETWEEN ? AND ?"] + where
    args = [d0.isoformat(), d1.isoformat()] + args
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
        srcs = con.execute("SELECT key, name, kind, kept_count FROM sources ORDER BY name").fetchall()
        rng = con.execute("SELECT MIN(day), MAX(day) FROM events").fetchone()
    return {
        "categories": sorted(({"name": k, "count": v} for k, v in cats.items()), key=lambda x: -x["count"]),
        "neighborhoods": [dict(r) for r in hoods],
        "prices": {r["price_type"]: r["n"] for r in prices},
        "sources": [dict(r) for r in srcs],
        "range": {"min": rng[0], "max": rng[1]},
    }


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
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def ics(ev: dict) -> str:
    st = datetime.fromisoformat(ev["start"])
    en = datetime.fromisoformat(ev["end"]) if ev["end"] else st + timedelta(hours=2)
    if ev["all_day"]:
        dt = f"DTSTART;VALUE=DATE:{st:%Y%m%d}\r\nDTEND;VALUE=DATE:{(en.date() + timedelta(days=1)):%Y%m%d}"
    else:
        fmt = lambda d: d.astimezone(ZoneInfo("UTC")).strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
        dt = f"DTSTART:{fmt(st)}\r\nDTEND:{fmt(en)}"
    loc = ", ".join(x for x in (ev["venue"], ev["address"]) if x)
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Mile High Happenings//EN\r\nBEGIN:VEVENT\r\n"
            f"UID:{ev['id']}@milehighhappenings\r\nDTSTAMP:{datetime.utcnow():%Y%m%dT%H%M%SZ}\r\n{dt}\r\n"
            f"SUMMARY:{_ics_escape(ev['title'])}\r\nLOCATION:{_ics_escape(loc)}\r\n"
            f"DESCRIPTION:{_ics_escape((ev['description'] or '')[:800] + chr(10) + ev['url'])}\r\nURL:{ev['url']}\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")


@app.get("/api/health")
def health():
    return {"ok": os.path.exists(DB)}


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
else:
    @app.get("/")
    def root():
        return JSONResponse({"message": "Frontend not built. cd web && npm run build"})
