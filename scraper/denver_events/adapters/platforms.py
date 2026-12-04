"""Adapters for common event platforms. One adapter, many sites."""
from __future__ import annotations

import re
from datetime import time, timedelta
from typing import Iterator
from urllib.parse import urljoin

from ..models import Event, Source
from ..normalize import (TZ, clean_text, clean_title, combine, parse_dt, parse_month_day, parse_prices,
                         parse_time, text_says_free)
from .base import Ctx, soup, within


def _in_denver_area(lat, lng) -> bool:
    try:
        return 39.3 < float(lat) < 40.3 and -105.5 < float(lng) < -104.5
    except (TypeError, ValueError):
        return False


# --------------------------------------------------------------------------- The Events Calendar (WordPress)

def tribe(ctx: Ctx, src: Source) -> Iterator[Event]:
    evs = list(_tribe_inner(ctx, src))
    if src.config.get("detail_prices"):
        from .aggregators import _detail_price_pass
        _detail_price_pass(ctx, src, [e for e in evs if within(ctx, e)])
    yield from evs


def _tribe_inner(ctx: Ctx, src: Source) -> Iterator[Event]:
    base = src.config.get("base", src.homepage).rstrip("/")
    url = f"{base}/wp-json/tribe/events/v1/events"
    params = {"per_page": 50, "start_date": ctx.start.strftime("%Y-%m-%d 00:00:00"),
              "end_date": ctx.end.strftime("%Y-%m-%d 23:59:59")}
    page = 1
    while url and page <= 20:
        data = ctx.http.json(url, params=params if page == 1 else None)
        for e in data.get("events", []):
            start = parse_dt(e.get("start_date"))
            if not start:
                continue
            v = e.get("venue") or {}
            cost = clean_text(e.get("cost") or "", 120)
            vals = [float(x) for x in (e.get("cost_details") or {}).get("values", []) if _num(x)]
            pmin = pmax = None
            is_free = None
            if text_says_free(cost):
                is_free = True
            elif parse_prices(cost):
                pv = parse_prices(cost)
                pmin, pmax = min(pv), max(pv)
            elif vals and not cost:
                pmin, pmax = min(vals), max(vals)
            addr = ", ".join(x for x in (v.get("address"), v.get("city"), v.get("state") or v.get("province"),
                                         v.get("zip")) if x) if isinstance(v, dict) else ""
            img = e.get("image") or {}
            yield Event(
                source=src.key, source_id=str(e.get("id")), title=clean_title(e.get("title", "")),
                start=start, end=parse_dt(e.get("end_date")), all_day=bool(e.get("all_day")),
                url=e.get("url", ""), description=clean_text(e.get("description") or e.get("excerpt")),
                image=img.get("url", "") if isinstance(img, dict) else "",
                venue=clean_title(v.get("venue", "")) if isinstance(v, dict) else src.default_venue,
                address=addr,
                lat=_f(v.get("geo_lat")) if isinstance(v, dict) else None,
                lng=_f(v.get("geo_lng")) if isinstance(v, dict) else None,
                price_text=cost if cost.lower() not in ("see below for pricing",) else "",
                price_min=pmin, price_max=pmax, is_free=is_free,
                ticket_url=e.get("website") or "",
                categories=[c.get("name", "") for c in e.get("categories", [])],
                tags=[t.get("name", "") for t in e.get("tags", [])],
            )
        url = data.get("next_rest_url")
        page += 1


def _txt_of(el) -> str:
    return el.get_text(" ", strip=True) if el else ""


def _num(x) -> bool:
    try:
        float(x)
        return True
    except (TypeError, ValueError):
        return False


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- Squarespace event pages (HTML)

def squarespace(ctx: Ctx, src: Source) -> Iterator[Event]:
    evs = list(_squarespace_inner(ctx, src))
    if src.config.get("detail_prices"):
        from .aggregators import _detail_price_pass
        _detail_price_pass(ctx, src, [e for e in evs if within(ctx, e)])
    yield from evs


