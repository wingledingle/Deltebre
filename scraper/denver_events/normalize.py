"""Normalization: dates, prices (free vs paid), categories, text cleanup, dedup."""
from __future__ import annotations

import html as htmllib
import re
from datetime import date, datetime, time, timedelta
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from dateutil import parser as dparser

from .models import Event, Source

TZ = ZoneInfo("America/Denver")

# --------------------------------------------------------------------------- dates

def now() -> datetime:
    return datetime.now(TZ)


def to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def parse_dt(value, *, default_tz=TZ) -> Optional[datetime]:
    """Parse ISO strings, epoch millis/seconds, or human strings into Denver time."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return to_local(value)
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e11:
            v /= 1000.0
        return datetime.fromtimestamp(v, tz=TZ)
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = dparser.parse(s)
    except (ValueError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=default_tz)
    return dt.astimezone(TZ)


def is_date_only(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()))


MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def infer_year(month: int, day: int, ref: Optional[date] = None) -> date:
    """For 'Thu, Jan 14' style dates with no year: pick the nearest upcoming occurrence."""
    ref = ref or now().date()
    y = ref.year
    try:
        d = date(y, month, day)
    except ValueError:
        d = date(y, month, min(day, 28))
    if d < ref - timedelta(days=45):   # well in the past -> next year
        d = d.replace(year=y + 1)
    return d


_TIME_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", re.I)


def parse_time(text: str) -> Optional[time]:
    if not text:
        return None
    t = text.lower()
    if "noon" in t:
        return time(12, 0)
    m = _TIME_RE.search(text)
    if not m:
        return None
    h = int(m.group(1)) % 12
    if m.group(3).lower() == "p":
        h += 12
    return time(h, int(m.group(2) or 0))


def parse_month_day(text: str) -> Optional[date]:
    """'Sun, Nov 29' / 'December 5, 2026' / 'Dec 31, 2026 at 4:30 pm' -> date."""
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?",
                  text, re.I)
    if not m:
        return None
    mon = MONTHS[m.group(1)[:3].lower()]
    day = int(m.group(2))
    if m.group(3):
        try:
            return date(int(m.group(3)), mon, day)
        except ValueError:
            return None
    return infer_year(mon, day)


def combine(d: date, t: Optional[time]) -> datetime:
    return datetime.combine(d, t or time(0, 0), tzinfo=TZ)

# --------------------------------------------------------------------------- text

_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(s: str | None, limit: int = 1200) -> str:
    if not s:
        return ""
    s = re.sub(r"<(br|/p|/div|/li)\s*/?>", "\n", str(s), flags=re.I)
    s = _TAG_RE.sub(" ", s)
    s = htmllib.unescape(htmllib.unescape(s))
    s = s.replace("\xa0", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s).strip()
    s = re.sub(r"\n{3,}", "\n\n", s)
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "…"
    return s


def clean_address(s: str) -> str:
    """'2165 Curtis Street,Denver, Colorado, Denver, CO' -> '2165 Curtis Street, Denver, CO'"""
    parts = [p.strip() for p in re.split(r",\s*", clean_text(s, 300).replace("\n", ", ")) if p.strip()]
    out: list[str] = []
    seen = set()
    for p in parts:
        k = p.lower()
        if k in ("colorado", "usa", "us", "united states") and any(x.lower() in ("co", "colorado") for x in out + parts[-2:]):
            if k != "colorado" or "co" in [x.lower() for x in parts]:
                continue
        if k not in seen:
            seen.add(k)
            out.append(p)
    return ", ".join(out)


def clean_title(s: str) -> str:
    s = clean_text(s, 300).replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip(" -|•")

# --------------------------------------------------------------------------- price

_PRICE_RE = re.compile(r"\$\s?(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)")
_FREE_RE = re.compile(
    r"\b(free(?:\s+(?:admission|entry|event|show|to\s+attend|and\s+open|for\s+all|of\s+charge))?|no\s+cover|"
    r"no\s+charge|complimentary|gratis)\b|\$0(?:\.00)?(?![\d.])|^\s*free\s*$", re.I)
_NOT_FREE_CONTEXT = re.compile(
    r"free\s+(?:parking|shipping|drink|wifi|wi-fi|refill|gift|t-shirt|tee|beer|with|for\s+members|for\s+kids|"
    r"for\s+children|under|ages)|gluten[- ]free|sugar[- ]free|alcohol[- ]free|smoke[- ]free|free\s+agent|"
    r"free[- ]?style|free\s+spirit|free\s+fall|free\s+throw|freebird|free\s+jazz|hands[- ]free", re.I)


def parse_prices(text: str) -> list[float]:
    vals = []
    for m in _PRICE_RE.finditer(text or ""):
        try:
            vals.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return vals


def text_says_free(text: str) -> bool:
    if not text:
        return False
    cleaned = _NOT_FREE_CONTEXT.sub(" ", text)
    return bool(_FREE_RE.search(cleaned))


def classify_price(ev: Event, src: Source) -> None:
    """Decide free / paid / unknown using explicit data first, then text cues, then source defaults."""
    if ev.price_text and ev.price_min is None:
        vals = parse_prices(ev.price_text)
        if vals:
            ev.price_min, ev.price_max = min(vals), max(vals)
    if ev.is_free is None:
        if ev.price_min is not None:
            ev.is_free = (ev.price_max or ev.price_min) == 0
        elif text_says_free(ev.price_text) or text_says_free(ev.title):
            ev.is_free = True
        elif re.search(r"\b(suggested\s+donation|pay\s+what\s+you\s+(can|wish))\b",
                       f"{ev.price_text} {ev.description}", re.I):
            ev.is_free = True
        elif re.search(r"\bfree\b", ev.description[:400], re.I) and text_says_free(ev.description[:400]) \
                and not parse_prices(ev.description[:400]):
            ev.is_free = True
        elif parse_prices(ev.description[:600]) and not text_says_free(ev.description[:600]):
            vals = parse_prices(ev.description[:600])
            ev.price_min, ev.price_max = min(vals), max(vals)
            ev.is_free = False
        elif src.default_free is not None:
            ev.is_free = src.default_free
            ev.price_inferred = True
    if ev.is_free is True and ev.price_min not in (None, 0) and not text_says_free(ev.price_text):
        ev.is_free = False
    ev.price_type = "free" if ev.is_free is True else "paid" if ev.is_free is False else "unknown"
    if not ev.price_text:
        if ev.is_free:
            ev.price_text = "Free"
        elif ev.price_min is not None:
            ev.price_text = (f"${ev.price_min:,.0f}" if ev.price_max in (None, ev.price_min)
                             else f"${ev.price_min:,.0f}–${ev.price_max:,.0f}")

# --------------------------------------------------------------------------- categories

CATEGORIES: list[tuple[str, str]] = [
    ("Music", r"\b(concert|live music|band|dj\b|djs|symphony|orchestra|jazz|blues|bluegrass|hip[- ]hop|rap\b|rock\b|punk|"
              r"metal|edm|techno|house music|singer|songwriter|acoustic|choir|chorale|tour\b|album|open mic|karaoke|"
              r"music|quartet|ensemble|opera|recital|rave|bass\b|dubstep|funk|soul|reggae|country|folk|indie)"),
    ("Comedy", r"\b(comedy|comedian|stand[- ]up|improv|roast|funny|laugh|sketch)"),
    ("Theatre & Dance", r"\b(theatre|theater|musical|play\b|broadway|ballet|dance|nutcracker|drag|burlesque|cabaret|"
                        r"circus|performance|vaudeville|stage)"),
    ("Arts & Exhibits", r"\b(art\b|arts\b|artist|exhibit|exhibition|gallery|museum|painting|sculpture|photography|"
                        r"craft|maker|workshop|pottery|ceramic|first friday|art walk|mural|design)"),
    ("Film", r"\b(film|movie|cinema|screening|documentary|sie filmcenter)"),
    ("Food & Drink", r"\b(food|drink|beer|brew|wine|cocktail|tasting|dinner|brunch|happy hour|chef|cooking|"
                     r"culinary|taco|pizza|coffee|whiskey|spirits|cider|taproom|brewery|supper|feast)"),
    ("Sports", r"\b(nuggets|avalanche|broncos|rockies|rapids|mammoth|pioneers|game\b|vs\.?|match\b|tournament|"
               r"race\b|marathon|5k|10k|hockey|basketball|football|baseball|soccer|wrestling|boxing|ufc|rodeo)"),
    ("Outdoors & Fitness", r"\b(hike|hiking|run club|yoga|fitness|bike|cycling|climb|walk\b|walking tour|outdoor|"
                           r"trail|garden|nature|bird|ski|snowshoe|park\b|workout|pilates)"),
    ("Family & Kids", r"\b(kids|children|family|families|storytime|story time|toddler|baby|teen|youth|santa|"
                      r"all ages|puppet|lego|zoo|butterfl)"),
    ("Learning & Talks", r"\b(lecture|talk\b|talks\b|class|course|seminar|webinar|lesson|panel|author|book|reading|"
                         r"discussion|tech help|esl|citizenship|learn|education|science|history)"),
    ("Community", r"\b(community|volunteer|meetup|meet-up|networking|fundraiser|benefit|charity|social|club\b|"
                  r"support group|rally|protest|activism|town hall|lgbtq|pride|mixer|toy drive)"),
    ("Markets & Festivals", r"\b(market|festival|fest\b|fair\b|bazaar|pop[- ]up|christkindl|craft fair|vendors|"
                            r"flea|expo|convention|parade)"),
    ("Nightlife", r"\b(party|nightclub|club night|dance party|bar crawl|pub crawl|after ?party|late night|lounge|"
                  r"silent disco|21\+)"),
    ("Holiday", r"\b(holiday|christmas|xmas|hanukkah|chanukah|kwanzaa|new year|nye|thanksgiving|halloween|winter "
                r"solstice|zoo lights|blossoms of light|ugly sweater|krampus|menorah|carol)"),
    ("Tech & Business", r"\b(startup|entrepreneur|business|tech\b|technology|coding|developer|ai\b|career|"
                        r"job fair|career fair|investor|marketing|crypto)"),
    ("Wellness", r"\b(meditation|wellness|mindful|healing|sound bath|breathwork|mental health|reiki)"),
]
_CAT_RES = [(name, re.compile(rx, re.I)) for name, rx in CATEGORIES]

# map raw source categories to ours
CAT_ALIASES = {
    "music": "Music", "live music": "Music", "concerts": "Music", "concert": "Music",
    "comedy": "Comedy", "arts & culture": "Arts & Exhibits", "art": "Arts & Exhibits", "arts": "Arts & Exhibits",
    "film": "Film", "tv & film": "Film", "food & drink": "Food & Drink", "sports": "Sports",
    "sports & fitness": "Sports", "theatre & performing arts": "Theatre & Dance", "theatre": "Theatre & Dance",
    "theater": "Theatre & Dance", "dance": "Theatre & Dance", "family": "Family & Kids", "kids": "Family & Kids",
    "family-friendly": "Family & Kids", "community": "Community", "holiday": "Holiday", "festival": "Markets & Festivals",
    "festivals": "Markets & Festivals", "nightlife": "Nightlife", "education": "Learning & Talks",
    "karaoke/trivia/open mics": "Nightlife", "protests, activism & community": "Community",
    "happy hours/deals": "Food & Drink", "cannabis": "Nightlife", "musical": "Theatre & Dance",
}


def classify_categories(ev: Event, src: Source) -> None:
    cats: list[str] = []
    for raw in ev.categories + ev.tags:
        mapped = CAT_ALIASES.get(str(raw).strip().lower())
        if mapped and mapped not in cats:
            cats.append(mapped)
    title_hay = f"{ev.title} {ev.venue}"
    desc_hay = ev.description[:500]
    for name, rx in _CAT_RES:
        if name in cats:
            continue
        if rx.search(title_hay):
            cats.append(name)
    if len(cats) < 2:
        for name, rx in _CAT_RES:
            if name not in cats and len(rx.findall(desc_hay)) >= 2:
                cats.append(name)
    for d in src.default_categories:
        if d not in cats:
            cats.append(d)
    ev.categories = cats[:4] or ["Other"]

# --------------------------------------------------------------------------- dedup

_STOP = re.compile(r"\b(the|a|an|and|with|w|feat|ft|featuring|presents|live|at|in|tickets|denver|co)\b")


def dedupe_key(ev: Event) -> str:
    t = ev.title.lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.split(r"\s+(?:w/|with|feat\.?|ft\.?|\+|featuring|-|–|:|\|)\s+", t)[0]
    t = _STOP.sub(" ", t)
    t = re.sub(r"[^a-z0-9]", "", t)[:28]
    return f"{t}|{ev.start.date().isoformat()}"


def completeness(ev: Event) -> int:
    return sum(bool(x) for x in (ev.description, ev.image, ev.venue, ev.address, ev.price_type != "unknown",
                                 ev.price_min is not None, ev.ticket_url, ev.lat, ev.neighborhood)) \
        + (2 if ev.source_id else 0)


def merge_duplicates(events: Iterable[Event], priority: dict[str, int]) -> list[Event]:
    groups: dict[str, list[Event]] = {}
    for ev in events:
        groups.setdefault(dedupe_key(ev), []).append(ev)
    out = []
    for group in groups.values():
        # venue-specific sources beat aggregators; then richest record wins
        group.sort(key=lambda e: (priority.get(e.source, 0), completeness(e)), reverse=True)
        best = group[0]
        seen = {best.source}
        for other in group[1:]:
            for f in ("description", "image", "address", "neighborhood", "ticket_url", "venue", "age_restriction"):
                if not getattr(best, f) and getattr(other, f):
                    setattr(best, f, getattr(other, f))
            if best.lat is None and other.lat is not None:
                best.lat, best.lng = other.lat, other.lng
            if (best.price_type == "unknown" or best.price_inferred) and other.price_type != "unknown" \
                    and not other.price_inferred:
                best.price_type, best.is_free, best.price_inferred = other.price_type, other.is_free, False
                best.price_min, best.price_max = other.price_min, other.price_max
                best.price_text = other.price_text
            if best.end is None and other.end is not None:
                best.end = other.end
            for c in other.categories:
                if c not in best.categories and len(best.categories) < 4 and c != "Other":
                    best.categories.append(c)
            if other.source not in seen:
                seen.add(other.source)
                best.also_on.append({"source": other.source, "url": other.url})
        if "Other" in best.categories and len(best.categories) > 1:
            best.categories.remove("Other")
        out.append(best)
    return out
