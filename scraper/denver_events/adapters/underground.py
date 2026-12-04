"""Underground and scene listings: electronic / rave calendars and DIY venues the mainstream aggregators miss."""
from __future__ import annotations

import html as html_lib
import re
from datetime import date, timedelta
from typing import Iterator

from ..models import Event, Source
from ..normalize import TZ, clean_text, combine, parse_time
from .base import Ctx, soup

_SOCIAL = re.compile(r"facebook\.com|instagram\.com|fb\.me", re.I)


def nineteenhz(ctx: Ctx, src: Source) -> Iterator[Event]:
    """19hz.info regional listing: one table row per party with date/time, 'Title @ Venue (City)', genres,
    price | age, organizer, links, and a sortable yyyy/mm/dd date."""
    s = soup(ctx.http.get(src.homepage, ttl=6 * 3600))
    for r in s.select("table tr"):
        tds = r.find_all("td")
        if len(tds) < 7:
            continue
        cell = [td.get_text(" ", strip=True) for td in tds]
        m = re.fullmatch(r"(20\d\d)/(\d\d)/(\d\d)", cell[6])
        if not m:
            continue
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        tm = re.search(r"\(([^()]*)\)\s*$", cell[0])
        t0 = t1 = None
        if tm:
            parts = re.split(r"\s*[-–]\s*", tm.group(1))
            t0 = parse_time(parts[0]) if parts[0] else None
            if t0 and len(parts) > 1:
                p1 = parts[1]
                ampm = re.search(r"[ap]m", parts[0], re.I)
                if not re.search(r"[ap]m", p1, re.I) and ampm:
                    p1 += ampm.group(0)           # "8-11pm" style: the suffix sits on one side only
                t1 = parse_time(p1)
        head = cell[1]
        vm = re.match(r"(.+?)\s+@\s+(.+?)(?:\s*\(([^()]+)\))?\s*$", head)
        if vm:
            title, venue, city = vm.group(1), vm.group(2), vm.group(3) or ""
        else:
            title, venue, city = head, "", ""
        if not title or re.search(r"\b(closed|private event)\b", title, re.I):
            continue
        address = ""
        if re.match(r"\d{1,6}\s+\w", venue):       # "7 S Broadway": a street address in place of a venue name
            address, venue = f"{venue}, {city or 'Denver'}, CO", ""
        start = combine(d, t0)
        end = None
        if t0 and t1:
            end = combine(d, t1)
            if end <= start:
                end += timedelta(days=1)       # "10pm-2am"
        genres = [g.strip().lower() for g in cell[2].split(",") if g.strip()]
        price_part, _, age_part = cell[3].partition("|")
        if not age_part and re.fullmatch(r"\s*(all ages|\d\d\+)\s*", price_part, re.I):
            price_part, age_part = "", price_part
        price = price_part.strip()
        links = [a.get("href", "") for a in r.find_all("a") if a.get("href", "").startswith("http")]
        url = next((u for u in links if not _SOCIAL.search(u)), "") or (links[0] if links else src.homepage)
        desc = []
        if genres:
            desc.append("Genres: " + ", ".join(genres) + ".")
        if cell[4]:
            desc.append(f"Presented by {cell[4]}.")
        yield Event(
            source=src.key, title=title, start=start, end=end, all_day=t0 is None, url=url,
            venue=venue, address=address or (f"{city}, CO" if city and not venue else ""),
            description=" ".join(desc), price_text=price,
            is_free=True if re.fullmatch(r"free", price, re.I) else (False if re.search(r"\$\s*\d", price) and
                                                                       not price.lower().startswith("free") else None),
            ticket_url=url if url != src.homepage and not _SOCIAL.search(url) else "",
            age_restriction=age_part.strip() if re.search(r"\d\d\+", age_part) else "",
            tags=genres[:6], categories=["Music", "Nightlife"],
            source_id=f"{d.isoformat()}|{re.sub(r'[^a-z0-9]+', '-', title.lower())[:80]}",
        )


# --------------------------------------------------------------------------- PDGA disc golf tournaments
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS_FULL = r"(january|february|march|april|may|june|july|august|september|october|november|december)"


