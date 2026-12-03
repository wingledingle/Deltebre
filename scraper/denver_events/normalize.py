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
    return dt.astimezone(TZ).replace(microsecond=0)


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
    s = _TAG_RE.sub(" ", s)          # entity-encoded tags ("&lt;/p&gt;") only appear after unescaping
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
    if len(out) >= 2 and out[-1].upper() in ("CO", "COLORADO") and re.search(r"\b(CO|Colorado)\b", out[-2], re.I):
        out.pop()
    for i, p in enumerate(out):       # "…, CO 80202, United States, Denver CO": nothing useful after state + ZIP
        if re.fullmatch(r"(?:CO|Colorado)\s+\d{5}(?:-\d{4})?", p, re.I):
            out = out[: i + 1]
            break
    return ", ".join(out)


def clean_title(s: str) -> str:
    s = clean_text(s, 300).replace("\n", " ")
    s = re.sub(r"\(\d+\+? going\)|\*{2,}|\[\s*\]", " ", s)          # "(30+ going)", "**FRIDAY**"
    s = re.sub(r"\s+", " ", s).strip(" -|•*")
    return s

# --------------------------------------------------------------------------- price

_PRICE_RE = re.compile(r"\$\s?(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)")
_FREE_RE = re.compile(
    r"\b(free(?:\s+(?:admission|entry|event|show|to\s+attend|and\s+open|for\s+all|of\s+charge))?|no\s+cover|"
    r"no\s+charge|complimentary|gratis)\b|\$0(?:\.00)?(?![\d.])|^\s*free\s*$", re.I)
_NOT_FREE_CONTEXT = re.compile(
    r"free\s+(?:parking|shipping|drink|wifi|wi-fi|refill|gift|t-shirt|tee|beer|with|for\s+members|for\s+kids|"
    r"for\s+children|under|ages)|gluten[- ]free|sugar[- ]free|alcohol[- ]free|smoke[- ]free|free\s+agent|"
    r"free[- ]?style|free\s+spirit|free\s+fall|free\s+throw|freebird|free\s+jazz|hands[- ]free|"
    # a discount for some people, not a free event: "Portal Pass holders enjoy FREE ENTRY"
    r"\b(?:members?|(?:pass |season )?holders?|subscribers?|kids|children|seniors?|students?|veterans?|babies)"
    r"(?:\s+[\w-]+){0,3}?\s+(?:get|gets|enjoy|enjoys|receive|receives|are|is|go|get in)\s+(?:in\s+)?free\b(?:\s+(?:entry|admission))?", re.I)


_RANGE_TAIL = re.compile(r"\s*(?:–|—|-|to)\s*(\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?)\b(?!\s*(?:%|am|pm|a\.m|p\.m|min|hour))", re.I)


def parse_prices(text: str) -> list[float]:
    vals = []
    for m in _PRICE_RE.finditer(text or ""):
        try:
            vals.append(float(m.group(1).replace(",", "")))
            tail = _RANGE_TAIL.match(text, m.end())
            if tail:
                vals.append(float(tail.group(1).replace(",", "")))
        except ValueError:
            pass
    return vals


def text_says_free(text: str) -> bool:
    if not text:
        return False
    cleaned = _NOT_FREE_CONTEXT.sub(" ", text)
    return bool(_FREE_RE.search(cleaned))


# Dollar amounts only count as ticket prices near ticket words, and never near drinks/food/fundraising words.
_TICKET_WORDS = re.compile(
    r"(tickets?|admission|entry|cost|price[sd]?|fees?|cover|registration|register|per person|/person|adults?|"
    r"general admission|\bga\b|members?|non-?members?|students?|seniors?|kids?|children|at the door|presale|"
    r"advance|day of|door|rsvp|class|session|workshop|seat|pricing|\bper\b|each|slot|package|\bpp\b|"
    r"^\s*/\s*\d*\s*(min|minutes?|hours?|hr|person|session|class|night|day|week|ticket|couple|family)\b|"
    r"\(\s*$)", re.I | re.M)
_NOT_TICKET_WORDS = re.compile(
    r"(million|billion|thousand|\bk\b|raise[ds]?|goal|donat\w*|fund\w*|match\w*|grant|mimosas?|drinks?|beers?|"
    r"cocktails?|wines?|shots?|pints?|food|menu|specials?|happy hour|bottomless|brunch items?|\boff\b|discount|"
    r"save|savings|value|worth|gift cards?|merch\w*|parking|deposit|prize|jackpot|win\b|bar tab|credit|"
    r"exchange|refund|cancell?ation|change fee|service fee|processing|transfer|late fee|rescheduling|upgrade|"
    r"surcharge|under 21|under-21|minors?|age fee|\bvouchers?\b|\bpurchases?\b|\bretail\b|\bshop(?:s|ping)?\b|\bproducts?\b)", re.I)
