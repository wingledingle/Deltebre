"""Hand-written adapters for individual Denver venues whose sites have no feed."""
from __future__ import annotations

import re
from datetime import datetime, time, timedelta
from typing import Iterator

from ..models import Event, Source
from ..normalize import (TZ, clean_text, clean_title, combine, infer_year, now, parse_dt, parse_month_day, parse_time,
                         MONTHS)
from .base import Ctx, iter_jsonld, soup


_PRICE_CTX = re.compile(r"(ticket\s*prices?|tickets?|prices?|cost|fees?|admission|starts?\s+at|general\s+admission|"
                        r"members?|non-?members?|adults?)\s*[:\-–]?\s*", re.I)


def page_prices(text: str) -> tuple[float, float] | None:
    """Prices stated on an event page ("Ticket Prices $40.00 to $159", "Cost: Members: $12 | Non-members: $15",
    "Fee: $50/$55", "Starts at $25.22"). Only amounts near a price word count, so "$1M gala" or a
    donation ask elsewhere on the page doesn't."""
    vals = []
    for m in _PRICE_CTX.finditer(text):
        window = text[m.start(): m.end() + 90]
        for v in re.findall(r"\$\s?(\d{1,4}(?:\.\d{2})?)", window):
            vals.append(float(v))
    vals = [v for v in vals if 0 < v < 2000]
    return (min(vals), max(vals)) if vals else None


def _detail_prices(ctx: Ctx, url: str) -> tuple[float, float] | None:
    """(lo, hi) for a priced page, (0, 0) when the page says the event is free, None when it doesn't say."""
    from ..normalize import price_evidence
    try:
        page = soup(ctx.http.get(url, ttl=20 * 3600))
    except Exception as e:  # noqa: BLE001 - the listing is still useful without a price
        ctx.warn(f"detail {url}: {e}")
        return None
    for t in page(["script", "style", "nav", "footer", "header"]):
        t.decompose()
    blocks = page.select("main, article, [role=main], .entry-content, #content")
    main = max(blocks, key=lambda b: len(b.get_text(" ", strip=True)), default=page)
    if len(main.get_text(" ", strip=True)) < max(400, 0.35 * len(page.get_text(" ", strip=True))):
        # a small block (an FAQ item, an empty <main> shell) isn't the event body: read the whole page
        main = page                     # an empty <main> shell: fall back to the whole page
    text = main.get_text(" ", strip=True)[:8000]
    evd = price_evidence(text)
    if evd and evd[0] in ("free", "pwyw"):
        return (0.0, 0.0)
    if evd and evd[0] == "paid" and evd[1]:
        return evd[1]
    return page_prices(text)


def _txt(el) -> str:
    return el.get_text(" ", strip=True) if el else ""


def _img(el) -> str:
    if not el:
        return ""
    for attr in ("data-src", "data-lazy-src", "src"):
        v = el.get(attr)
        if v and not v.startswith("data:"):
            return v
    return ""


# --------------------------------------------------------------------------- Red Rocks Amphitheatre

