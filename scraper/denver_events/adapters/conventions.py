"""Conventions and fan events: long-lead events announced months ahead (anime, sci-fi, comics, expos).

These sources run with a 12-month horizon (``horizon_days`` in the source config) instead of the 60-day
window the daily sources use.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Iterator

from ..models import Event, Source
from ..normalize import MONTHS, TZ, clean_text, clean_title, combine
from .base import Ctx, soup

_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"


def _d(mon: str, day: str, year: str | int) -> date:
    return date(int(year), MONTHS[mon[:3].lower()], int(day))


def _range_event(src: Source, title: str, d0: date, d1: date, url: str, venue: str, address: str = "",
                 description: str = "", **kw) -> Event:
    """A multi-day convention with no reliable daily hours: an all-day run from d0 through d1."""
    start = combine(d0, None)
    end = combine(d1, None).replace(hour=23, minute=0) if d1 > d0 else None
    return Event(source=src.key, title=clean_title(title), start=start, end=end, all_day=True, url=url,
                 venue=venue, address=address, description=description, **kw)


# --------------------------------------------------------------------------- Colorado Convention Center
def convention_center(ctx: Ctx, src: Source) -> Iterator[Event]:
    """denverconvention.com/events, /events/p2 … : cards with title, venue and 'Dec 3, 2026 to Dec 22, 2026'."""
    seen: set[str] = set()
    for page in range(1, src.config.get("max_pages", 12) + 1):
        url = src.homepage if page == 1 else f"{src.homepage.rstrip('/')}/p{page}"
        try:
            s = soup(ctx.http.get(url, ttl=12 * 3600))
        except Exception as e:  # noqa: BLE001 - keep what earlier pages gave
            ctx.warn(f"convention center p{page}: {e}")
            break
        cards = s.select(".card")
        if not cards:
            break
        for c in cards:
            t = c.select_one(".card-title")
            a = c.select_one("a[href*='/events/details/']")
            items = [li.get_text(" ", strip=True) for li in c.select(".list-group-item")]
            if not (t and a) or a["href"] in seen:
                continue
            seen.add(a["href"])
            when = next((x for x in items if re.search(r"\b20\d\d\b", x)), "")
            m = re.search(rf"{_MON}\s+(\d{{1,2}}),\s*(20\d\d)(?:\s*to\s*{_MON}\s+(\d{{1,2}}),\s*(20\d\d))?", when, re.I)
            if not m:
                continue
            d0 = _d(m.group(1), m.group(2), m.group(3))
            d1 = _d(m.group(4), m.group(5), m.group(6)) if m.group(4) else d0
            venue = next((x for x in items if x != when), "") or "Colorado Convention Center"
            title = re.sub(r"\s{2,}", " ", t.get_text(" ", strip=True))
            trade = bool(re.search(r"\b(annual meeting|conference|forum|summit|trade show|congress|symposium|"
                                   r"exposition|meeting)\b|\b[A-Z]{3,}\s+20\d\d\b", title))
            yield _range_event(src, title, d0, d1, a["href"], tags=["industry"] if trade else [],
                               categories=["Tech & Business"] if trade else [],
                               venue="Colorado Convention Center" if venue == "Colorado Convention Center" else
                               f"{venue} (Colorado Convention Center)" if venue != "Bellco Theatre" else
                               "Bellco Theatre", address="700 14th St, Denver, CO 80202",
                               source_id=a["href"].rsplit("/", 1)[-1])
        if not s.find("a", href=re.compile(rf"/events/p{page + 1}\b")):
            break


# --------------------------------------------------------------------------- single conventions with their own site
def milehicon(ctx: Ctx, src: Source) -> Iterator[Event]:
    """'CONVENTION DATES: OCT. 22-24, 2027' on the home page; the hotel on /hotel-location/."""
    text = soup(ctx.http.get(src.homepage, ttl=12 * 3600)).get_text(" ", strip=True)
    m = re.search(rf"CONVENTION DATES:\s*{_MON}\s*(\d{{1,2}})\s*[-–]\s*(?:{_MON}\s*)?(\d{{1,2}}),?\s*(20\d\d)", text, re.I)
    if not m:
        ctx.warn("milehicon: no convention dates on the home page")
        return
    d0 = _d(m.group(1), m.group(2), m.group(5))
    d1 = _d(m.group(3) or m.group(1), m.group(4), m.group(5))
    num = re.search(r"MileHiCon\s+(\d+)", text)
    venue, address = "", ""
    try:
        h = soup(ctx.http.get(src.config["hotel_url"], ttl=24 * 3600)).get_text(" ", strip=True)
        hm = re.search(r"will be held at the:?\s*(.+?)\s+(\d{2,6}\s+[\w .]+?\b(?:Place|Pl|Street|St|Avenue|Ave|Boulevard|"
                       r"Blvd|Road|Rd|Drive|Dr|Parkway|Pkwy|Way|Court|Ct|Lane|Ln)\.?)\s*,?\s*([A-Z][A-Za-z ]+?),\s*CO\b", h)
        if hm:
            venue, address = hm.group(1).strip(), f"{hm.group(2).strip()}, {hm.group(3).strip()}, CO"
    except Exception as e:  # noqa: BLE001
        ctx.warn(f"milehicon hotel: {e}")
    yield _range_event(src, f"MileHiCon {num.group(1)}" if num else "MileHiCon", d0, d1, src.homepage, venue, address,
                       description="Denver's science fiction and fantasy convention: authors, panels, art show, "
                                   "gaming, costuming and a masquerade.", source_id=f"milehicon-{d0.year}")


def nandesukan(ctx: Ctx, src: Source) -> Iterator[Event]:
    """'Nan Desu Kan 29 - September 4th - 6th 2026 - Gaylord Resort & Convention Center' (next con, once announced)."""
    text = soup(ctx.http.get(src.homepage, ttl=12 * 3600)).get_text(" ", strip=True)
    for m in re.finditer(rf"Nan Desu Kan\s+(\d+)\s*[-–]\s*{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*[-–]\s*"
                         rf"(?:{_MON}\s+)?(\d{{1,2}})(?:st|nd|rd|th)?,?\s*(20\d\d)", text, re.I):
        d0 = _d(m.group(2), m.group(3), m.group(6))
        d1 = _d(m.group(4) or m.group(2), m.group(5), m.group(6))
        tail = text[m.end(): m.end() + 80]
        gaylord = re.search(r"gaylord", tail, re.I)
        yield _range_event(src, f"Nan Desu Kan {m.group(1)}", d0, d1, src.homepage,
                           src.default_venue if gaylord else "", src.default_address if gaylord else "",
                           description="The Rocky Mountains' largest anime convention.", source_id=f"ndk-{m.group(1)}")
        return