_FREE_CUES = re.compile(
    r"(free and open to (the )?(public|all|everyone)|free to attend|free admission|admission is free|"
    r"entry is free|free entry|free event|this event is free|free of charge|no cost|no charge|no cover|"
    r"complimentary admission|free for (all|everyone)|festivities are free|always free|is free\b|"
    r"\ba free\b(?:,?\s+[\w-]+){0,3}\s+(experience|event|concert|show|celebration|festival|party|workshop|class|"
    r"screening|program|performance|activity|gathering)|rsvp for free|free (concert|show|screening|community event|"
    r"family event|outdoor (concert|movie)|performance)|(?:21\+|18\+|all ages)\s*[|·•\-–]?\s*free\b|"
    r"\bfree\s*[|·•\-–]?\s*(?:21\+|18\+|all ages)|\bfree every\b|\bfree (?:weekly|nightly|monthly)\b|"
    r"\bno tickets? (?:needed|required)\b)", re.I)
_PAID_CUES = re.compile(
    r"(prices? vary|tickets? (are |is )?required|purchase (your |a )?tickets?|buy (your )?tickets?|"
    r"tickets? (are |go |now )?on sale|tickets? available|included with (museum |general |zoo |paid )?admission|"
    r"with (paid |general )?admission|registration fee|ticketed (event|exhibition|experience)|ticket tiers?|"
    r"admission (fee|required|applies)|with the purchase of (your |a )?tickets?|timed[- ]entry tickets?|"
    r"select (?:a |your )?[\w -]{0,25}tickets?|general admission tickets?|\bga tickets?)", re.I)
_PWYW = re.compile(r"(donations? at the door|(?:entry|admission) is (?:by )?(?:a )?donation|sliding[\s-]scale|suggest(?:ed)?\s+(?:minimum\s+|an?\s+)?(?:\$\d+\s+)?donation|donation[- ]based|pay[\s-]+what[\s-]+you[\s-]+(can|wish|want)|name your (own )?price|"
                   r"sliding scale|by donation)", re.I)


def ticket_amounts(text: str) -> list[float]:
    out = []
    for m in _PRICE_RE.finditer(text or ""):
        before = text[max(0, m.start() - 45): m.start()]
        after = text[m.end(): m.end() + 35]
        # context stays within the amount's own sentence ("$45. Date exchanges cost $5" are two statements)
        before = re.split(r"[.!?;]\s", before)[-1]
        after = re.split(r"[.!?;](?=\s|$)", after)[0]
        if _NOT_TICKET_WORDS.search(before + " " + after) or re.match(r"\s*(m|mm|k|b)\b", after, re.I):
            continue
        if not (_TICKET_WORDS.search(before + " " + after) or before.rstrip().endswith("(")):
            continue
        try:
            out.append(float(m.group(1).replace(",", "")))
            tail = _RANGE_TAIL.match(text, m.end())
            if tail:
                out.append(float(tail.group(1).replace(",", "")))
        except ValueError:
            pass
    return [v for v in out if v < 5000]


def price_evidence(text: str):
    """('free', None) | ('paid', (lo, hi) or None) | ('pwyw', None) | None from free-form text."""
    if not text:
        return None
    if _PWYW.search(text):
        return ("pwyw", None)
    amounts = ticket_amounts(text)
    free = _FREE_CUES.search(_NOT_FREE_CONTEXT.sub(" ", text))
    if free and not amounts:
        return ("free", None)
    if amounts:
        return ("paid", (min(amounts), max(amounts)))
    if _PAID_CUES.search(text):
        return ("paid", None)
    return None


