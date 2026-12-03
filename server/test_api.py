"""API tests against a small fixture database (run: python -m pytest -q server)."""
import importlib
import json
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from denver_events.pipeline import SCHEMA  # noqa: E402

TZ = ZoneInfo("America/Denver")
TODAY = datetime.now(TZ).date()
D1 = TODAY + timedelta(days=3)


def row(id, title, day, hour=19, cats=("Music",), price="paid", ongoing=0, end=None, desc="", all_day=0):
    start = datetime(day.year, day.month, day.day, hour % 24, 0, tzinfo=TZ).isoformat()
    return (id, "src", id, title, start, end, day.isoformat(), all_day, f"https://x/{id}", desc, "", "Venue", "Addr",
            "", None, None, None, None, "", price, 0, "", json.dumps(list(cats)), "[]", "", "[]", ongoing, 1)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db = tmp_path / "events.db"
    con = sqlite3.connect(db)
    con.executescript(SCHEMA)
    exhibit_end = (D1 + timedelta(days=30)).isoformat() + "T17:00:00-07:00"
    con.executemany(f"INSERT INTO events VALUES ({','.join('?' * 28)})", [
        row("a", "Jazz Night", D1, 20, ("Music",), "free", desc="a" * 500),
        row("b", "Stand-up Hour", D1, 21, ("Comedy",)),
        row("c", "Late DJ Set", D1, 0, ("Music", "Nightlife")),
        row("d", "Pottery 101", D1, 10, ("Arts & Exhibits",), "unknown"),
        row("e", "Big Exhibit", TODAY - timedelta(days=10), 10, ("Arts & Exhibits",), ongoing=1, end=exhibit_end),
        row("f", "100% Fun_Run", D1, 9, ("Outdoors & Fitness",), "free"),
    ])
    con.execute("INSERT INTO sources (key, name, kind, kept_count, status) VALUES ('src', 'Src', 'venue', 6, 'ok')")
    from denver_events.scenes import rebuild
    rebuild(con)
    con.commit()
    con.close()
    monkeypatch.setenv("EVENTS_DB", str(db))
    import server.app as app_mod
    importlib.reload(app_mod)
    from fastapi.testclient import TestClient
    return TestClient(app_mod.app)


def ids(resp):
    return sorted(e["id"] for e in resp.json()["events"])


def test_day_includes_overlapping_ongoing(client):
    r = client.get(f"/api/events?from={D1}&to={D1}")
    assert ids(r) == ["a", "b", "c", "d", "e", "f"]
    j = r.json()
    assert j["dated_total"] == 5 and j["ongoing_total"] == 1 and j["free_total"] == 2


def test_categories_are_or(client):
    r = client.get(f"/api/events?from={D1}&to={D1}&category=Music&category=Comedy")
    assert ids(r) == ["a", "b", "c"]


def test_price_filter(client):
    assert ids(client.get(f"/api/events?from={D1}&price=free")) == ["a", "f"]


def test_night_includes_after_midnight(client):
    assert ids(client.get(f"/api/events?from={D1}&time_of_day=night")) == ["b", "c"]


def test_search_escapes_like_wildcards(client):
    assert ids(client.get(f"/api/events?from={D1}&q=100%25")) == ["f"]
    assert ids(client.get(f"/api/events?from={D1}&q=Jaz_")) == []    # "_" is literal: must not match "Jazz"
    assert ids(client.get(f"/api/events?from={D1}&q=fun_run")) == ["f"]


def test_list_truncates_description_but_detail_is_full(client):
    lst = client.get(f"/api/events?from={D1}").json()["events"]
    assert len(next(e for e in lst if e["id"] == "a")["description"]) == 160
    assert len(client.get("/api/events/a").json()["description"]) == 500


def test_ids_lookup(client):
    assert ids(client.get("/api/events?ids=a&ids=e&ids=nope")) == ["a", "e"]


def test_days_counts_respect_filters(client):
    d = {x["day"]: x for x in client.get(f"/api/days?from={TODAY}&to={D1}&category=Music").json()["days"]}
    assert d[D1.isoformat()]["n"] == 2 and d[D1.isoformat()]["free"] == 1


def test_ics_is_folded_and_valid(client):
    r = client.get("/api/events/a.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    body = r.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and "BEGIN:VEVENT" in body
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))