def _pdga_dates(text: str) -> tuple[date, date] | None:
    """'December 6, 2026' / 'October 11 - December 6, 2026' / 'November 10, 2026 - January 12, 2027'."""
    from ..normalize import MONTHS
    ms = re.findall(rf"{_MONTHS_FULL}\s+(\d{{1,2}})(?:,\s*(20\d\d))?", text, re.I)
    if not ms:
        return None
    last_year = int(next(y for _, _, y in reversed(ms) if y)) if any(y for _, _, y in ms) else None
    if not last_year:
        return None
    ds = []
    for mon, day, yr in ms:
        ds.append(date(int(yr) if yr else last_year, MONTHS[mon[:3].lower()], int(day)))
    if len(ds) > 1 and ds[0] > ds[-1]:
        ds[0] = ds[0].replace(year=ds[0].year - 1)
    return ds[0], ds[-1]


def pdga(ctx: Ctx, src: Source) -> Iterator[Event]:
    """PDGA tour search for Colorado: sanctioned disc golf tournaments and weekly leagues in metro towns."""
    from ..geo import SUBURBS
    metro = {c.lower() for c in SUBURBS} | {c.lower() for c in src.config.get("extra_cities", [])} | {"denver"}
    html = ctx.http.get("https://www.pdga.com/tour/search", ttl=12 * 3600, params={
        "State[]": "CO", "date_filter[min][date]": ctx.start.strftime("%Y-%m-%d"),
        "date_filter[max][date]": ctx.end.strftime("%Y-%m-%d")})
    for r in soup(html).select("table tr"):
        tds = r.find_all("td")
        a = r.find("a", href=re.compile(r"^/tour/event/\d+"))
        if len(tds) < 8 or not a:
            continue
        cell = [td.get_text(" ", strip=True) for td in tds]
        city = cell[6].split(",")[0].strip().title().replace("Thronton", "Thornton")
        if city.lower() not in metro:
            continue
        span = _pdga_dates(cell[7])
        if not span:
            continue
        d0, d1 = span
        title = a.get_text(" ", strip=True)
        for _ in range(8):                  # PDGA double-escapes some names: "Owl&amp;amp;amp;#039;s Den"
            t2 = html_lib.unescape(title)
            if t2 == title:
                break
            title = t2
        title = clean_text(title)
        url = "https://www.pdga.com" + a["href"]
        common = dict(source=src.key, title=title, url=url, address=f"{city}, CO", all_day=True,
                      description=f"PDGA-sanctioned disc golf ({cell[2]}, tier {cell[3]}). Location: {city}, Colorado. "
                                  "Players register through the PDGA listing; spectators are usually welcome.",
                      categories=["Sports", "Outdoors & Fitness"], tags=["disc golf"])
        if cell[3] == "L" or d1 > d0:       # a league or multi-week series: only expand a named weekday
            wd = next((i for i, n in enumerate(_WEEKDAYS) if re.search(rf"\b{n}s?\b", title, re.I)), None)
            if wd is None:
                continue
            d = max(d0, ctx.start.date())
            while d <= min(d1, ctx.end.date()):
                if d.weekday() == wd:
                    yield Event(start=combine(d, None), source_id=f"{a['href'].rsplit('/', 1)[-1]}-{d}", **common)
                d += timedelta(days=1)
            continue
        yield Event(start=combine(d0, None), source_id=a["href"].rsplit("/", 1)[-1], **common)


# --------------------------------------------------------------------------- Meetup scene groups
def meetup_groups(ctx: Ctx, src: Source) -> Iterator[Event]:
    """A Meetup group's upcoming events, read from the page's embedded Apollo state (no JSON-LD on group pages).
    config: groups=[urlname, ...]."""
    import json
    from ..normalize import parse_dt
    seen: set = set()   # organizers sometimes post the same session several times (5x "Wax & Pour" at one time)
    for g in src.config["groups"]:
        try:
            html = ctx.http.get(f"https://www.meetup.com/{g}/events/?type=upcoming", ttl=12 * 3600)
        except Exception as e:  # noqa: BLE001 - one dead group shouldn't sink the rest
            ctx.warn(f"meetup group {g}: {e}")
            continue
        m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
        if not m:
            ctx.warn(f"meetup group {g}: no embedded data")
            continue
        state = (json.loads(m.group(1)).get("props", {}).get("pageProps", {}) or {}).get("__APOLLO_STATE__", {}) or {}
        group_name = next((v.get("name", "") for k, v in state.items() if k.startswith("Group:")), "")
        for k, e in state.items():
            if not k.startswith("Event:") or e.get("isOnline") or e.get("eventType") == "ONLINE":
                continue
            if (e.get("status") or "").upper() in ("CANCELLED", "DRAFT", "PAST"):
                continue
            start = parse_dt(e.get("dateTime"))
            if not start:
                continue
            key = (re.sub(r"\W+", "", (e.get("title") or "").lower()), start)
            if key in seen:
                continue
            seen.add(key)
            v = state.get((e.get("venue") or {}).get("__ref", ""), {}) or {}
            if v.get("name", "").lower() in ("online event", "online"):
                continue
            addr = ", ".join(x for x in (v.get("address"), v.get("city"), (v.get("state") or "").upper()) if x)
            fee = e.get("feeSettings") or {}
            amount = fee.get("amount") if isinstance(fee, dict) else None
            yield Event(
                source=src.key, source_id=str(e.get("id")), title=e.get("title", ""), start=start,
                end=parse_dt(e.get("endTime")), url=e.get("eventUrl") or f"https://www.meetup.com/{g}/events/",
                description=clean_text(e.get("description") or "", 1500) + (f" (Hosted by {group_name}.)" if group_name else ""),
                venue=clean_text(v.get("name") or ""), address=addr, lat=v.get("lat"), lng=v.get("lng") or v.get("lon"),
                price_min=float(amount) if amount else None, price_max=float(amount) if amount else None,
                price_text=f"${float(amount):g}" if amount else "",
                is_free=False if amount else None,
            )