def classify_price(ev: Event, src: Source) -> None:
    """Decide free / paid / unknown using explicit data first, then text cues, then source defaults."""
    if ev.price_text and re.search(r"\$\s?\d+(?:\.\d\d)?\s*off\b|\buse code\b|\bpromo(?: code)?\b|\bcoupon\b|"
                                   r"\d+%\s*off\b", ev.price_text, re.I):
        ev.price_text = ""          # "Use code dostuff for $10 off" is a promotion, not the price
    if ev.price_text and ev.price_min is None:
        vals = parse_prices(ev.price_text)
        if vals:
            ev.price_min, ev.price_max = min(vals), max(vals)
    if ev.is_free is None:
        if ev.price_min is not None and (ev.price_max or ev.price_min) == 0 and \
                _PAID_CUES.search(ev.description or "") and not _FREE_CUES.search(ev.description or ""):
            ev.is_free, ev.price_min, ev.price_max, ev.price_inferred = False, None, None, True
        elif ev.price_min is not None:
            ev.is_free = (ev.price_max or ev.price_min) == 0
        elif text_says_free(ev.price_text) or text_says_free(ev.title):
            ev.is_free = True
        elif re.search(r"\bfree\s+(?:to|for)\s+(?:\w+\s+){0,3}(students|members|kids|children|seniors|staff|veterans)\b",
                       f"{ev.price_text} {ev.description}", re.I) and parse_prices(ev.description[:800]):
            vals = parse_prices(ev.description[:800])          # "FREE to MSU students… Public: $12"
            ev.price_min, ev.price_max, ev.is_free = min(vals), max(vals), False
            ev.price_text = ev.price_text or f"${min(vals):g}+ (free for some groups)"
        elif (evd := price_evidence(f"{ev.title}. {ev.price_text}. {ev.description}")) is not None:
            kind, rng = evd
            if kind == "pwyw":
                ev.is_free, ev.price_text = True, ev.price_text or "Pay what you wish"
            elif kind == "free":
                ev.is_free = True
            else:
                ev.is_free = False
                if rng:
                    ev.price_min, ev.price_max = rng
                else:
                    ev.price_inferred = True     # "tickets required" / "prices vary": paid, amount not stated
                    if re.search(r"prices? vary", ev.description, re.I):
                        ev.price_text = ev.price_text or "Prices vary"
                    elif re.search(r"included with .{0,15}admission|with (paid |general )?admission", ev.description, re.I):
                        ev.price_text = ev.price_text or "Included with admission"
        elif src.default_free is not None and not (
                src.default_free and re.search(r"\b(banquet|gala|fundraiser|benefit dinner|luncheon|dinner party)\b",
                                               ev.title, re.I)):
            ev.is_free = src.default_free     # (a banquet is never "probably free")
            ev.price_inferred = True
    if ev.is_free is None and any(str(c).strip().lower() in ("free event", "free events", "free") for c in ev.categories + ev.tags):
        ev.is_free = True    # the source files it under a "Free" category
    if ev.is_free is True and ev.price_min not in (None, 0) and not text_says_free(ev.price_text) \
            and not re.search(r"\bfree (day|admission|entry|event|night|show|concert)\b|^free\b", ev.title, re.I):
        ev.is_free = False
    if ev.is_free is False and re.search(r"\bfree (day|admission|entry)\b", ev.title, re.I):
        ev.is_free, ev.price_min, ev.price_max, ev.price_text = True, None, None, "Free admission"
    ev.price_type = "free" if ev.is_free is True else "paid" if ev.is_free is False else "unknown"
    if ev.price_min is not None and ev.price_max is not None and abs(ev.price_max - ev.price_min) < 0.01:
        ev.price_max = ev.price_min
        if re.fullmatch(r"\$?[\d.,]+\s*[–-]\s*\$?[\d.,]+", ev.price_text or ""):
            ev.price_text = ""
    if not ev.price_text:
        if ev.is_free:
            ev.price_text = "Free"
        elif ev.price_min is not None:
            r = lambda v: f"${int(v + 0.5):,}"  # noqa: E731 - half-up, same as JavaScript Math.round
            ev.price_text = (r(ev.price_min) if ev.price_max in (None, ev.price_min)
                             else f"{r(ev.price_min)}–{r(ev.price_max)}")

# --------------------------------------------------------------------------- categories

