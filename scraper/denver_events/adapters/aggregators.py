"""Adapters for city-wide aggregators: Do303, Eventbrite, Meetup, Visit Denver, AllEvents, Westword."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Iterator
from urllib.parse import quote

from ..models import Event, Source
from ..normalize import price_evidence, TZ, clean_text, clean_title, combine, parse_dt, parse_month_day, parse_time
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
        plain = re.sub(r"(-tickets)-[A-Za-z0-9]{5,10}/?$", r"\1", permalink)
        for p in dict.fromkeys((plain, permalink)):
            try:
                return eid, _svelte_data(ctx, f"https://do303.com{p}/__data.json", ttl=20 * 3600).get("event")
            except Exception as e:  # noqa: BLE001
                err = e
        ctx.warn(f"do303 detail {permalink}: {err}")
        return eid, None

    details = {}
    with ThreadPoolExecutor(src.config.get("detail_workers", 12)) as ex:
        for eid, d in ex.map(fetch_detail, list(unique_ids.items())[:max_detail]):
            if d:
                details[eid] = d
    ctx.stats["detail_pages"] = len(details)

    collapsed: set = set()
    for (eid, occ), e in listings.items():
        det = details.get(eid) or {}
        start = parse_dt(e.get("tz_adjusted_begin_time")) or parse_dt(occ)
        if not start:
            continue
        if det.get("event_type") == "multi_day" and occ:
            dow = det.get("repeat_dow")
            if dow is not None:
                # Do303's daily listing shows weekly events every day; keep only the real weekday (0 = Sunday)
                if (parse_dt(occ).date().weekday() + 1) % 7 != int(dow):
                    continue
            else:
                # a continuous run: one record spanning it, not one per day
                if eid in collapsed:
                    continue
                collapsed.add(eid)
                e = dict(e, tags_run=True)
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
        elif "$" in info and any(v > 0 for v in _prices_in(info)) and \
                not re.search(r"\b(use code|promo|\boff\b|discount)", info, re.I):
            is_free = False
        elif "$" in info and _prices_in(info) and all(v == 0 for v in _prices_in(info)):
            is_free = True          # "Tickets: $0"
        elif (price_evidence(clean_text(det.get("description") or "")) or ("",))[0] in ("free", "pwyw") and not \
                re.search(r"\bfree\b[^.!\n]{0,40}\b(for|with|if|under|holders?|members?|kids|children|ages? \d|before|until)\b|"
                          r"\b(holders?|members?|kids|children)\b[^.!\n]{0,30}\bfree\b",
                          det.get("description") or "", re.I):
            is_free = True          # "Free and welcoming to all ages 21+" (not "free admission for kids under 1")
        elif TICKET_SELLERS.search(tix_url):
            is_free, inferred = False, True
        else:
            is_free = None
        end = parse_dt(e.get("tz_adjusted_end_time"))
        if end and end.date() != start.date() and end - start > timedelta(hours=18):
            end = None
        if e.get("tags_run") and det.get("end_date"):
            first = parse_dt(det.get("begin_date"))
            if first and first.date() < start.date():
                start = combine(max(first.date(), ctx.start.date()), start.timetz().replace(tzinfo=None))
            end = combine(parse_dt(det["end_date"]).date(), None).replace(hour=23, minute=0)
        yield Event(
            source=src.key, source_id=f"{eid}-{occ}", title=clean_title(e.get("title", "")), start=start, end=end,
            # some permalinks end in a short code ("-tickets-kexWM6K") that 301-loops; the plain form works
            url="https://do303.com" + re.sub(r"(-tickets)-[A-Za-z0-9]{5,10}/?$", r"\1", e["permalink"]),
            description=clean_text(det.get("description") or ""),
            image=e.get("image_url") or "", venue=clean_title(v.get("title") or ""), address=addr,
            neighborhood=v.get("district_name") or "",
            lat=sv.get("latitude"), lng=sv.get("longitude"),
            is_free=is_free, price_inferred=inferred, price_text=info, ticket_url=tix_url, age_restriction=age,
            categories=[e.get("category")] if e.get("category") else [],
            tags=list(e.get("genres") or []) + (["doors"] if det.get("show_doors") else [])
            + (["run"] if e.get("tags_run") else []),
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
    if src.config.get("keywords_only"):
        weeks = []
    jobs = [(facet, free, w) for facet, free in (("free--events", True), ("paid--events", False)) for w in weeks]
    # Keyword searches reach niche events the date-faceted crawl ranks too low to see ("backrooms rave", "larp").
    jobs += [(kw, None, (None, None)) for kw in src.config.get("keywords", [])]
    found: list[Event] = []
    for facet, free, (w0, w1) in jobs:
        max_pages = src.config.get("max_pages_per_week", 12) if w0 else src.config.get("keyword_pages", 2)
        for page in range(1, max_pages + 1):
            url = (f"https://www.eventbrite.com/d/{city}/{facet}/?start_date={w0}&end_date={w1}&page={page}" if w0 else
                   f"https://www.eventbrite.com/d/{city}/{facet}/?page={page}")
            try:
                data = _eb_server_data(ctx.http.get(url, ttl=0 if w0 else 12 * 3600))
            except Exception as e:  # noqa: BLE001
                ctx.warn(f"eventbrite {facet} {w0} p{page}: {e}")
                break
            evs = (data.get("search_data") or {}).get("events") or {}
            results = evs.get("results") or []
            for e in results:
                if e.get("is_online_event") or e.get("is_cancelled"):
                    continue
                tzname = e.get("timezone") or "America/Denver"
                try:
                    from zoneinfo import ZoneInfo
                    etz = ZoneInfo(tzname)
                except Exception:  # noqa: BLE001
                    etz = TZ
                # The listed wall-clock time is what the organizer means. For a venue in Colorado it's Denver time,
                # whatever zone the organizer's account is set to ("2 PM" in the description, America/New_York).
                if ((e.get("primary_venue") or {}).get("address") or {}).get("region") in ("CO", "Colorado"):
                    etz = TZ
                st = parse_dt(f"{e.get('start_date')} {e.get('start_time') or '00:00'}", default_tz=etz)
                if not st or e.get("id") in seen:
                    continue
                seen.add(e.get("id"))
                v = e.get("primary_venue") or {}
                a = v.get("address") or {}
                tags = [t.get("display_name") for t in e.get("tags", []) if t.get("prefix") in
                        ("EventbriteCategory", "EventbriteSubCategory", "EventbriteFormat")]
                img = (e.get("image") or {}).get("url") or ((e.get("image") or {}).get("original") or {}).get("url", "")
                found.append(Event(
                    source=src.key, source_id=str(e.get("id")), title=clean_title(e.get("name", "")), start=st,
                    end=parse_dt(f"{e.get('end_date')} {e.get('end_time') or '23:59'}", default_tz=etz) if e.get("end_date") else None,
                    url=e.get("url", ""), description=clean_text(e.get("summary") or e.get("full_description")),
                    image=img, venue=clean_title(v.get("name") or ""),
                    address=", ".join(x for x in (a.get("address_1"), a.get("city"), a.get("region"), a.get("postal_code")) if x),
                    lat=_f(a.get("latitude")), lng=_f(a.get("longitude")),
                    is_free=free, ticket_url=e.get("tickets_url") or e.get("url", ""), tags=[t for t in tags if t],
                ))
            pg = evs.get("pagination") or {}
            if not results or page >= (pg.get("page_count") or 0):
                break

    # The search results carry no prices; each event page has them in JSON-LD (lowPrice/highPrice).
    def described_price(html, verdict_only=False):
        """Pricing stated in the event description ("free for members and just $15 for non-members")."""
        from ..normalize import price_evidence
        text = soup(html).get_text(" ", strip=True)
        i = max(text.find("About this event"), text.find("Overview"))
        if i < 0:
            return None
        j = text.find("Good to know", i)
        evd = price_evidence(text[i: j if j > i else i + 4000])
        if verdict_only:
            return evd
        return evd[1] if evd and evd[0] == "paid" and evd[1] else None

    def price_of(ev: Event):
        try:
            html = ctx.http.get(ev.url, ttl=20 * 3600)
            if re.search(r'"hideEndDate"\s*:\s*true', html):
                ev.end = None          # the organizer hides it; Eventbrite's stored end is a placeholder
            if re.search(r'"hasDonationTicketsAvailable"\s*:\s*true', html) and not any(
                    float(x) > 0 for x in re.findall(r'"(?:lowPrice|highPrice|price|minimumPrice)"\s*:\s*"?(\d+(?:\.\d+)?)', html)):
                return (-2.0, -2.0)
            for o in iter_jsonld(html):
                offers = o.get("offers")
                offers = offers if isinstance(offers, list) else [offers] if offers else []
                ps = []
                for of in offers:
                    if isinstance(of, dict):
                        for k in ("lowPrice", "highPrice", "price"):
                            try:
                                ps.append(float(of[k]))
                            except (KeyError, TypeError, ValueError):
                                pass
                if ps and max(ps) == 0 and re.search(r'"hasDonationTicketsAvailable"\s*:\s*true', html):
                    return (-2.0, -2.0)
                if ps and max(ps) == 0 and re.search(r'"is_?[Ff]ree"\s*:\s*false', html):
                    v = described_price(html, verdict_only=True)
                    if v and v[0] == "pwyw":
                        return (-2.0, -2.0)   # "Suggested minimum donation: $5"
                    if v and v[0] == "free":
                        return (0.0, 0.0)
                    return (-1.0, -1.0)       # Eventbrite says not free; the $0 offer is a checkout placeholder
                if ps:
                    if max(ps) == 0:          # free registration; the description may still price some attendees
                        extra = described_price(html)
                        if extra:
                            return 0.0, extra[1]
                    return min(ps), max(ps)
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"eventbrite price {ev.url}: {e}")
        return None

    todo = [ev for ev in found if ev.url and within(ctx, ev)]
    with ThreadPoolExecutor(src.config.get("detail_workers", 6)) as ex:
        for ev, pr in zip(todo, ex.map(price_of, todo)):
            if not pr:
                continue
            if pr[0] == -2.0:
                ev.is_free, ev.price_min, ev.price_max = True, 0.0, 0.0
                ev.price_text = "Pay what you wish"
                continue
            if pr[0] < 0:
                from ..normalize import price_evidence
                verdict = (price_evidence(f"{ev.title}. {ev.description}") or ("",))[0]
                if verdict in ("free", "pwyw"):
                    ev.is_free, ev.price_min, ev.price_max = True, 0.0, 0.0   # "Free to attend" beats the flag
                    if verdict == "pwyw":
                        ev.price_text = "Pay what you wish"
                else:
                    ev.is_free, ev.price_min, ev.price_max = False, None, None
                continue
            if pr[1] == 0:
                ev.is_free, ev.price_min, ev.price_max = True, None, None
            elif pr[0] == 0:            # free tier plus paid tiers ("free for members, $15 for non-members")
                ev.is_free, ev.price_min, ev.price_max = False, 0.0, pr[1]
            else:
                ev.is_free, ev.price_min, ev.price_max = False, pr[0], pr[1]
    paid = todo
    ctx.stats["price_pages"] = len(paid)
    yield from found


def _detail_price_pass(ctx: Ctx, src: Source, events: list) -> None:
    """Read the free/paid evidence from each event's own page when the listing doesn't state it."""
    from ..normalize import price_evidence

    def one(ev):
        need_price = ev.price_min is None and ev.is_free is None
        need_time = ev.all_day
        if not ev.url or not (need_price or need_time):
            return
        try:
            html = ctx.http.get(ev.url, ttl=20 * 3600)
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"price detail {ev.url}: {e}")
            return
        adm = re.search(r'"admission"\s*:\s*"([^"]{1,160})"', html)
        page = soup(html)
        for t in page(["script", "style", "nav", "footer", "header"]):
            t.decompose()
        blocks = page.select("main, article, [role=main], .tribe-events-single, .entry-content, #content")
        main = max(blocks, key=lambda b: len(b.get_text(" ", strip=True)), default=page)
        if len(main.get_text(" ", strip=True)) < max(400, 0.35 * len(page.get_text(" ", strip=True))):
            # a small block (an FAQ item, an empty <main> shell) isn't the event body: read the whole page
            main = page
        text = (adm.group(1) + ". " if adm else "") + main.get_text(" ", strip=True)[:6000]
        if need_time:   # "Hours: 9 a.m. – 3 p.m." / "Time: 10:00 AM - 2:00 PM"
            tm = re.search(r"\b(?:hours?|time|when|showtimes?|starts?)\s*:\s*[^.\n$]{0,60}?"
                           r"(\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\.?)(?:\s*(?:–|—|-|to)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?\s?m\.?))?",
                           text, re.I)
            if tm:
                from ..normalize import parse_time as _pt
                t0, t1 = _pt(tm.group(1).replace(" ", "")), _pt((tm.group(2) or "").replace(" ", ""))
                if t0:
                    last_day = ev.end.date() if ev.end and ev.end.date() > ev.start.date() else ev.start.date()
                    ev.start = combine(ev.start.date(), t0)
                    ev.all_day = False
                    if t1 and combine(last_day, t1) > ev.start:
                        ev.end = combine(last_day, t1)   # daily hours; the run's last day ends at closing
        if not need_price:
            return
        if adm:
            ev.price_text = ev.price_text or clean_text(adm.group(1), 120)
        evd = price_evidence(text)
        if not evd:
            return
        kind, rng = evd
        if kind in ("free", "pwyw"):
            ev.is_free = True
            if kind == "pwyw":
                ev.price_text = ev.price_text or "Pay what you wish"
        else:
            ev.is_free = False
            if rng:
                ev.price_min, ev.price_max = rng
            else:
                ev.price_inferred = True

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, events))


def _prices_in(text: str) -> list[float]:
    from ..normalize import parse_prices
    return parse_prices(text)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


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
    if src.config.get("detail_prices"):
        _detail_price_pass(ctx, src, [ev for ev in seen.values() if within(ctx, ev)])
    if src.config.get("detail_times"):
        todo = [ev for ev in seen.values() if ev.all_day and ev.url and within(ctx, ev)]

        def enrich(ev):
            try:
                for o in iter_jsonld(ctx.http.get(ev.url, ttl=20 * 3600)):
                    sd = o.get("startDate")
                    if src.config.get("utc_stamp_is_local") and isinstance(sd, str) and re.search(r"(\+00:00|Z)$", sd):
                        # AllEvents labels Denver wall-clock times as UTC ("17:00+00:00" for a 5 pm event)
                        o = dict(o, startDate=re.sub(r"(\+00:00|Z)$", "", sd),
                                 endDate=re.sub(r"(\+00:00|Z)$", "", o["endDate"]) if isinstance(o.get("endDate"), str) else None)
                    d = event_from_jsonld(o, src)
                    if d and not d.all_day and within(ctx, d):   # the event page is more specific than the listing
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

_DATE_TOKEN = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", re.I)


def _times_for_date(occ: str, d) -> list:
    """Times listed for date d in a multi-date occurrence string; [] when the string isn't date-segmented."""
    from ..normalize import MONTHS
    marks = [(m.start(), MONTHS[m.group(1)[:3].lower()], int(m.group(2))) for m in _DATE_TOKEN.finditer(occ)]
    if len(marks) < 2:
        return []
    out = []
    for i, (pos, mon, day) in enumerate(marks):
        if (mon, day) != (d.month, d.day):
            continue
        seg = occ[pos: marks[i + 1][0] if i + 1 < len(marks) else len(occ)]
        if re.search(r"\b(through|every)\b", seg, re.I):
            return []
        for tm in re.findall(r"\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?", seg, re.I):
            pt = parse_time(tm)
            if pt and pt not in out:
                out.append(pt)
    return out


