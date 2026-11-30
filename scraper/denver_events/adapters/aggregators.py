"""Adapters for city-wide aggregators: Do303, Eventbrite, Meetup, Visit Denver, AllEvents, Westword."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Iterator
from urllib.parse import quote

from ..models import Event, Source
from ..normalize import TZ, clean_text, clean_title, combine, parse_dt, parse_month_day, parse_time
from .base import Ctx, event_from_jsonld, iter_jsonld, soup, within


# --------------------------------------------------------------------------- SvelteKit devalue decoding

def devalue_unflatten(arr):
    cache: dict[int, object] = {}

    def h(i):
        if not isinstance(i, int):
            return i
        if i < 0:
            return None
        if i in cache:
            return cache[i]
        v = arr[i]
        if isinstance(v, list):
            if v and isinstance(v[0], str) and v[0] in ("Date", "Set", "Map", "BigInt", "RegExp", "Object", "null"):
                t = v[0]
                if t == "Set":
                    r = [h(x) for x in v[1:]]
                elif t == "Map":
                    r = {str(h(v[k])): h(v[k + 1]) for k in range(1, len(v) - 1, 2)}
                else:
                    r = v[1] if len(v) > 1 else None
                cache[i] = r
                return r
            r: list = []
            cache[i] = r
            r.extend(h(x) for x in v)
            return r
        if isinstance(v, dict):
            r2: dict = {}
            cache[i] = r2
            for k, x in v.items():
                r2[k] = h(x)
            return r2
        cache[i] = v
        return v

    return h(0)


def _svelte_data(ctx: Ctx, url: str, ttl: float = 0):
    j = ctx.http.json(url, ttl=ttl)
    nodes = [n for n in j.get("nodes", []) if n and n.get("type") == "data"]
    return devalue_unflatten(nodes[-1]["data"]) if nodes else {}


# --------------------------------------------------------------------------- Do303 (DoStuff Media)

def do303(ctx: Ctx, src: Source) -> Iterator[Event]:
    days = min((ctx.end.date() - ctx.start.date()).days, src.config.get("max_days", 30))
    listings: dict[int, dict] = {}
    pages = []
    for i in range(days + 1):
        d = (ctx.start + timedelta(days=i)).strftime("%Y-%m-%d")
        pages.append(d)

    def fetch_day(d):
        out = []
        for page in range(1, 15):
            try:
                b = _svelte_data(ctx, f"https://do303.com/events/__data.json?date={d}&page_size=50&page={page}")["browse"]
            except Exception as e:  # noqa: BLE001
                ctx.warn(f"do303 {d} p{page}: {e}")
                break
            for grp in b.get("data", []):
                for e in grp.get("events", []):
                    out.append(e)
            if not b.get("_meta", {}).get("has_next"):
                break
        return out

    with ThreadPoolExecutor(6) as ex:
        for evs in ex.map(fetch_day, pages):
            for e in evs:
                key = (e["id"], e.get("occurrence_date"))
                listings.setdefault(key, e)

    # enrich with detail pages (price/free flag, address, description); cached for a day
    unique_ids = {}
    for (eid, _), e in listings.items():
        unique_ids.setdefault(eid, e["permalink"])
    max_detail = src.config.get("max_details", 6000)

    def fetch_detail(item):
        eid, permalink = item
        try:
            return eid, _svelte_data(ctx, f"https://do303.com{permalink}/__data.json", ttl=20 * 3600).get("event")
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"do303 detail {permalink}: {e}")
            return eid, None

    details = {}
    with ThreadPoolExecutor(src.config.get("detail_workers", 12)) as ex:
        for eid, d in ex.map(fetch_detail, list(unique_ids.items())[:max_detail]):
            if d:
                details[eid] = d
    ctx.stats["detail_pages"] = len(details)

    for (eid, occ), e in listings.items():
        det = details.get(eid) or {}
        start = parse_dt(e.get("tz_adjusted_begin_time")) or parse_dt(occ)
        if not start:
            continue
        if occ and start.date().isoformat() != occ:   # recurring/multi-day occurrence
            start = combine(parse_dt(occ).date(), start.timetz().replace(tzinfo=None))
        v = e.get("venue") or {}
        if (v.get("area_name") or "") in src.config.get("exclude_areas", ()):
            continue
        sv = ((det.get("seo_source") or {}).get("venue") or {}) if det else {}
        addr = ", ".join(x for x in (sv.get("address"), sv.get("city"), (sv.get("state") or "").upper(), sv.get("zip")) if x)
        ticket = det.get("ticket") or {}
        info = clean_text(det.get("ticket_info") or "", 160) if det else ""
        age = ""
        if info and not re.search(r"\$|free|donation|cover", info, re.I):
            age, info = (info if re.search(r"\b(\d\d\+|all ages|ages)\b", info, re.I) else ""), ""
        tix_url = det.get("buy_tickets") or ticket.get("url") or ""
        # do303's free_event=False only means "not flagged free". Call it paid only on real evidence:
        # a $ amount, or a link to a known ticket seller (marked as inferred since no price is shown).
        inferred = False
        if det.get("free_event"):
            is_free = True
        elif "$" in info:
            is_free = False
        elif TICKET_SELLERS.search(tix_url):
            is_free, inferred = False, True
        else:
            is_free = None
        end = parse_dt(e.get("tz_adjusted_end_time"))
        if end and end.date() != start.date() and end - start > timedelta(hours=18):
            end = None
        yield Event(
            source=src.key, source_id=f"{eid}-{occ}", title=clean_title(e.get("title", "")), start=start, end=end,
            url=f"https://do303.com{e['permalink']}", description=clean_text(det.get("description") or ""),
            image=e.get("image_url") or "", venue=clean_title(v.get("title") or ""), address=addr,
            neighborhood=v.get("district_name") or "",
            lat=sv.get("latitude"), lng=sv.get("longitude"),
            is_free=is_free, price_inferred=inferred, price_text=info, ticket_url=tix_url, age_restriction=age,
            categories=[e.get("category")] if e.get("category") else [], tags=list(e.get("genres") or []),
        )


TICKET_SELLERS = re.compile(
    r"(ticketweb|etix|axs\.com|ticketmaster|livenation|seetickets|dice\.fm|tixr|prekindle|holdmyticket|showclix|"
    r"ticketspice|universe\.com|freshtix|venuepilot|eventbrite|ticketleap|brownpapertickets|ticketsauce|"
    r"simpletix|thundertix|ovationtix|tix\.com|stubhub|seatgeek|vividseats|evvnt|humanitix|opendate|"
    r"songkick|wl\.seetickets|etix\.com|ticketfly|tickets\.|/tickets?/)", re.I)


# --------------------------------------------------------------------------- Eventbrite

def _eb_server_data(html: str) -> dict:
    i = html.find("window.__SERVER_DATA__ = ")
    if i < 0:
        return {}
    return json.JSONDecoder().raw_decode(html[i + len("window.__SERVER_DATA__ = "):])[0]


def eventbrite(ctx: Ctx, src: Source) -> Iterator[Event]:
    city = src.config.get("slug", "co--denver")
    seen = set()
    weeks = []
    d = ctx.start.date()
    while d <= ctx.end.date():
        weeks.append((d, min(d + timedelta(days=6), ctx.end.date())))
        d += timedelta(days=7)
    jobs = [(facet, free, w) for facet, free in (("free--events", True), ("paid--events", False)) for w in weeks]
    for facet, free, (w0, w1) in jobs:
        for page in range(1, src.config.get("max_pages_per_week", 12) + 1):
            try:
                data = _eb_server_data(ctx.http.get(
                    f"https://www.eventbrite.com/d/{city}/{facet}/?start_date={w0}&end_date={w1}&page={page}"))
            except Exception as e:  # noqa: BLE001
                ctx.warn(f"eventbrite {facet} {w0} p{page}: {e}")
                break
            evs = (data.get("search_data") or {}).get("events") or {}
            results = evs.get("results") or []
            for e in results:
                if e.get("is_online_event") or e.get("is_cancelled"):
                    continue
                st = parse_dt(f"{e.get('start_date')} {e.get('start_time') or '00:00'}")
                if not st or e.get("id") in seen:
                    continue
                seen.add(e.get("id"))
                v = e.get("primary_venue") or {}
                a = v.get("address") or {}
                tags = [t.get("display_name") for t in e.get("tags", []) if t.get("prefix") in
                        ("EventbriteCategory", "EventbriteSubCategory", "EventbriteFormat")]
                img = (e.get("image") or {}).get("url") or ((e.get("image") or {}).get("original") or {}).get("url", "")
                yield Event(
                    source=src.key, source_id=str(e.get("id")), title=clean_title(e.get("name", "")), start=st,
                    end=parse_dt(f"{e.get('end_date')} {e.get('end_time') or '23:59'}") if e.get("end_date") else None,
                    url=e.get("url", ""), description=clean_text(e.get("summary") or e.get("full_description")),
                    image=img, venue=clean_title(v.get("name") or ""),
                    address=", ".join(x for x in (a.get("address_1"), a.get("city"), a.get("region"), a.get("postal_code")) if x),
                    lat=_f(a.get("latitude")), lng=_f(a.get("longitude")),
                    is_free=free, ticket_url=e.get("tickets_url") or e.get("url", ""), tags=[t for t in tags if t],
                )
            pg = evs.get("pagination") or {}
            if not results or page >= (pg.get("page_count") or 0):
                break


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- Meetup (SSR Apollo state)

MEETUP_CATEGORIES = ["", "405", "546", "511", "652", "701", "521", "571", "622", "395", "467", "673"]


def meetup(ctx: Ctx, src: Source) -> Iterator[Event]:
    days = min((ctx.end.date() - ctx.start.date()).days, src.config.get("max_days", 21))
    queries = []
    for i in range(days + 1):
        d = (ctx.start + timedelta(days=i)).date()
        off = datetime(d.year, d.month, d.day, 12, tzinfo=TZ).strftime("%z")
        off = f"{off[:3]}:{off[3:]}"
        s = quote(f"{d}T00:00:00{off}")
        e = quote(f"{d}T23:59:00{off}")
        cats = MEETUP_CATEGORIES if i < src.config.get("deep_days", 7) else [""]
        for c in cats:
            queries.append(f"customStartDate={s}&customEndDate={e}" + (f"&categoryId={c}" if c else ""))

    def fetch(q):
        try:
            html = ctx.http.get(f"https://www.meetup.com/find/?location=us--co--denver&source=EVENTS&eventType=inPerson&{q}")
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
            return json.loads(m.group(1))["props"]["pageProps"]["__APOLLO_STATE__"] if m else {}
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"meetup {q[:40]}: {e}")
            return {}

    seen = set()
    with ThreadPoolExecutor(4) as ex:
        for ap in ex.map(fetch, queries):
            for k, v in ap.items():
                if not k.startswith("Event:") or not v.get("title") or v.get("id") in seen:
                    continue
                if v.get("eventType") not in (None, "PHYSICAL"):
                    continue
                seen.add(v["id"])
                start = parse_dt(v.get("dateTime"))
                if not start:
                    continue
                venue = v.get("venue") or {}
                if (venue.get("state") or "CO").upper() != "CO":
                    continue
                grp = ap.get((v.get("group") or {}).get("__ref", ""), {}) if isinstance(v.get("group"), dict) else {}
                photo = ap.get((v.get("featuredEventPhoto") or {}).get("__ref", ""), {}) if isinstance(
                    v.get("featuredEventPhoto"), dict) else {}
                fee = v.get("feeSettings")
                amount = fee.get("amount") if isinstance(fee, dict) else None
                yield Event(
                    source=src.key, source_id=str(v["id"]), title=clean_title(v["title"]), start=start,
                    end=parse_dt(v.get("endTime")), url=v.get("eventUrl", ""),
                    description=clean_text(v.get("description")),
                    image=photo.get("highResUrl") or photo.get("baseUrl") or "",
                    venue=clean_title(venue.get("name") or ""),
                    address=", ".join(x for x in (venue.get("address"), venue.get("city"), venue.get("state")) if x),
                    # Meetup lists a fee only when the organizer charges through Meetup; no fee is
                    # strong-but-not-certain evidence of a free event, so flag it as inferred.
                    is_free=not amount, price_inferred=not amount,
                    price_min=float(amount) if amount else None,
                    tags=[f"Hosted by {grp.get('name')}"] if grp.get("name") else [],
                )


# --------------------------------------------------------------------------- JSON-LD multi-page aggregators

def jsonld_pages(ctx: Ctx, src: Source) -> Iterator[Event]:
    """Fetch many listing pages that embed schema.org Events. config.pages = [{path, free?, category?}]"""
    seen: dict[tuple, Event] = {}
    base = src.homepage.rstrip("/")
    for p in src.config["pages"]:
        url = p["path"] if p["path"].startswith("http") else base + p["path"]
        try:
            html = ctx.http.get(url)
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"{url}: {e}")
            continue
        for o in iter_jsonld(html):
            ev = event_from_jsonld(o, src)
            if not ev:
                continue
            key = (ev.url or ev.title, ev.start.date())
            if key in seen:
                ev = seen[key]
            else:
                seen[key] = ev
            if p.get("free"):
                ev.is_free = True
            if p.get("category") and p["category"] not in ev.categories:
                ev.categories.append(p["category"])
    if src.config.get("detail_times"):
        todo = [ev for ev in seen.values() if ev.all_day and ev.url and within(ctx, ev)]

        def enrich(ev):
            try:
                for o in iter_jsonld(ctx.http.get(ev.url, ttl=20 * 3600)):
                    d = event_from_jsonld(o, src)
                    if d and not d.all_day and d.start.date() == ev.start.date():
                        ev.start, ev.end, ev.all_day = d.start, d.end, False
                        ev.title = d.title or ev.title
                        ev.venue, ev.address = ev.venue or d.venue, ev.address or d.address
                        ev.lat, ev.lng = ev.lat or d.lat, ev.lng or d.lng
                        if d.price_min is not None and ev.price_min is None:
                            ev.price_min, ev.price_max = d.price_min, d.price_max
                        ev.description = d.description if len(d.description) > len(ev.description) else ev.description
                        break
            except Exception as e:  # noqa: BLE001
                ctx.warn(f"detail {ev.url}: {e}")

        with ThreadPoolExecutor(4) as ex:
            list(ex.map(enrich, todo))
        ctx.stats["detail_pages"] = len(todo)
    yield from seen.values()


# --------------------------------------------------------------------------- Westword (per-day listings)

def westword(ctx: Ctx, src: Source) -> Iterator[Event]:
    days = min((ctx.end.date() - ctx.start.date()).days, src.config.get("max_days", 30))

    # Each day's listing shows only 30 items (more pages are loaded by JavaScript). A second pass on the
    # "Concert" facet recovers many of the rest.
    jobs = [(i, f) for i in range(days + 1) for f in ("", "&feature=Concert")]

    def fetch(job):
        i, facet = job
        d = (ctx.start + timedelta(days=i)).date()
        try:
            return d, ctx.http.get(f"https://www.westword.com/eventsearch/?narrowByDate={d.isoformat()}{facet}")
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"westword {d}{facet}: {e}")
            return d, ""

    seen_day: set[tuple] = set()
    with ThreadPoolExecutor(4) as ex:
        for d, html in ex.map(fetch, jobs):
            if not html:
                continue
            for it in soup(html).select(".events-calendar__list-item"):
                a = it.select_one(".event-title a[href]")
                if not a or (a["href"], d) in seen_day:
                    continue
                seen_day.add((a["href"], d))
                tix = it.select_one(".event-tickets")
                price = tix.get_text(" ", strip=True) if tix else ""
                occ = (it.select_one(".event-occurrences") or it).get_text(" ", strip=True)
                t = parse_time(occ)
                loc = it.select_one(".event-location-name")
                addr = it.select_one(".event-location-address")
                img = it.select_one("img[src]")
                recurring = bool(re.search(r"\b(every|through|daily|ongoing)\b", occ, re.I))
                yield Event(
                    source=src.key, source_id=f"{a['href']}#{d}", title=clean_title(a.get_text()),
                    start=combine(d, t), all_day=t is None, url=a["href"],
                    image=img["src"] if img else "", venue=loc.get_text(" ", strip=True) if loc else "",
                    address=addr.get_text(" ", strip=True).lstrip(", ") if addr else "",
                    description=occ if recurring else "", tags=["recurring"] if recurring else [],
                    price_text=price, is_free=True if re.fullmatch(r"\s*free\s*", price, re.I) else None,
                )