CATEGORIES: list[tuple[str, str]] = [
    ("Fandom & Cons", r"\b(anime|manga|cosplay|otaku|comic[- ]?con|comics?\b|graphic novels?|fan ?expo|fan ?con|fandom|"
                      r"sci-?fi|science fiction|speculative fiction|fantasy|star wars|star trek|doctor who|harry potter|"
                      r"tolkien|lord of the rings|pok[eé]mon|dungeons|d ?& ?d\b|tabletop|board ?games?|ttrpg|rpg\b|"
                      r"warhammer|magic: the gathering|\bmtg\b|retro gam\w*|video ?games?|esports|arcade|pinball|"
                      r"lan party|\w+con\s+\d+|nan desu kan|milehicon|furr(y|ies)\b|furcon|"
                      r"steampunk|renaissance (faire|festival)|ren ?faire|larp|cyberpunk|geek|nerd|kaiju|k-?pop|j-?pop|"
                      r"vtuber|ghibli|gundam|horror (con|fest|film fest)|sideshow)"),
    ("Scenes & Subcultures", r"\b(goth(ic)?\b|darkwave|post-?punk|punk|emo\b|emo nite|metal(?! shop)\b|metalcore|"
                             r"hardcore|deathcore|doom|drag (queen|king|show|brunch|bingo|race)|\bdrag\b|burlesque|"
                             r"cabaret|kink|fetish|leather|bdsm|witch\w*|pagan|occult|tarot|oracle|tattoo|rockabilly|"
                             r"psychobilly|swing dance|\bska\b|rave\b|queer|lgbtq\+?|pride\b|skate|lowrider|"
                             r"car meet|vinyl|record fair|zine)"),
    ("Music", r"\b(concert|live music|band\b|dj\b|djs|symphony|orchestra|jazz|blues|bluegrass|hip[- ]hop|rap\b|rock\b|punk|"
              r"metal|edm|techno|house music|singer|songwriter|acoustic|choir|chorale|tour\b|album|open mic|karaoke|"
              r"music|quartet|ensemble|opera|recital|rave|bass\b|dubstep|funk|soul|reggae|country|folk|indie)"),
    ("Comedy", r"\b(comedy|comedian|stand[- ]up|improv|roast|funny|laugh|sketch)"),
    ("Theatre & Dance", r"\b(theatre|theater|musical\b|broadway|ballet|dance\b|dancers|nutcracker|drag (show|brunch|queen|bingo)|"
                        r"burlesque|cabaret|circus|vaudeville|a christmas carol|shakespeare|opera\b)"),
    ("Arts & Exhibits", r"\b(art\b|arts\b|artist|exhibit|exhibition|gallery|museum|painting|sculpture|photography|"
                        r"craft|maker|workshop|pottery|ceramic|first friday|art walk|mural|design)"),
    ("Film", r"\b(film|movie|cinema|screening|documentary|sie filmcenter)"),
    ("Food & Drink", r"\b(food|drink|beer|brew|wine|cocktail|tasting|dinner|brunch|happy hour|chef|cooking|"
                     r"culinary|taco|pizza|coffee|whiskey|spirits|cider|taproom|brewery|supper|feast)"),
    ("Sports", r"\b(nuggets|avalanche|broncos|rockies|rapids|mammoth|pioneers|watch party|tournament|"
               r"marathon|5k|10k|hockey|basketball|football|baseball|soccer|wrestling|boxing|ufc|rodeo|stock show)"),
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
_CAT_NAMES = {name for name, _ in CATEGORIES} | {"Holiday", "Tech & Business", "Wellness", "Other"}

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
        mapped = CAT_ALIASES.get(str(raw).strip().lower()) or (raw if raw in _CAT_NAMES else None)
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

_STOP = re.compile(r"\b(the|a|an|and|with|w|feat|ft|featuring|presents?|presented|by|live|at|in|tickets?|denver|co|"
                   r"colorado|show|concert|event|tour|night|edition|annual|\d{4})\b")
_GENERIC_VENUE = re.compile(r"\b(the|denver|co|colorado|downtown|theatre|theater|hall|room|bar|cafe|lounge|"
                            r"center|centre|venue|location|tba|tbd|online)\b")


_TITLE_NOISE = [
    (re.compile(r"^(?:19|20)\d\d\s+(?=[A-Za-z])"), ""),
    (re.compile(r"^.{3,60}?\s+presents?\b:?\s+(?=\S)", re.I), ""),
    (re.compile(r"\s+@\s+.*$"), " "),
    (re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"), " "),
    (re.compile(r",?\s*\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?\b", re.I), " "),
    (re.compile(r"\s+(?:mondays|tuesdays|wednesdays|thursdays|fridays|saturdays|sundays)\s*$", re.I), ""),
]


def _strip_title_noise(title: str) -> str:
    t = title
    for rx, rep in _TITLE_NOISE:
        u = rx.sub(rep, t).strip()
        if len(re.sub(r"[^a-z0-9]", "", u.lower())) >= 4:
            t = u
    return t


def norm_title(title: str) -> str:
    t = _strip_title_noise(title).lower().replace("&", " and ")
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.sub(r"\b(v|vs|versus)\b\.?", " vs ", t)
    t = re.sub(r"\s+(?:w/|with|feat\.?|ft\.?|\+|featuring|–|—|\|)\s+.*$", " ", t)
    t = re.sub(r"\s+-\s+(?!.*\bvs\b).*$", " ", t)        # "Artist - Tour Name" -> "Artist"
    t = re.sub(r"\btickets?\b", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def _full_norm(title: str) -> str:
    t = re.sub(r"\b(v|vs|versus)\b\.?", " vs ", title.lower().replace("&", " and "))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def dedupe_key(ev: Event) -> str:
    t = _STOP.sub(" ", norm_title(ev.title))
    t = re.sub(r"[^a-z0-9]", "", t)[:28]
    return f"{t}|{ev.start.date().isoformat()}"


def _venue_tokens(v: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _GENERIC_VENUE.sub(" ", (v or "").lower())) if len(w) > 2}


# Former names and rooms inside a venue, so "Pepsi Center" == "Ball Arena" and "Campground" == "Larimer Lounge"
VENUE_ALIASES = {
    "pepsi center": "ball arena", "pepsi center arena": "ball arena", "ball arena denver": "ball arena",
    "sports authority field at mile high": "empower field at mile high", "broncos stadium at mile high": "empower field at mile high",
    "empower field": "empower field at mile high", "mile high stadium": "empower field at mile high",
    "campground": "larimer lounge", "treehouse": "larimer lounge", "the treehouse": "larimer lounge",
    "the campground": "larimer lounge", "cervantes other side": "cervantes masterpiece ballroom",
    "cervantes' other side": "cervantes masterpiece ballroom", "cervantes' masterpiece ballroom": "cervantes masterpiece ballroom",
    "magness arena": "magness arena", "dcpa": "denver performing arts complex",
}


def canonical_venue(v: str) -> str:
    k = re.sub(r"\s+", " ", (v or "").lower().replace("–", "-")).strip(" -")
    k = re.sub(r"\s*-\s*(denver|co)$", "", k)
    return VENUE_ALIASES.get(k, k)


def address_key(addr: str) -> str:
    """'2501 Dallas Street, Aurora' -> '2501 dallas' (street number + first street word)."""
    m = re.match(r"\s*(\d{2,6})\s+(?:[NSEW]\.?\s+)?([A-Za-z0-9]+)", addr or "")
    return f"{m.group(1)} {m.group(2).lower()}" if m else ""


def venues_compatible(a: Event, b: Event) -> bool:
    if canonical_venue(a.venue) == canonical_venue(b.venue):
        return True
    if address_key(a.address) and address_key(a.address) == address_key(b.address):
        return True     # "Cheluna Brewing" inside "Stanley Marketplace": one building, two names
    ta, tb = _venue_tokens(canonical_venue(a.venue)), _venue_tokens(canonical_venue(b.venue))
    if not ta or not tb:
        return True
    if ta & tb:
        return True
    if a.lat and b.lat and a.lng and b.lng:   # same spot, different names
        return abs(a.lat - b.lat) < 0.002 and abs(a.lng - b.lng) < 0.002
    return False


def times_compatible(a: Event, b: Event) -> bool:
    if a.all_day or b.all_day:
        return True
    return abs((a.start - b.start).total_seconds()) <= 45 * 60


def title_similar(a: Event, b: Event) -> bool:
    from difflib import SequenceMatcher
    ta, tb = norm_title(a.title), norm_title(b.title)
    if not ta or not tb:
        return False
    if ta == tb:
        return True
    short, long_ = sorted((ta, tb), key=len)
    if len(short) >= 8 and long_.startswith(short):
        return True
    wa, wb = set(ta.split()), set(tb.split())
    if wa and wb and len(wa & wb) / min(len(wa), len(wb)) >= 0.85 and min(len(wa), len(wb)) >= 2:
        return True
    if SequenceMatcher(None, ta, tb).ratio() >= 0.82:
        return True
    # "The Nutcracker" vs "Colorado Ballet - The Nutcracker": every significant word of one title in the other
    fa = set(_STOP.sub(" ", _full_norm(a.title)).split())
    fb = set(_STOP.sub(" ", _full_norm(b.title)).split())
    small, big = sorted((fa, fb), key=len)
    return bool(small) and small <= big and sum(len(w) for w in small) >= 6


def _sports_title(t: str) -> bool:
    return bool(re.search(r"\b(nuggets|avalanche|broncos|rockies|rapids|pioneers)\b.*\bvs?\b|\bvs?\b.*\b(nuggets|avalanche|broncos|rockies|rapids|pioneers)\b", t, re.I))


def _generic(t: str) -> bool:
    return len([w for w in _STOP.sub(" ", norm_title(t)).split() if len(w) > 2]) < 3


_PLACE_WORDS = re.compile(
    r"\b(downtown|lodo|rino|highlands?|lohi|uptown|capitol hill|cherry creek|wash park|baker|five points|"
    r"aurora|lakewood|englewood|littleton|arvada|westminster|thornton|golden|wheat ridge|edgewater|"
    r"commerce city|centennial|greenwood village|broomfield|morrison|northglenn|parker|lone tree|"
    r"highlands ranch|castle rock|boulder|stapleton|central park|lowry|belmar|tennyson|south broadway)\b", re.I)


def _places(e: Event) -> set:
    return {m.lower() for m in _PLACE_WORDS.findall(f"{e.title} {e.venue}")}


def is_duplicate(a: Event, b: Event) -> bool:
    pa, pb = _places(a), _places(b)
    if pa and pb and not (pa & pb):
        return False   # same chain/series, different locations
    if a.source == b.source and a.source_id and b.source_id and a.source_id != b.source_id:
        # one source listing two distinct occurrences — unless it's a double-post of the identical listing
        if a.start != b.start or a.all_day or b.all_day:
            return False
        ta, tb = norm_title(a.title), norm_title(b.title)
        short, long_ = sorted((ta, tb), key=len)
        from difflib import SequenceMatcher
        same_title = bool(short) and (ta == tb or (len(short) >= 6 and long_.startswith(short))
                                      or SequenceMatcher(None, ta, tb).ratio() >= 0.9 or _word_overlap(a, b))
        same_place = bool(a.venue or a.address) and (
            canonical_venue(a.venue) == canonical_venue(b.venue)
            or (address_key(a.address) and address_key(a.address) == address_key(b.address)))
        return same_title and same_place
    # Same exact start and near-identical title: the same event even if the venue names disagree
    if not a.all_day and not b.all_day and abs((a.start - b.start).total_seconds()) <= 600:
        from difflib import SequenceMatcher
        specific = len([w for w in _STOP.sub(" ", norm_title(a.title)).split() if len(w) > 2]) >= 3
        if specific and SequenceMatcher(None, norm_title(a.title), norm_title(b.title)).ratio() >= 0.9 \
                and (venues_compatible(a, b) or _sports_title(a.title)):
            return True   # e.g. "Avalanche v Stars" at "Pepsi Center" vs "Ball Arena"
    if not a.all_day and not b.all_day and a.start == b.start and a.source != b.source and \
            _full_norm(_strip_title_noise(a.title)) == _full_norm(_strip_title_noise(b.title)) and \
            len([w for w in _STOP.sub(" ", _full_norm(_strip_title_noise(a.title))).split() if len(w) > 2]) >= 3 and \
            a.lat and b.lat and a.lng and b.lng and abs(a.lat - b.lat) < 0.009 and abs(a.lng - b.lng) < 0.012:
        return True    # "Stockyards Beef Festival" at "National Western Complex" / "Stockyards Event Center"
    if not a.all_day and not b.all_day and abs((a.start - b.start).total_seconds()) <= 600 and \
            address_key(a.address) and address_key(a.address) == address_key(b.address) and _word_overlap(a, b):
        return True    # "Mini Money Holiday Market Launchpad" / "Mini Money Holiday Market: Shop Gifts …", 1035 Osage
    if not venues_compatible(a, b):
        return False   # e.g. two different "Trivia Night"s on the same day
    if _same_listing_other_time(a, b) or _headliner_match(a, b):
        return True
    if not a.all_day and not b.all_day and abs((a.start - b.start).total_seconds()) <= 600 \
            and a.venue and b.venue and _word_overlap(a, b):
        return True    # "Krueger Brothers Sextet" vs "Jazz 404 - Krueger Brothers Quartet", same room, same minute
    if bool(a.venue) != bool(b.venue) and (_generic(a.title) or _generic(b.title)) and \
            (a.all_day or b.all_day or abs((a.start - b.start).total_seconds()) > 600):
        return False   # a venue-less "Open Mic" would otherwise match every open mic in town
    if dedupe_key(a) == dedupe_key(b):
        if times_compatible(a, b) or a.ongoing_hint or b.ongoing_hint:
            return True
        return _same_listing_other_time(a, b)
    if (not a.venue or not b.venue) and not (dedupe_key(a) == dedupe_key(b)):
        from difflib import SequenceMatcher
        if SequenceMatcher(None, norm_title(a.title), norm_title(b.title)).ratio() < 0.9:
            return False    # without a venue to confirm it, only near-identical titles count
    return times_compatible(a, b) and title_similar(a, b) and (
        bool(_venue_tokens(canonical_venue(a.venue)) & _venue_tokens(canonical_venue(b.venue)))
        or canonical_venue(a.venue) == canonical_venue(b.venue) or not (a.venue and b.venue))


_AGGREGATORS = {"do303", "westword", "eventbrite", "allevents", "meetup", "visitdenver"}


def _same_listing_other_time(a: Event, b: Event) -> bool:
    """The identical title at the same place on the same day, listed at different times by two sources:
    doors vs show (7 pm / 8 pm), or an aggregator's wrong time vs the venue's own calendar."""
    if a.source == b.source or a.all_day or b.all_day or not (a.venue and b.venue):
        return False
    if _full_norm(a.title) != _full_norm(b.title) and _full_norm(_strip_title_noise(a.title)) != \
            _full_norm(_strip_title_noise(b.title)):
        return False
    gap = abs((a.start - b.start).total_seconds())
    if gap <= 2 * 3600 - 1:
        return True
    if _generic(a.title):
        return False
    # a venue's own listing beats an aggregator's time, whatever the gap
    return (a.source in _AGGREGATORS) != (b.source in _AGGREGATORS)


_WEAK_WORDS = {"night", "live", "music", "show", "party", "event", "holiday", "christmas", "presented", "presents",
               "with", "from", "denver", "colorado", "annual", "tickets", "brewing", "brewery", "company", "the", "and"}


def _word_overlap(a: Event, b: Event) -> bool:
    """At least two distinctive words shared, covering 60% of the shorter title's distinctive words."""
    def words(t):
        return {w for w in _STOP.sub(" ", _full_norm(t)).split()
                if len(w) > 3 and w not in _WEAK_WORDS and not w.isdigit()}
    wa, wb = words(a.title), words(b.title)
    shared = wa & wb
    return len(shared) >= 2 and len(shared) / max(1, min(len(wa), len(wb))) >= 0.6


def _headliner_match(a: Event, b: Event) -> bool:
    """'Beltran' (Westword, 6 pm doors) and 'Beltran, RED AXES' (Do303, 7 pm) at the Fillmore: one show."""
    if a.source == b.source or a.all_day or b.all_day or not (a.venue and b.venue):
        return False
    if abs((a.start - b.start).total_seconds()) > 2 * 3600 - 1:
        return False
    sa, sb = norm_title(a.title), norm_title(b.title)
    short, long_ = sorted((sa, sb), key=len)
    return len(short) >= 4 and (short == long_ or long_.startswith(short + " "))


def completeness(ev: Event) -> int:
    return sum(bool(x) for x in (ev.description, ev.image, ev.venue, ev.address, ev.price_type != "unknown",
                                 ev.price_min is not None, ev.ticket_url, ev.lat, ev.neighborhood,
                                 not ev.all_day)) + (2 if ev.source_id else 0)


def _absorb(best: Event, other: Event) -> None:
    for f in ("description", "image", "address", "neighborhood", "ticket_url", "venue", "age_restriction"):
        if not getattr(best, f) and getattr(other, f):
            setattr(best, f, getattr(other, f))
    if len(other.description) > len(best.description) * 2 and len(other.description) > 80:
        best.description = other.description
    if getattr(best, "generic_url", False) and other.url and not getattr(other, "generic_url", False):
        best.ticket_url = best.ticket_url or best.url
        best.url = other.url          # e.g. a team's season-schedule page -> this game's own page
        best.generic_url = False
    if best.lat is None and other.lat is not None:
        best.lat, best.lng = other.lat, other.lng
    if best.all_day and not other.all_day and best.start.date() == other.start.date():
        best.start, best.all_day = other.start, False
        if "doors" in other.tags and "doors" not in best.tags:
            best.tags.append("doors")     # the only time we have is when doors open
    elif "doors" in best.tags and not other.all_day and "doors" not in other.tags \
            and best.start.date() == other.start.date() and other.start > best.start:
        best.start = other.start          # aggregator gave doors time; this source has the show time
        best.tags.remove("doors")
        best.end = best.end if best.end and best.end > other.start else other.end
    # price: explicit evidence beats inference, inference beats unknown
    rank = lambda e: 0 if e.price_type == "unknown" else (1 if e.price_inferred else 2)  # noqa: E731
    if rank(other) > rank(best) or (rank(other) == rank(best) and best.price_min is None and other.price_min is not None
                                    and other.price_type == best.price_type):
        best.price_type, best.is_free, best.price_inferred = other.price_type, other.is_free, other.price_inferred
        best.price_min, best.price_max, best.price_text = other.price_min, other.price_max, other.price_text
    if best.end is None and other.end is not None and other.end > best.start and "no_end" not in best.tags:
        best.end = other.end
    for c in other.categories:
        if c not in best.categories and len(best.categories) < 4 and c != "Other":
            best.categories.append(c)


def merge_duplicates(events: Iterable[Event], priority: dict[str, int]) -> list[Event]:
    """Cluster same-day listings that describe the same event, keep the most authoritative record,
    fill its gaps from the others and remember every source in also_on."""
    by_day: dict[str, list[Event]] = {}
    for ev in events:
        ev.ongoing_hint = bool(ev.end and ev.end - ev.start > timedelta(days=1))
        by_day.setdefault(ev.start.date().isoformat(), []).append(ev)
    out: list[Event] = []
    for day_events in by_day.values():
        # cheap candidate blocking: exact key, or shared first significant title word
        n = len(day_events)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        blocks: dict[str, list[int]] = {}
        for i, ev in enumerate(day_events):
            words = [w for w in _STOP.sub(" ", norm_title(ev.title)).split() if len(w) > 2]
            for w in words[:6]:
                blocks.setdefault("w:" + w, []).append(i)
            blocks.setdefault("k:" + dedupe_key(ev), []).append(i)
            for vt in _venue_tokens(canonical_venue(ev.venue)):   # same venue, same day: always compare
                blocks.setdefault("v:" + vt, []).append(i)
            if address_key(ev.address):
                blocks.setdefault("a:" + address_key(ev.address), []).append(i)
        # Clusters are built around a representative (the most authoritative record first), and a record
        # joins only if it matches that representative. Union-find would chain A~B~C into one event even when
        # A and C are different events (an open mic at two venues bridged by a venue-less listing).
        cands: dict[int, set[int]] = {}
        for idxs in blocks.values():
            if len(idxs) > 60:
                continue  # too generic a word to be useful
            for x in idxs:
                cands.setdefault(x, set()).update(i for i in idxs if i != x)
        order = sorted(range(n), key=lambda i: (priority.get(day_events[i].source, 0), completeness(day_events[i])),
                       reverse=True)
        rep_of: dict[int, int] = {}
        for i in order:
            if i in rep_of:
                continue
            rep_of[i] = i
            for j in sorted(cands.get(i, ()), key=lambda j: (abs((day_events[j].start - day_events[i].start).total_seconds()),
                                                                order.index(j))):
                if j not in rep_of and is_duplicate(day_events[i], day_events[j]):
                    rep_of[j] = i
        for i, r in rep_of.items():
            parent[i] = r
        clusters: dict[int, list[Event]] = {}
        for i, ev in enumerate(day_events):
            clusters.setdefault(find(i), []).append(ev)
        for group in clusters.values():
            group.sort(key=lambda e: (priority.get(e.source, 0), completeness(e)), reverse=True)
            best = group[0]
            seen = {best.source}
            for other in group[1:]:
                _absorb(best, other)
                if other.source not in seen:
                    seen.add(other.source)
                    best.also_on.append({"source": other.source, "url": other.url})
            if "Other" in best.categories and len(best.categories) > 1:
                best.categories.remove("Other")
            best.price_type = "free" if best.is_free is True else "paid" if best.is_free is False else "unknown"
            out.append(best)
    return out


def _same_title(a: Event, b: Event) -> bool:
    """Stricter than title_similar: the one-day record may not add distinguishing words
    ("Blossoms of Light Sensory-Friendly Night" is its own event, not a copy of "Blossoms of Light")."""
    from difflib import SequenceMatcher
    ta = set(_STOP.sub(" ", _full_norm(a.title)).split())
    tb = set(_STOP.sub(" ", _full_norm(b.title)).split())
    extra = {w for w in (tb - ta) if len(w) > 2 and not w.isdigit()}
    return not extra or SequenceMatcher(None, _full_norm(a.title), _full_norm(b.title)).ratio() >= 0.9


def _sig_words(t: str) -> set:
    return {w for w in _STOP.sub(" ", _full_norm(_strip_title_noise(t))).split() if len(w) > 2}


def _same_show(run_title: str, title: str) -> bool:
    """Identical, or the same title behind a presenter: 'Colorado Ballet - The Nutcracker' / 'The Nutcracker'.
    Not 'DIVA Member Morning' for the exhibition 'DIVA'."""
    r, t = _full_norm(run_title), _full_norm(title)
    if r == t:
        return True
    m = re.match(r"^(.{3,60}?)\s+[-–—:]\s+(.+)$", title)
    return bool(m) and _full_norm(m.group(2)) == r


def drop_redundant_runs(events: list[Event], priority: dict[str, int]) -> list[Event]:
    """Visit Denver's 'The Nutcracker, Nov 28 – Dec 27' beside Do303's 'Colorado Ballet - The Nutcracker' on each
    performance night: keep the performances (they carry real times and links), fold the season card into them."""
    singles: dict[str, list[Event]] = {}
    for e in events:
        if not (e.end and e.end - e.start > timedelta(days=1)):
            for w in _sig_words(e.title):
                singles.setdefault(w, []).append(e)
    out = []
    for o in events:
        if not (o.end and o.end - o.start > timedelta(days=1)) or priority.get(o.source, 0) > 0:
            out.append(o)
            continue
        ow = _sig_words(o.title)
        if not ow:
            out.append(o)
            continue
        first = sorted(ow, key=len, reverse=True)[0]
        matches = [e for e in singles.get(first, []) if e is not o and o.start.date() <= e.start.date() <= o.end.date()
                   and _same_show(o.title, e.title) and venues_compatible(o, e) and e.venue and o.venue]
        days = {e.start.date() for e in matches}
        span_days = (o.end.date() - o.start.date()).days + 1
        if len(days) >= min(3, span_days):
            m = matches[0]
            if all(a["source"] != o.source for a in m.also_on) and m.source != o.source:
                m.also_on.append({"source": o.source, "url": o.url})
            continue
        out.append(o)
    return out


def absorb_into_ongoing(events: list[Event], priority: dict[str, int]) -> list[Event]:
    from difflib import SequenceMatcher
    """A one-day copy of an ongoing event (e.g. AllEvents' 'Zoo Lights' tonight vs Visit Denver's
    'Zoo Lights, Nov 20 – Jan 3') shows up twice. Fold such copies into the ongoing record."""
    ongoing = [e for e in events if e.end and e.end - e.start > timedelta(days=1)]
    if not ongoing:
        return events
    by_word: dict[str, list[Event]] = {}
    for o in ongoing:
        for w in set(_STOP.sub(" ", _full_norm(o.title)).split()):
            if len(w) > 3:
                by_word.setdefault(w, []).append(o)
    out = []
    for e in events:
        if e.end and e.end - e.start > timedelta(days=1):
            out.append(e)
            continue
        target = None
        words = {w for w in _STOP.sub(" ", _full_norm(e.title)).split() if len(w) > 3}
        for w in words:
            for o in by_word.get(w, []):
                both_placed = bool(o.venue) and bool(e.venue)
                near_same = SequenceMatcher(None, _full_norm(o.title), _full_norm(e.title)).ratio() >= 0.9
                if o.start.date() <= e.start.date() <= o.end.date() and venues_compatible(o, e) \
                        and (both_placed or near_same) and _same_title(o, e) \
                        and not (e.ticket_url and o.ticket_url and e.ticket_url != o.ticket_url and e.price_min):
                    target = o
                    break
            if target:
                break
        if target is None:
            out.append(e)
            continue
        if e.source != target.source and all(a["source"] != e.source for a in target.also_on):
            target.also_on.append({"source": e.source, "url": e.url})
        _absorb(target, e) if not target.description else None
    return out