_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _segment_for_day(occ: str, d) -> str:
    """'Every Mon..Fri, 3:00 PM – 9:30 PM | Every Sunday, Saturday, 12:00 PM – 9:30 PM' -> the part for d."""
    segs = [x.strip() for x in occ.split("|") if x.strip()]
    if len(segs) < 2:
        return occ
    from ..normalize import MONTHS
    for x in segs:
        m = _DATE_TOKEN.search(x)
        if m and (MONTHS[m.group(1)[:3].lower()], int(m.group(2))) == (d.month, d.day):
            return x
    wd = _WEEKDAYS[d.weekday()]
    for x in segs:
        if re.match(r"every\b", x, re.I) and re.search(rf"\b{wd}s?\b", x, re.I):
            return x
    return occ


def _rule_matches(seg: str, d) -> bool:
    """'Every 1st Monday of every month, …' listed on a Sunday: Westword's expansion is wrong, skip it."""
    m = re.match(r"\s*every\s+(.*?)(?:,?\s*\d{1,2}(?::\d{2})?\s*[ap]\.?m|\s+of every|$)", seg, re.I)
    if not m:
        return True
    rule = m.group(1).lower()
    days = [i for i, n in enumerate(_WEEKDAYS) if re.search(rf"\b{n}s?\b", rule)]
    if not days:
        return True            # "Every day"
    if d.weekday() not in days:
        return False
    nth = re.search(r"(-?\d)(?:st|nd|rd|th)\b", rule)
    if nth:
        n = int(nth.group(1))
        from datetime import timedelta as _td
        if n > 0 and (d.day - 1) // 7 + 1 != n:
            return False
        if n == -1 and (d + _td(days=7)).month == d.month:
            return False
    return True


