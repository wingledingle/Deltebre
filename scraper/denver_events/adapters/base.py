from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterator, Optional

from bs4 import BeautifulSoup

from ..http import Http
from ..models import Event, Source
from ..normalize import clean_text, clean_title, is_date_only, parse_dt


@dataclass
class Ctx:
    http: Http
    start: datetime
    end: datetime
    log: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def warn(self, msg: str):
        self.log.append(msg)


def soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def first(x):
    if isinstance(x, list):
        return x[0] if x else None
    return x


def img_url(x) -> str:
    x = first(x)
    if isinstance(x, dict):
        return x.get("url") or x.get("contentUrl") or ""
    return x or ""


# --------------------------------------------------------------------------- JSON-LD

def iter_jsonld(html: str) -> Iterator[dict]:
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        raw = m.group(1).strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            try:
                data = json.loads(re.sub(r"[\x00-\x1f]", " ", raw))
            except json.JSONDecodeError:
                continue
        yield from _walk_events(data)


def _walk_events(o) -> Iterator[dict]:
    if isinstance(o, list):
        for x in o:
            yield from _walk_events(x)
    elif isinstance(o, dict):
        t = o.get("@type")
        ts = t if isinstance(t, list) else [t]
        if any(isinstance(x, str) and x.endswith("Event") for x in ts) and o.get("startDate"):
            yield o
        for k in ("@graph", "itemListElement", "item", "subEvent", "event", "events", "mainEntity"):
            if k in o:
                yield from _walk_events(o[k])


def _offers(o) -> tuple[Optional[float], Optional[float], str, str, Optional[bool]]:
    offers = o.get("offers")
    if isinstance(offers, dict) and offers.get("@type") == "AggregateOffer" and "offers" in offers and \
            offers.get("lowPrice") is None:
        offers = offers["offers"]
    offers = offers if isinstance(offers, list) else [offers] if offers else []
    prices, url, text = [], "", ""
    for of in offers:
        if not isinstance(of, dict):
            continue
        url = url or of.get("url") or ""
        for k in ("price", "lowPrice", "highPrice"):
            v = of.get(k)
            if v in (None, ""):
                continue
            try:
                prices.append(float(str(v).replace("$", "").replace(",", "")))
            except ValueError:
                text = text or str(v)
    is_free = None
    if o.get("isAccessibleForFree") in (True, "true", "True"):
        is_free = True
    pmin = min(prices) if prices else None
    pmax = max(prices) if prices else None
    return pmin, pmax, url, text, is_free


