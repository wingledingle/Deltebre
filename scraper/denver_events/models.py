"""Core data model shared by every adapter."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


@dataclass
class Event:
    """A normalized event. Adapters fill what they know; the pipeline fills the rest."""

    source: str                       # source key, e.g. "do303"
    title: str
    start: datetime                   # tz-aware (America/Denver)
    url: str = ""
    end: Optional[datetime] = None
    all_day: bool = False
    description: str = ""
    image: str = ""
    venue: str = ""
    address: str = ""
    neighborhood: str = ""
    lat: Optional[float] = None
    lng: Optional[float] = None
    price_min: Optional[float] = None
    price_max: Optional[float] = None
    price_text: str = ""
    is_free: Optional[bool] = None    # True / False / None (unknown)
    ticket_url: str = ""
    categories: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    source_id: str = ""               # stable id within the source if available
    age_restriction: str = ""
    price_inferred: bool = False      # True when free/paid is inferred (source default or weak evidence)

    # filled by pipeline
    id: str = ""
    price_type: str = "unknown"       # free | paid | unknown
    also_on: list[dict] = field(default_factory=list)
    ongoing_hint: bool = False

    def compute_id(self) -> str:
        basis = f"{self.source}|{self.source_id or self.url}|{self.title}|{self.start.isoformat()}"
        self.id = hashlib.sha1(basis.encode()).hexdigest()[:16]
        return self.id

    def to_row(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.isoformat()
        d["end"] = self.end.isoformat() if self.end else None
        return d


@dataclass
class Source:
    key: str
    name: str
    homepage: str
    adapter: str                      # adapter function name in registry
    platform: str                     # human label of the technique used
    kind: str = "venue"               # aggregator | venue | museum | library | sports | university | district
    config: dict = field(default_factory=dict)
    default_free: Optional[bool] = None
    default_categories: list[str] = field(default_factory=list)
    default_venue: str = ""
    default_address: str = ""
    seasonal: bool = False            # expected to be empty off-season