def _past_through(seg: str, d) -> bool:
    """'…, through Nov 30' when d is Dec 29: the series has ended."""
    from datetime import date as _date
    from ..normalize import MONTHS
    m = re.search(r"\bthrough\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", seg, re.I)
    if not m:
        return False
    try:
        end = _date(d.year, MONTHS[m.group(1)[:3].lower()], int(m.group(2)))
    except ValueError:
        return False
    return end < d and (d - end).days < 180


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
                seg = _segment_for_day(occ, d)
                if _past_through(seg, d) or not _rule_matches(seg, d):
                    continue
                t = parse_time(seg)
                day_times = _times_for_date(occ, d)
                if len(day_times) > 1:          # several shows that day: one listing per show
                    t = day_times[0]
                elif day_times:
                    t = day_times[0]
                # "11:00 am – 12:30 pm" is a range; "2:00 pm | 7:00 pm" is two separate shows
                rng = re.search(r"(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)\s*(?:–|—|-|to)\s*(\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)", seg, re.I)
                t_end = parse_time(rng.group(2)) if rng else None
                loc = it.select_one(".event-location-name")
                addr = it.select_one(".event-location-address")
                img = it.select_one("img[src]")
                recurring = bool(re.search(r"\b(every|through|daily|ongoing)\b", occ, re.I))
                yield Event(
                    source=src.key, source_id=f"{a['href']}#{d}", title=clean_title(a.get_text()),
                    start=combine(d, t), all_day=t is None, url=a["href"],
                    end=combine(d, t_end) if t and t_end and combine(d, t_end) > combine(d, t) else None,
                    image=img["src"] if img else "", venue=loc.get_text(" ", strip=True) if loc else "",
                    address=addr.get_text(" ", strip=True).lstrip(", ") if addr else "",
                    description=occ if recurring else "", tags=["recurring"] if recurring else [],
                    price_text=price, is_free=True if re.fullmatch(r"\s*free\s*", price, re.I) else
                    False if re.search(r"\$\$|\$\s*\d", price) else None,
                )