def redrocks(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://www.redrocksonline.com/events/"))
    seen = set()
    for c in s.select(".card-event"):
        a = c.select_one(".card-image a[href], a[href*='/events/']")
        title = _txt(c.select_one(".card-title"))
        dtxt = _txt(c.select_one(".date"))
        d = parse_month_day(dtxt)
        if not (a and title and d) or a["href"] in seen:
            continue
        seen.add(a["href"])
        series = re.match(r"^(https://www\.redrocksonline\.com/events/.+?-\d+)-\d+/?$", a["href"])
        link = a["href"]   # per-night page; the series root shows only the first night ("Event Over")
        tix = c.select_one(".buttons a[href]")
        img = c.select_one("img")
        yield Event(source=src.key, source_id=a["href"], title=clean_title(title), start=combine(d, parse_time(dtxt)), url=link,
                    venue="Red Rocks Amphitheatre", address=src.default_address,
                    image=_img(img) if img else "", ticket_url=tix["href"] if tix else "")


# --------------------------------------------------------------------------- Denver Zoo

def denverzoo(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://denverzoo.org/things-to-do/?_to_do_by_type=atomic-event"))
    for c in s.select(".urbi-card"):
        title = _txt(c.select_one(".urbi-card__title"))
        dtxt = _txt(c.select_one(".urbi-card__date-meta"))
        a = c.select_one(".urbi-card__cta_container a[href]") or c.select_one("a[href]")
        d = parse_month_day(dtxt)
        if not (title and d and a):
            continue
        times = re.findall(r"\d{1,2}(?::\d{2})?\s*[ap]\.?m", dtxt, re.I)
        st = combine(d, parse_time(times[0]) if times else None)
        en = combine(d, parse_time(times[1])) if len(times) > 1 else None
        pr = _detail_prices(ctx, a["href"])
        yield Event(source=src.key, title=clean_title(title), start=st, end=en if en and en > st else None,
                    price_min=pr[0] if pr else None, price_max=pr[1] if pr else None,
                    all_day=not times, url=a["href"], description=_txt(c.select_one(".urbi-card__description")),
                    image=_img(c.select_one("img")), venue="Denver Zoo", address=src.default_address)


# --------------------------------------------------------------------------- Denver Center for the Performing Arts

def _date_range(txt: str):
    """'Nov 25 – Dec 27, 2026' / 'Dec 4 – 6, 2026' / 'Jan 15, 2027' -> (start_date, end_date)."""
    txt = txt.replace("–", "-").replace("—", "-")
    parts = [p.strip() for p in txt.split("-")]
    if len(parts) >= 2:
        end = parse_month_day(parts[1]) or None
        if not end:
            m = re.match(r"(\d{1,2}),?\s*(\d{4})?", parts[1])
            st0 = parse_month_day(parts[0])
            if m and st0:
                yr = int(m.group(2)) if m.group(2) else st0.year
                try:
                    end = st0.replace(year=yr, day=int(m.group(1)))
                except ValueError:
                    end = None
        start = parse_month_day(parts[0] + (f", {end.year}" if end and not re.search(r"\d{4}", parts[0]) else ""))
        if start and end and start > end:
            start = start.replace(year=end.year - 1)
        return start, end
    d = parse_month_day(txt)
    return d, d


def dcpa(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://www.denvercenter.org/tickets-events/"))
    today = now().date()
    for c in s.select("article.wpgb-card"):
        a = c.select_one("h2 a[href], h3 a[href]")
        dtxt = _txt(c.select_one(".wpgb-block-4"))
        if not a or not dtxt:
            continue
        sd, ed = _date_range(dtxt)
        if not sd:
            continue
        if ed and ed < today:
            continue
        cats = [_txt(x) for x in c.select(".wpgb-block-1 .wpgb-block-term")]
        img = c.select_one("noscript img") or c.select_one("img")
        pr = _detail_prices(ctx, a["href"])
        common = dict(source=src.key, title=clean_title(_txt(a)), url=a["href"], all_day=True,
                      description=_txt(c.select_one(".wpgb-block-6")), image=_img(img),
                      venue=_txt(c.select_one(".wpgb-block-5")) or "Denver Performing Arts Complex",
                      address=src.default_address, categories=cats, price_text="",
                      price_min=pr[0] if pr else None, price_max=pr[1] if pr else None)
        if ed and (ed - sd).days <= 4:
            # a short engagement: list each date so later performances aren't hidden
            for i in range((ed - sd).days + 1):
                day = sd + timedelta(days=i)
                if day >= today:
                    yield Event(start=combine(day, None), source_id=f"{a['href']}#{day}", **common)
        else:
            multi = bool(ed and ed != sd)
            yield Event(start=combine(max(sd, today) if multi else sd, None),
                        end=combine(ed, time(23, 0)) if multi else None, tags=["run"] if multi else [], **common)


# --------------------------------------------------------------------------- Butterfly Pavilion

def butterfly(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://butterflies.org/events/"))
    for c in s.select("article.card-event"):
        mon = _txt(c.select_one(".card-event__month"))[:3].lower()
        day = _txt(c.select_one(".card-event__day"))
        title = _txt(c.select_one(".card-event__title"))
        a = c.select_one(".card-event__action a[href]") or c.select_one("a[href]")
        if mon not in MONTHS or not day.isdigit() or not title:
            continue
        d = infer_year(MONTHS[mon], int(day))
        tags = [_txt(t) for t in c.select(".card-event__tags .tag")]
        timetag = next((t for t in tags if re.search(r"\d\s*[ap]m", t, re.I)), "")
        times = re.findall(r"\d{1,2}(?::\d{2})?\s*[ap]m", timetag, re.I)
        st = combine(d, parse_time(times[0]) if times else None)
        en = combine(d, parse_time(times[1])) if len(times) > 1 else None
        pr = _detail_prices(ctx, a["href"]) if a else None
        yield Event(source=src.key, title=clean_title(title), start=st, end=en if en and en > st else None,
                    all_day=not times, url=a["href"] if a else src.homepage,
                    description=_txt(c.select_one(".card-event__description")), image=_img(c.select_one("img")),
                    price_min=pr[0] if pr else None, price_max=pr[1] if pr else None,
                    venue="Butterfly Pavilion", address=src.default_address,
                    tags=[t for t in tags if t != timetag] + ([c.get("data-category")] if c.get("data-category") else []))


# --------------------------------------------------------------------------- Denver Beer Co

def denverbeerco(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://denverbeerco.com/event-calendar/"))
    for r in s.select(".event-row"):
        a = r.select_one("a.title[href]")
        d = parse_month_day(_txt(r.select_one(".d-none.d-lg-block")) or _txt(r))
        if not (a and d):
            continue
        loc = _txt(r.select_one("a.location"))
        yield Event(source=src.key, title=clean_title(_txt(a)), start=combine(d, parse_time(_txt(r))),
                    all_day=parse_time(_txt(r)) is None, url=a["href"],
                    venue=f"Denver Beer Co – {loc}" if loc else "Denver Beer Co", address=src.default_address,
                    description=_txt(r.select_one(".excerpt")).split(" - ", 1)[-1])


# --------------------------------------------------------------------------- Swallow Hill Music

def swallowhill(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://swallowhillmusic.org/concerts/"))
    for r in s.select(".event-info-row"):
        a = r.select_one("a[href*='/events/']")
        d = parse_month_day(_txt(r.select_one(".event-dates")))
        if not (a and d) or "CANCELLED" in _txt(a).upper():
            continue
        show_t = None
        about = ""
        try:
            page = soup(ctx.http.get(a["href"], ttl=20 * 3600)).get_text(" ", strip=True)
            m = re.search(r"\bShowtimes?\b.{0,40}?(\d{1,2}:\d{2}\s*[AP]M)", page, re.I) or \
                re.search(r"\b(?:Music|Show|Concert|Performance|Starts?)\s*:\s*(\d{1,2}(?::\d{2})?\s*[AP]M)", page, re.I)
            show_t = parse_time(m.group(1)) if m else None
            i = page.lower().find("about")
            about = page[i: i + 1200] if i >= 0 else page[:1200]
        except Exception as e:  # noqa: BLE001 - listing is still useful without the time
            ctx.warn(f"swallowhill detail {a['href']}: {e}")
        yield Event(source=src.key, source_id=a["href"], title=clean_title(_txt(a)), start=combine(d, show_t),
                    all_day=show_t is None, url=a["href"], description=clean_text(about),
                    venue=_txt(r.select_one(".elevent-grid-venue")) or "Swallow Hill Music",
                    address=src.default_address)


# --------------------------------------------------------------------------- Clyfford Still Museum

def clyffordstill(ctx: Ctx, src: Source) -> Iterator[Event]:
    s = soup(ctx.http.get("https://clyffordstillmuseum.org/events/"))
    for b in s.select(".recent-news-box"):
        a = b.select_one("h4 a[href]")
        smalls = [_txt(x) for x in b.select("small") if _txt(x)]
        dtxt = smalls[0] if smalls else ""
        d = parse_month_day(dtxt)
        if not (a and d):
            continue
        mm = re.search(r"(\d{1,2}:\d{2})\s*([AP]M)?\s*[–-]\s*\w{3},?\s+(\w{3}\s+\d{1,2}),?\s*(\d{4})?\s+(\d{1,2}:\d{2}\s*[AP]M)",
                       dtxt, re.I)
        if mm:   # spans several days: "10:00 - Sun, Dec 13, 2026 05:00 PM"
            d2 = parse_month_day(f"{mm.group(3)}, {mm.group(4) or d.year}")
            hh = int(mm.group(1).split(":")[0])
            ap = mm.group(2) or ("AM" if 7 <= hh <= 11 else "PM")   # museum hours: 10:00 means morning
            st0, en0 = parse_time(f"{mm.group(1)} {ap}"), parse_time(mm.group(5))
            start = combine(d, st0)
            yield Event(source=src.key, title=clean_title(_txt(a)), start=start,
                        end=combine(d2, en0) if d2 else None, url=a["href"], image=_img(b.select_one("img")),
                        venue="Clyfford Still Museum", address=src.default_address)
            continue
        m = re.search(r"(\d{1,2}):(\d{2})\s*(?:([AP]M)\s*)?-\s*(\d{1,2}):(\d{2})\s*([AP]M)", dtxt, re.I)
        st = en = None
        if m:
            h1, m1, ap1, h2, m2, ap2 = m.groups()
            ap1 = ap1 or ap2
            en = parse_time(f"{h2}:{m2} {ap2}")
            st = parse_time(f"{h1}:{m1} {ap1}")
            # bare start ("10:30 - 12:30 PM"): if taking the end's am/pm puts it after the end, flip it
            if st and en and not m.group(3) and st > en:
                st = parse_time(f"{h1}:{m1} {'am' if ap2.lower() == 'pm' else 'pm'}")
        start = combine(d, st)
        title = clean_title(_txt(a))
        pwyw = re.search(r"pay[\s-]+what|free\b", title, re.I)
        pr = None if pwyw else _detail_prices(ctx, a["href"])
        yield Event(source=src.key, title=title, start=start,
                    end=combine(d, en) if en and combine(d, en) > start else None, all_day=st is None,
                    url=a["href"], image=_img(b.select_one("img")), venue="Clyfford Still Museum",
                    address=src.default_address, price_min=pr[0] if pr else None, price_max=pr[1] if pr else None)


# --------------------------------------------------------------------------- Comedy clubs on the Improv platform

def _isnum(x) -> bool:
    try:
        float(x)
        return True
    except (TypeError, ValueError):
        return False


def improv(ctx: Ctx, src: Source) -> Iterator[Event]:
    url = src.config.get("url", "https://improv.com/denver/calendar/")
    s = soup(ctx.http.get(url))
    for it in s.select("a.item[href]"):
        mon = _txt(it.select_one(".maindate dt"))[:3].lower()
        dd = it.select_one(".maindate dd")
        day = re.match(r"\d+", _txt(dd)) if dd else None
        title = _txt(it.select_one(".info h3"))
        if mon not in MONTHS or not day or not title:
            continue
        d = infer_year(MONTHS[mon], int(day.group()))
        times = [parse_time(_txt(t)) for t in it.select(".times span")]
        bg = it.select_one(".bgimage")
        sold = "sold" in _txt(it.select_one(".status")).lower()
        shows: dict = {}
        try:   # the comic's page has every show with its own price (JSON-LD)
            for o in iter_jsonld(ctx.http.get(f"https://improv.com{it['href']}", ttl=20 * 3600)):
                st = parse_dt(o.get("startDate"))
                if st:
                    offers = o.get("offers") or {}
                    offers = offers if isinstance(offers, list) else [offers]
                    ps = [float(x["price"]) for x in offers if isinstance(x, dict) and _isnum(x.get("price"))]
                    ps += [float(x["lowPrice"]) for x in offers if isinstance(x, dict) and _isnum(x.get("lowPrice"))]
                    shows[st] = (min(ps), max(ps)) if ps else None
        except Exception as e:  # noqa: BLE001
            ctx.warn(f"improv detail {it['href']}: {e}")
        if shows:
            for st, pr in sorted(shows.items()):
                yield Event(source=src.key, source_id=f"{it.get('id')}-{st.isoformat()}", title=clean_title(title),
                            start=st, url=f"https://improv.com{it['href']}", image=(bg.get("data-src") if bg else "") or "",
                            venue="Denver Improv", address=src.default_address, tags=["Sold out"] if sold else [],
                            price_min=pr[0] if pr else None, price_max=pr[1] if pr else None)
            continue
        for t in times or [None]:
            yield Event(source=src.key, source_id=f"{it.get('id')}-{t}", title=clean_title(title),
                        start=combine(d, t), all_day=t is None, url=f"https://improv.com{it['href']}",
                        image=(bg.get("data-src") if bg else "") or "", venue="Denver Improv",
                        address=src.default_address, tags=["Sold out"] if sold else [])