def test_unknown_event_404(client):
    assert client.get("/api/events/zzz").status_code == 404


def test_facets_live_sources(client):
    assert client.get("/api/facets").json()["sources_live"] == 1


def test_no_path_traversal(client):
    import server.app as app_mod
    if not app_mod.DIST.exists():
        pytest.skip("frontend not built")
    for p in ("/..%2f..%2fdata%2fevents.db", "/..%2f..%2f..%2f..%2f..%2fetc%2fpasswd", "/../../etc/passwd",
              "/%2e%2e/%2e%2e/server/app.py"):
        r = client.get(p)
        assert r.status_code == 200 and b"<!doctype html>" in r.content[:200].lower(), p
        assert b"root:" not in r.content and b"SQLite" not in r.content[:20]


def test_negative_limit_rejected(client):
    assert client.get(f"/api/events?from={D1}&limit=-1").status_code == 422


def test_calendar_feed_for_saved_ids(client):
    r = client.get("/api/calendar.ics?ids=a&ids=b&name=Mine")
    body = r.text
    assert r.status_code == 200 and body.count("BEGIN:VEVENT") == 2 and "X-WR-CALNAME:Mine" in body
    assert "REFRESH-INTERVAL" in body


def test_calendar_feed_for_filtered_view(client):
    body = client.get("/api/calendar.ics?price=free&days=10").text
    assert body.count("BEGIN:VEVENT") == 2 and "Free" in body       # a and f are free; ongoing e excluded


def test_health_reports_freshness(client):
    j = client.get("/api/health").json()
    assert j["ok"] is True and "fresh" in j


def test_feed_refuses_to_truncate(client, monkeypatch):
    import server.app as app_mod
    monkeypatch.setattr(app_mod, "FEED_MAX", 1)
    r = client.get("/api/calendar.ics?days=10")
    assert r.status_code == 413 and "add a filter" in r.json()["detail"]


def test_feed_strips_control_characters_and_bad_urls(client):
    body = client.get("/api/calendar.ics?ids=a&name=Evil%0DX-INJECT:1").text
    assert "\rX-INJECT" not in body and "X-WR-CALNAME:Evil X-INJECT:1" in body
    import server.app as app_mod
    assert app_mod._safe_url("javascript:alert(1)") == "" and app_mod._ics_escape("a\rb") == "a\\nb"


def test_unknown_api_path_is_json_404_and_head_works(client):
    import server.app as app_mod
    if not app_mod.DIST.exists():
        pytest.skip("frontend not built")
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert client.head("/").status_code == 200


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in h["content-security-policy"]


def test_refresher_survives_errors(client, monkeypatch):
    import server.app as app_mod
    r = app_mod._Refresher()
    r.hours = 24
    calls = {"n": 0}

    def boom():
        calls["n"] += 1
        raise RuntimeError("scrape exploded")
    monkeypatch.setattr(r, "_last_finished", lambda: None)
    monkeypatch.setattr(r, "_scrape_once", boom)
    import time as _t
    monkeypatch.setattr(_t, "sleep", lambda s: (_ for _ in ()).throw(KeyboardInterrupt))  # stop after one cycle
    with pytest.raises(KeyboardInterrupt):
        r._loop()
    assert calls["n"] == 1 and "scrape exploded" in r.last_error


def test_scene_filter_and_report(client):
    assert ids(client.get(f"/api/events?from={D1}&to={D1}&scene=jazz")) == ["a"]
    assert ids(client.get(f"/api/events?from={D1}&to={D1}&scene=jazz&scene=comedy")) == ["a", "b"]
    assert client.get(f"/api/days?from={D1}&to={D1}&scene=ceramics").json()["days"][0]["n"] == 1
    j = client.get("/api/scenes").json()
    assert j["tagged"] and len(j["scenes"]) == 77
    by = {s["key"]: s for s in j["scenes"]}
    assert by["jazz"]["count"] == 1 and by["jazz"]["samples"] == ["Jazz Night"]
    assert by["furry"]["status"] == "gap" and by["ceramics"]["status"] == "thin"
    assert j["summary"]["gap"] + j["summary"]["thin"] + j["summary"]["covered"] == 77
    feed = client.get("/api/calendar.ics?scene=comedy")
    assert "Stand-up Hour" in feed.text and "Jazz Night" not in feed.text