def _squarespace_inner(ctx: Ctx, src: Source) -> Iterator[Event]:
    """Squarespace event collections. Their robots.txt disallows ?format=json, so read the normal HTML page."""
    base = src.homepage.rstrip("/")
    for path in src.config["paths"]:
        s = soup(ctx.http.get(f"{base}{path}"))
        for art in s.select("article.eventlist-event"):
            if "eventlist-event--past" in (art.get("class") or []):
                continue
            a = art.select_one(".eventlist-title a[href], a.eventlist-title-link[href]")
            dates = [t.get("datetime") for t in art.select("time.event-date") if t.get("datetime")]
            if not a or not dates:
                continue
            loc = art.select("time.event-time-localized")
            st_t = art.select_one("time.event-time-localized-start") or (loc[0] if loc else None) or \
                art.select_one("time.event-time-12hr-start")    # older templates (e.g. Akihabara Arcade)
            en_t = art.select_one("time.event-time-localized-end") or (loc[1] if len(loc) > 1 else None) or \
                art.select_one(".event-time-12hr time.event-time-12hr-end")
            st_time = parse_time(st_t.get_text(" ", strip=True)) if st_t else None
            en_time = parse_time(en_t.get_text(" ", strip=True)) if en_t else None
            if en_time == time(23, 59):
                en_time = None             # "until 11:59 PM" is the template's placeholder for "no end time"
            h24 = [t.get_text(strip=True) for t in art.select("time.event-time-24hr")]
            if not st_time and h24:        # multi-day entries use 24-hour time elements instead
                def _hm(x):
                    m = re.match(r"(\d{1,2}):(\d{2})", x)
                    return time(int(m.group(1)), int(m.group(2))) if m else None
                st_time, en_time = _hm(h24[0]), _hm(h24[-1]) if len(h24) > 1 else None
                if st_time == time(0, 0) and en_time in (None, time(0, 0)):
                    st_time = en_time = None   # 12:00 AM to 12:00 AM means "no time given"
            d0 = parse_month_day(art.select_one("time.event-date").get_text(" ", strip=True)) or \
                parse_dt(dates[0]).date()
            d1 = parse_dt(dates[-1]).date() if len(dates) > 1 else d0
            start = combine(d0, st_time)
            end = combine(d1, en_time) if (en_time or d1 != d0) else None
            if end and end <= start:
                end = None
            addr_el = art.select_one(".eventlist-meta-address")
            addr = addr_el.get_text(" ", strip=True).replace("(map)", "").strip() if addr_el else ""
            maplink = art.select_one("a.eventlist-meta-address-maplink[href]")
            street = ""
            if maplink:
                from urllib.parse import parse_qs, urlparse, unquote
                q = parse_qs(urlparse(maplink["href"]).query).get("q", [""])[0]
                street = re.sub(r"\s+United States$", "", unquote(q)).strip()
                street = re.sub(r"\s+(Denver|Aurora|Lakewood|Englewood),", r", \1,", street)
            img = art.select_one("img")
            yield Event(
                source=src.key, source_id=a["href"], title=clean_title(a.get_text(" ", strip=True)),
                start=start, end=end, all_day=st_time is None, url=urljoin(base + "/", a["href"]),
                description=clean_text(_txt_of(art.select_one(".eventlist-excerpt"))),
                image=(img.get("data-src") or img.get("src") or "") if img else "",
                venue=src.default_venue if not addr or addr.lower() == src.default_venue.lower() else addr,
                address=street if re.match(r"\d", street) else src.default_address,
                tags=["run"] if d1 != d0 else [],
            )


# --------------------------------------------------------------------------- BiblioCommons library events API