def event_from_jsonld(o: dict, src: Source) -> Optional[Event]:
    title = clean_title(o.get("name") or "")
    sd = o.get("startDate")
    if isinstance(sd, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T00:00:00(\.0+)?(Z|\+00:00)", sd) \
            and src.config.get("midnight_utc_is_date"):
        sd = sd[:10]   # "2026-12-03T00:00:00+00:00" means "Dec 3", not "Dec 2, 5 pm Denver"
        o = dict(o, startDate=sd)
    start = parse_dt(sd)
    if not title or not start:
        return None
    end = parse_dt(o.get("endDate"))
    loc = first(o.get("location")) or {}
    venue = address = ""
    lat = lng = None
    if isinstance(loc, dict):
        venue = clean_title(loc.get("name") or "")
        a = loc.get("address")
        if isinstance(a, dict):
            address = ", ".join(x for x in (a.get("streetAddress"), a.get("addressLocality"),
                                            a.get("addressRegion"), a.get("postalCode")) if x and str(x).strip())
        elif isinstance(a, str):
            address = a
        geo = loc.get("geo") or {}
        try:
            lat, lng = float(geo.get("latitude")), float(geo.get("longitude"))
        except (TypeError, ValueError):
            pass
    elif isinstance(loc, str):
        venue = loc
    if venue.lower() in ("online", "virtual", "online event", "virtual event"):
        return None
    if (isinstance(loc, dict) and loc.get("@type") == "VirtualLocation") or \
            "OnlineEventAttendanceMode" in str(o.get("eventAttendanceMode", "")):
        return None
    pmin, pmax, turl, ptext, is_free = _offers(o)
    if src.config.get("ld_zero_is_unknown") and pmax == 0:
        pmin = pmax = None            # this site fills price "0" when it hasn't set one
    if end and end <= start:
        end = None   # includes a date-only end on the start date (midnight, before a 7:30 pm show)
    elif end and timedelta(hours=14) < end - start < timedelta(hours=48) and not is_date_only(o.get("endDate")):
        end = None   # a show "ending" at 1 pm the next day is a source typo; multi-day runs (>= 2 days) are kept
    ev = Event(
        source=src.key, title=title, start=start, end=end,
        all_day=is_date_only(sd), url=o.get("url") or (o.get("@id") if str(o.get("@id", "")).startswith("http") else "") or "",
        description=clean_text(o.get("description")), image=img_url(o.get("image")),
        venue=venue, address=clean_text(address, 200),   # source defaults are applied by the pipeline, which knows the exceptions
        lat=lat, lng=lng, price_min=pmin, price_max=pmax, price_text=ptext, ticket_url=turl, is_free=is_free,
    )
    if not ev.url and turl:
        ev.url = turl            # no event page: the ticket page is the most specific link we have
    if isinstance(o.get("url"), str) and o["url"].startswith("/"):
        ev.url = src.homepage.rstrip("/") + o["url"]
    return ev


def _ld_event(o: dict, src: Source) -> Optional[Event]:
    cfg = src.config
    if cfg.get("naive_utc") and isinstance(o.get("startDate"), str) and re.search(r"T\d\d:\d\d(:\d\d)?$", o["startDate"]):
        o = dict(o, startDate=o["startDate"] + "Z",
                 endDate=(o["endDate"] + "Z") if isinstance(o.get("endDate"), str) and "T" in o["endDate"] else None)
    ev = event_from_jsonld(o, src)
    if ev and cfg.get("venue_match") and not re.search(cfg["venue_match"], ev.venue or "", re.I):
        return None
    if ev and cfg.get("strip_at_venue") and ev.venue:   # Songkick: "Kip Moore @ Ogden Theatre"
        t = re.sub(r"\s+@\s+" + re.escape(ev.venue) + r".*$", "", ev.title, flags=re.I)
        ev.title = re.sub(r"\s+@\s+[^@]{3,80}$", "", t) if t == ev.title else t
    if ev and cfg.get("home_team"):   # sports: keep home games, title them "Home vs. Away"
        home = (o.get("homeTeam") or {}).get("name", "")
        away = (o.get("awayTeam") or {}).get("name", "")
        if cfg["home_team"].lower() not in home.lower():
            return None
        ev.title = f"{home} vs. {away}"
        # no invented end time: leagues publish start times only (and merges mustn't add one)
        ev.tags.append("no_end")
        ev.all_day = False
        ev.categories = ["Sports"]
    return ev


def jsonld(ctx: Ctx, src: Source) -> Iterator[Event]:
    evs = list(_jsonld_inner(ctx, src))
    if src.config.get("detail_prices"):
        from .aggregators import _detail_price_pass
        _detail_price_pass(ctx, src, [e for e in evs if within(ctx, e)])
    yield from evs


def _jsonld_inner(ctx: Ctx, src: Source) -> Iterator[Event]:
    """Generic schema.org Event scraper. config: urls=[...] and/or page_url='...{page}...', max_pages,
    venue_match (regex), home_team (sports), naive_utc."""
    cfg = src.config
    urls = list(cfg.get("urls", []))
    seen = set()
    for u in urls:
        html = ctx.http.get(u)
        links = {}
        if cfg.get("link_by_name"):   # JSON-LD without URLs: use the card link whose text is the event name
            for a in soup(html).select("a[href]"):
                links.setdefault(a.get_text(" ", strip=True).lower(), a["href"])
        for o in iter_jsonld(html):
            ev = _ld_event(o, src)
            if ev and links and (not ev.url or ev.url == turl_of(o)):
                href = links.get(ev.title.lower())
                if href:
                    from urllib.parse import urljoin
                    ev.url = urljoin(u, href)
            if ev and not ev.url:
                ev.url = u                   # the event's own page carries no url of its own
            if ev and (ev.url, ev.start) not in seen:
                seen.add((ev.url, ev.start))
                yield ev
    if cfg.get("follow"):   # listing shows only some events in JSON-LD; each linked event page has its own
        from urllib.parse import urljoin
        links: list[str] = []
        for u in urls:
            for href in re.findall(r'href="([^"]+)"', ctx.http.get(u, ttl=6 * 3600)):
                full = urljoin(u, href)
                if re.search(cfg["follow"], full) and full not in links:
                    links.append(full)
        for full in links[: cfg.get("max_follow", 80)]:
            try:
                html = ctx.http.get(full, ttl=12 * 3600)
            except Exception as e:  # noqa: BLE001
                ctx.warn(f"follow {full}: {e}")
                continue
            for o in iter_jsonld(html):
                ev = _ld_event(o, src)
                if ev and not ev.url:
                    ev.url = full
                if ev and (ev.url, ev.start) not in seen:
                    seen.add((ev.url, ev.start))
                    yield ev
    if cfg.get("page_url"):
        for p in range(cfg.get("first_page", 2), cfg.get("max_pages", 5) + 1):
            try:
                html = ctx.http.get(cfg["page_url"].format(page=p))
            except Exception as e:  # noqa: BLE001 - paging past the end often 404s
                ctx.warn(f"page {p}: {e}")
                break
            new = 0
            for o in iter_jsonld(html):
                ev = _ld_event(o, src)
                if ev and (ev.url, ev.start) not in seen:
                    seen.add((ev.url, ev.start))
                    new += 1
                    yield ev
            if not new:
                break


def turl_of(o: dict) -> str:
    return _offers(o)[2]


def within(ctx: Ctx, ev: Event) -> bool:
    end = ev.end or ev.start
    return end >= ctx.start - timedelta(hours=6) and ev.start <= ctx.end


def ld_or(o: Any, *keys, default=""):
    for k in keys:
        if isinstance(o, dict) and o.get(k):
            return o[k]
    return default
