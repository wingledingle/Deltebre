"""Location helpers: keep events inside the Denver metro, and fill in neighborhoods."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from statistics import median
from typing import Iterable, Optional

from .models import Event

DOWNTOWN = (39.7392, -104.9903)
METRO_RADIUS_KM = 32          # Golden, Littleton, Westminster, Red Rocks in; Boulder (39 km) out
NEIGHBORHOOD_RADIUS_KM = 1.4

# Cities clearly outside the metro, used when an event has no coordinates.
OUTSIDE_CITIES = re.compile(
    r"\b(boulder|fort collins|ft\.? collins|colorado springs|aspen|winter park|keystone|breckenridge|vail|"
    r"estes park|loveland|longmont|greeley|pueblo|steamboat|telluride|durango|grand junction|nederland|lyons|"
    r"silverthorne|frisco|dillon|copper mountain|beaver creek|avon|glenwood springs|idaho springs|georgetown|"
    r"black hawk|central city|louisville|lafayette|superior|erie|berthoud|manitou springs|crested butte|"
    r"salida|buena vista|leadville|fraser|granby|evergreen|castle rock|monument)\b", re.I)

# Metro suburbs: shown as their own "neighborhood" label when nothing finer is known.
SUBURBS = ["Aurora", "Lakewood", "Englewood", "Littleton", "Arvada", "Westminster", "Thornton", "Golden",
           "Wheat Ridge", "Edgewater", "Commerce City", "Centennial", "Greenwood Village", "Broomfield", "Morrison",
           "Northglenn", "Federal Heights", "Glendale", "Sheridan", "Lone Tree", "Highlands Ranch", "Parker"]
_SUBURB_RE = re.compile(r"\b(" + "|".join(SUBURBS) + r")\b", re.I)


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def _coords(ev: Event) -> Optional[tuple[float, float]]:
    try:
        if ev.lat is None or ev.lng is None:
            return None
        lat, lng = float(ev.lat), float(ev.lng)
        if lat == 0 or lng == 0:
            return None
        return lat, lng
    except (TypeError, ValueError):
        return None


_CITY_RE = re.compile(r",\s*([A-Za-z .'-]{3,30}?),?\s*(?:CO|Colorado)\b(?:\s*,?\s*\d{5})?", re.I)


def address_city(address: str) -> str:
    """'200 E. South Boulder Road, Lafayette, CO, 80026' -> 'Lafayette'"""
    m = None
    for m in _CITY_RE.finditer(address or ""):
        pass
    return m.group(1).strip() if m else ""


def in_metro(ev: Event) -> bool:
    city = address_city(ev.address)
    # A stated city is more reliable than coordinates (some feeds geocode unknown venues to downtown Denver).
    if city and OUTSIDE_CITIES.fullmatch(city.lower()):
        return False
    if ev.neighborhood in ("Boulder", "Fort Collins", "Mountain Towns"):
        return False
    # an outside town named in the venue or title ("Breckenridge Distillery Christmas Pop-Up")
    if OUTSIDE_CITIES.search(f"{ev.venue} {ev.title}") and not re.search(r"\bdenver\b", ev.address, re.I) \
            and not _coords(ev):
        return False
    c = _coords(ev)
    if c:
        return km(c, DOWNTOWN) <= METRO_RADIUS_KM
    if city.lower() == "denver" or re.search(r"\bdenver\b", ev.address, re.I):
        return True
    return not OUTSIDE_CITIES.search(f"{ev.address} | {ev.neighborhood}")


def _venue_key(v: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (v or "").lower())[:40]


def enrich_neighborhoods(events: Iterable[Event]) -> int:
    """Learn neighborhood centroids and venue locations from events that have them,
    then fill neighborhood (and coordinates) for events that don't. Returns how many were filled."""
    events = list(events)
    pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    venue_loc: dict[str, tuple[float, float]] = {}
    venue_hood: dict[str, str] = {}
    from collections import Counter
    venue_addr: dict[str, Counter] = {}
    for ev in events:
        c = _coords(ev)
        vk = _venue_key(ev.venue)
        if vk and len(vk) > 4 and ev.address and re.match(r"\d", ev.address):
            venue_addr.setdefault(vk, Counter())[ev.address] += 1
        if c and vk and len(vk) > 4:
            venue_loc.setdefault(vk, c)
        if ev.neighborhood and vk and len(vk) > 4:
            venue_hood.setdefault(vk, ev.neighborhood)
        if c and ev.neighborhood and ev.neighborhood not in SUBURBS and km(c, DOWNTOWN) < 15:
            pts[ev.neighborhood].append(c)
    centroids = {h: (median(p[0] for p in ps), median(p[1] for p in ps)) for h, ps in pts.items() if len(ps) >= 3}
    filled = 0
    for ev in events:
        vk = _venue_key(ev.venue)
        if not ev.address and vk in venue_addr:
            ev.address = venue_addr[vk].most_common(1)[0][0]   # the street address other sources give this venue
        if not _coords(ev) and vk in venue_loc:
            ev.lat, ev.lng = venue_loc[vk]
        if ev.neighborhood:
            continue
        if vk in venue_hood:
            ev.neighborhood = venue_hood[vk]
            filled += 1
            continue
        c = _coords(ev)
        if c and centroids:
            name, d = min(((h, km(c, cc)) for h, cc in centroids.items()), key=lambda x: x[1])
            if d <= NEIGHBORHOOD_RADIUS_KM:
                ev.neighborhood = name
                filled += 1
                continue
        m = _SUBURB_RE.search(ev.address or "")
        if m:
            ev.neighborhood = next(s for s in SUBURBS if s.lower() == m.group(1).lower())
            filled += 1
    return filled