def bibliocommons(ctx: Ctx, src: Source) -> Iterator[Event]:
    lib = src.config["library"]
    base = f"https://gateway.bibliocommons.com/v2/libraries/{lib}/events"
    locations: dict = {}
    page = 1
    while page <= src.config.get("max_pages", 40):
        data = ctx.http.json(base, params={"startDate": ctx.start.strftime("%Y-%m-%d"),
                                           "endDate": ctx.end.strftime("%Y-%m-%d"), "limit": 100, "page": page})
        ent = data.get("entities", {})
        locations.update(ent.get("locations", {}))
        for eid in data.get("events", {}).get("items", []):
            e = ent.get("events", {}).get(eid, {})
            d = e.get("definition") or {}
            if d.get("isCancelled") or not d.get("title"):
                continue
            start = parse_dt(d.get("start"))
            if not start:
                continue
            loc = locations.get(d.get("branchLocationId") or "", {}) or {}
            a = loc.get("address") or {}
            geo = (loc.get("mapLocation") or {}).get("centrePoint") or {}
            virtual = "virtual" in (d.get("title") or "").lower() or (d.get("isVirtual") is True)
            if virtual:
                continue
            desc = clean_text(d.get("description"))
            locd = clean_text(d.get("locationDetails") or "")
            desc_for_place = f"{locd}. {desc}" if locd else desc
            held = re.search(r"\b(?i:held|meets?|takes place|hosted|join us) at:? (?:the )?([A-Z][\w'&.\- ]{3,60}?)"
                             r"(?=[,.(]|\s+(?:located|in|on|at)\b)", desc_for_place)
            street = re.search(r"\b\d{2,6}\s+[NSEW]?\.?\s*[\w. ]{2,40}?\b(?:St|Street|Ave|Avenue|Blvd|Rd|Road|Dr|Drive|Way|Pkwy|Pl|Ct|Ln)\b\.?"
                               r"(?:,?\s*(?:Suite|Ste|Unit|#)\s*\w+)?", desc_for_place)
            offsite_addr = ""
            if not loc and not held:
                offsite_addr = clean_text(d.get("locationDetails") or "")
                tm = re.search(r"\bat (?:the )?([A-Z][\w'&.\- ]{2,50})$", d.get("title") or "")
                if tm:
                    held = tm      # group(1) is the place
            types = [ent.get("eventTypes", {}).get(t, {}).get("name", "") for t in d.get("typeIds") or []]
            auds = [ent.get("eventAudiences", {}).get(t, {}).get("name", "") for t in d.get("audienceIds") or []]
            yield Event(
                source=src.key, source_id=str(e.get("id") or eid), title=clean_title(d["title"]), start=start,
                end=parse_dt(d.get("end")), url=f"https://{lib}.bibliocommons.com/events/{e.get('id') or eid}",
                description=clean_text(d.get("description")),
                venue=held.group(1).strip() if held else (f"{loc.get('name')}" if loc.get("name") else src.default_venue),
                address=offsite_addr if offsite_addr and not street else (street.group(0) if street else "") if held else
                offsite_addr if not loc else
                ", ".join(x for x in (" ".join(x for x in (a.get("number"), a.get("street")) if x),
                                      a.get("city"), a.get("state"), a.get("zip")) if x),
                lat=None if held else _f(geo.get("lat")), lng=None if held else _f(geo.get("lng")),
                categories=[t for t in types if t], tags=[x for x in auds if x],
            )
        pg = data.get("events", {}).get("pagination", {})
        if page >= (pg.get("pages") or 0):
            break
        page += 1


# --------------------------------------------------------------------------- Rockhouse Partners (RHP) WordPress plugin

def rhp(ctx: Ctx, src: Source) -> Iterator[Event]:
    evs = list(_rhp_inner(ctx, src))
    if src.config.get("detail_prices", True):    # prices like "Drop-ins: $15" live on the event page
        from .aggregators import _detail_price_pass
        _detail_price_pass(ctx, src, [e for e in evs if within(ctx, e)])
    yield from evs


def _rhp_inner(ctx: Ctx, src: Source) -> Iterator[Event]:
    """Used by Cervantes, Globe Hall, Larimer Lounge, Lost Lake and other Denver clubs."""
    html = ctx.http.get(src.config.get("url", src.homepage))
    s = soup(html)
    seen = set()
    for card in s.select(".rhpSingleEvent"):
        a = card.select_one("a.url[href]") or card.select_one("a[href*='/event/']")
        title_el = card.select_one(".rhp-event__title--grid, .rhp-event__title--list, #eventTitle, h2")
        date_el = card.select_one("#eventDate, .singleEventDate, .eventMonth")
        if not (a and title_el and date_el):
            continue
        d = parse_month_day(date_el.get_text(" ", strip=True))
        if not d:
            continue
        timetxt = (card.select_one(".eventDoorStartDate") or card).get_text(" ", strip=True)
        show = re.search(r"show:?\s*([\d:]+\s*[ap]\.?m)", timetxt, re.I)
        t = parse_time(show.group(1)) if show else parse_time(timetxt)
        start = combine(d, t)
        url = a["href"]
        venue_probe = card.select_one(".venueLink, .rhpVenueContent")
        if not venue_probe and not show:
            continue   # homepage slider copy: doors time only, no venue (the full card is listed too)
        if (url, d) in seen:
            continue
        seen.add((url, d))
        text = card.get_text(" ", strip=True)
        sub = card.select_one(".eventSubHeader, #evSubHead")
        tagline = card.select_one(".eventTagLine, .rhp-event__tagline--grid")
        cost_el = card.select_one(".eventCost, .rhp-event__cost--grid, [class*=eventCost]")
        cost = cost_el.get_text(" ", strip=True) if cost_el else ""
        tix = card.select_one("a[href*='etix'], a[href*='ticket'], a.btn-primary[href]")
        venue_el = card.select_one(".venueLink, .rhpVenueContent")
        age = card.select_one(".eventAgeRestriction")
        img = card.select_one("img[src]")
        is_free = True if re.search(r"\bfree (event|show)\b|\(free show\)|no cover", text, re.I) else None
        yield Event(
            source=src.key, title=clean_title(title_el.get_text(" ", strip=True)), start=start, url=url,
            description=" · ".join(x.get_text(" ", strip=True) for x in (tagline, sub) if x and x.get_text(strip=True)),
            image=img["src"] if img and not img["src"].startswith("data:") else "",
            venue=venue_el.get_text(" ", strip=True) if venue_el else src.default_venue,
            address="", price_text=cost, is_free=is_free,
            ticket_url=tix["href"] if tix else "", age_restriction=age.get_text(" ", strip=True) if age else "",
        )


