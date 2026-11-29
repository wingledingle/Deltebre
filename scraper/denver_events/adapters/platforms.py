"""Adapters for common event platforms. One adapter, many sites."""
from __future__ import annotations

import re
from datetime import timedelta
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
                address=addr or src.default_address,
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


# --------------------------------------------------------------------------- Squarespace events collections

def squarespace(ctx: Ctx, src: Source) -> Iterator[Event]:
    base = src.homepage.rstrip("/")
    for path in src.config["paths"]:
        url = f"{base}{path}"
        offset = None
        for _ in range(10):
            params = {"format": "json"}
            if offset:
                params["offset"] = offset
            data = ctx.http.json(url, params=params)
            items = data.get("upcoming") or data.get("items") or []
            for it in items:
                start = parse_dt(it.get("startDate"))
                if not start:
                    continue
                loc = it.get("location") or {}
                addr = ", ".join(x for x in (loc.get("addressLine1"), loc.get("addressLine2")) if x)
                lat, lng = loc.get("markerLat"), loc.get("markerLng")
                body = clean_text(it.get("excerpt") or it.get("body"))
                yield Event(
                    source=src.key, source_id=it.get("id", ""), title=clean_title(it.get("title", "")),
                    start=start, end=parse_dt(it.get("endDate")), url=urljoin(base + "/", it.get("fullUrl", "")),
                    description=body, image=it.get("assetUrl", ""),
                    venue=clean_title(loc.get("addressTitle") or "") or src.default_venue,
                    address=addr or src.default_address,
                    lat=float(lat) if _in_denver_area(lat, lng) else None,
                    lng=float(lng) if _in_denver_area(lat, lng) else None,
                    categories=list(it.get("categories") or []), tags=list(it.get("tags") or []),
                )
            pg = data.get("pagination") or {}
            if not pg.get("nextPage"):
                break
            offset = pg.get("nextPageOffset")


# --------------------------------------------------------------------------- Rockhouse Partners (RHP) WordPress plugin

def rhp(ctx: Ctx, src: Source) -> Iterator[Event]:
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
        if (url, start) in seen:
            continue
        seen.add((url, start))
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
            address=src.default_address, price_text=cost, is_free=is_free,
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
                    end=start + timedelta(hours=2.75),
                    url=f"https://www.nhl.com/gamecenter/{g['id']}",
                    description=f"{cfg['name']} host the {opp} at {(g.get('venue') or {}).get('default', 'Ball Arena')}."
                                + (" Preseason." if g.get("gameType") == 1 else ""),
                    venue=(g.get("venue") or {}).get("default") or src.default_venue,
                    address=src.default_address, ticket_url=g.get("ticketsLink") or "",
                    is_free=False, categories=["Sports"])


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
                        end=start + timedelta(hours=3), url=f"https://www.mlb.com/gameday/{g['gamePk']}",
                        venue="Coors Field", address="2001 Blake St, Denver, CO 80205",
                        is_free=False, categories=["Sports"])