# --------------------------------------------------------------------------- nightly walking tours
def nightly_tours(ctx: Ctx, src: Source) -> Iterator[Event]:
    """Tours whose own page states a standing schedule ('Running nightly at 8 pm'). Listed once as an ongoing
    event across the window, with the stated start time, instead of inventing 60 separate departures.
    A tour whose page states no schedule is skipped."""
    for url in src.config["urls"]:
        raw = ctx.http.get(url, ttl=24 * 3600)
        s = soup(raw)
        for t in s(["script", "style"]):
            t.decompose()
        text = s.get_text(" ", strip=True)
        h1 = s.find("h1")
        m = re.search(r"\b(?:running|runs|offered)\s+nightly\s+at\s+(\d{1,2}(?::\d\d)?\s*[ap]\.?m\.?)", text, re.I)
        when = m.group(1).strip() if m else ""
        title = h1.get_text(" ", strip=True) if h1 else ""
        dur_ld = None
        if not m:   # a machine-readable weekly schedule covering all seven days counts as nightly
            from .base import iter_jsonld, _walk_events
            for o in iter_jsonld(raw):
                for e in _walk_events(o):
                    for sch in e.get("eventSchedule") or []:
                        if isinstance(sch, dict) and len(sch.get("byDay") or []) == 7 and sch.get("startTime"):
                            when, title = sch["startTime"][:5], html_lib.unescape(e.get("name") or title)
                            dm = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", sch.get("duration") or "")
                            dur_ld = (int(dm.group(1) or 0) * 60 + int(dm.group(2) or 0)) if dm else None
        if not (title and when):
            ctx.warn(f"{url}: no stated nightly schedule")
            continue
        t0 = parse_time(when) if not re.fullmatch(r"\d\d:\d\d", when) else \
            __import__("datetime").time(int(when[:2]), int(when[3:]))
        mp = re.search(r"Meeting Point\s+(\d+[^.]*?,?\s*CO\s+\d{5})", text)
        place = re.search(r"starts (?:at|in front of|outside) (?:the )?([A-Z][\w' ]{3,40}?)(?:,| at | located|\.)", text) \
            or re.search(r"Meet @ ([A-Z][\w' ]{3,50}?)(?= [A-Z][a-z]+-|\s+\$| All| Adults| Family)", text)
        dur = dur_ld or next((int(x) for x in re.findall(r"\b(\d{2,3})\s*(?:min|minutes)\b", text) if 30 <= int(x) <= 240), 90)
        price = re.search(r"\$(\d{2,3})\b", text)
        d0, d1 = ctx.start.date(), ctx.end.date()
        start = combine(d0, t0)
        yield Event(
            source=src.key, title=clean_text(title), start=start,
            end=combine(d1, t0) + timedelta(minutes=dur), url=url,
            venue=clean_text(place.group(1)) if place else "", address=clean_text(mp.group(1)) if mp else "",
            price_min=float(price.group(1)) if price else None, price_max=float(price.group(1)) if price else None,
            description=f"Walking ghost tour, nightly at {when} (about {dur} minutes), per the operator's "
                        f"page. Book a specific night on their site.",
            is_free=False, tags=["nightly"], categories=["Learning & Talks"], source_id=url.rstrip("/").rsplit("/", 1)[-1],
        )