# --------------------------------------------------------------------------- Springshare LibCal (libraries)

def libcal(ctx: Ctx, src: Source) -> Iterator[Event]:
    base = src.config["base"]
    days = (ctx.end.date() - ctx.start.date()).days
    days = min(days, src.config.get("max_days", 21))
    for i in range(days + 1):
        day = (ctx.start + timedelta(days=i)).strftime("%Y-%m-%d")
        for page in range(1, 12):
            data = ctx.http.json(f"{base}/ajax/calendar/list",
                                 params={"c": -1, "date": day, "perpage": 48, "page": page, "inc": 0})
            res = data.get("results", [])
            for r in res:
                if r.get("startdt", "")[:10] != day:
                    continue
                start = parse_dt(r.get("startdt"))
                if not start:
                    continue
                online = r.get("online_event") or "online" in (r.get("location") or "").lower()
                if online:
                    continue
                cost = r.get("registration_cost") or ""
                cats = [c.get("name", "") for c in (r.get("categories_arr") or []) if isinstance(c, dict)]
                aud = [c.get("name", "") for c in (r.get("audiences") or []) if isinstance(c, dict)]
                venue = r.get("campus") or ""
                yield Event(
                    source=src.key, source_id=str(r.get("id")), title=clean_title(r.get("title", "")),
                    start=start, end=parse_dt(r.get("enddt")), all_day=bool(r.get("all_day")),
                    url=r.get("url", ""), description=clean_text(r.get("description") or r.get("shortdesc")),
                    image=r.get("featured_image") or "",
                    venue=f"{src.config.get('venue_prefix', '')}{venue}".strip() if venue else src.default_venue,
                    address=src.default_address, price_text=cost,
                    is_free=None if parse_prices(cost) else True,
                    categories=cats, tags=aud,
                )
            if len(res) < 48:
                break


# --------------------------------------------------------------------------- NHL official API (home games)

def nhl(ctx: Ctx, src: Source) -> Iterator[Event]:
    cfg = src.config
    data = ctx.http.json(f"https://api-web.nhle.com/v1/club-schedule-season/{cfg['team']}/now")
    for g in data.get("games", []):
        if g["homeTeam"].get("abbrev") != cfg["team"] or g.get("gameType") not in (1, 2, 3):
            continue
        start = parse_dt(g.get("startTimeUTC"))
        if not start:
            continue
        away = g["awayTeam"]
        opp = " ".join(x for x in ((away.get("placeName") or {}).get("default"),
                                   (away.get("commonName") or {}).get("default")) if x) or away.get("abbrev", "TBD")
        yield Event(source=src.key, source_id=str(g["id"]), title=f"{cfg['name']} vs. {opp}", start=start,

                    url=f"https://www.nhl.com/gamecenter/{g['id']}",
                    description=f"{cfg['name']} host the {opp} at {(g.get('venue') or {}).get('default', 'Ball Arena')}."
                                + (" Preseason." if g.get("gameType") == 1 else ""),
                    venue=(g.get("venue") or {}).get("default") or src.default_venue,
                    address=src.default_address, ticket_url=g.get("ticketsLink") or "",
                    is_free=False, categories=["Sports"], tags=["no_end"])


def mlb(ctx: Ctx, src: Source) -> Iterator[Event]:
    cfg = src.config
    data = ctx.http.json("https://statsapi.mlb.com/api/v1/schedule", params={
        "teamId": cfg["team"], "sportId": 1, "startDate": ctx.start.strftime("%Y-%m-%d"),
        "endDate": ctx.end.strftime("%Y-%m-%d"), "hydrate": "venue"})
    for d in data.get("dates", []):
        for g in d.get("games", []):
            home = g["teams"]["home"]["team"]
            if home.get("id") != cfg["team"] or g.get("venue", {}).get("name") != "Coors Field":
                continue
            start = parse_dt(g.get("gameDate"))
            yield Event(source=src.key, source_id=str(g["gamePk"]),
                        title=f"Colorado Rockies vs. {g['teams']['away']['team']['name']}", start=start,
                        url=f"https://www.mlb.com/gameday/{g['gamePk']}", tags=["no_end"],
                        venue="Coors Field", address="2001 Blake St, Denver, CO 80205",
                        is_free=False, categories=["Sports"])
