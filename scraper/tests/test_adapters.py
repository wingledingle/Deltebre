"""Adapters against real pages captured in tests/fixtures (refresh with tests/make_fixtures.py).
If a site changes its markup, these fail loudly instead of the source silently returning nothing."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from denver_events.adapters import aggregators, base, platforms, venues
from denver_events.models import Source
from denver_events.normalize import TZ
from denver_events.sources import DENVER

FIX = Path(__file__).parent / "fixtures"


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes

    def get(self, url, params=None, **_):
        for frag, name in self.routes.items():
            if frag in url:
                return (FIX / name).read_text()
        raise AssertionError(f"unexpected fetch {url}")

    def json(self, url, **kw):
        return json.loads(self.get(url, **kw))


def ctx(routes, start=datetime(2026, 11, 30, tzinfo=TZ), days=60):
    return base.Ctx(http=FakeHttp(routes), start=start, end=start + timedelta(days=days))


def src(key):
    return next(s for s in DENVER if s.key == key)


def check_events(evs, n_min=1):
    assert len(evs) >= n_min, "parser found no events — has the site's markup changed?"
    for e in evs:
        assert e.title and len(e.title) > 2
        assert e.start.tzinfo is not None and 2026 <= e.start.year <= 2028
        assert e.url.startswith("http")
    return evs


def test_rhp_venue_page():
    evs = check_events(list(platforms.rhp(ctx({"larimerlounge": "rhp.html"}), src("larimerlounge"))), 3)
    assert all(e.venue for e in evs)
    assert any(not e.all_day and e.start.hour >= 17 for e in evs), "show times should parse as evening"


def test_red_rocks():
    evs = check_events(list(venues.redrocks(ctx({"redrocksonline": "redrocks.html"}), src("redrocks"))), 2)
    assert all(e.venue == "Red Rocks Amphitheatre" for e in evs)


def test_westword_listing_with_prices():
    s = Source("westword", "Westword", "https://www.westword.com", "westword", "x", config={"max_days": 0})
    # (2, not 4: the fixture's "Every Sunday, Tuesday, …" series don't run on the Monday the test scrapes)
    evs = check_events(list(aggregators.westword(ctx({"westword.com": "westword.html"}, days=0), s)), 2)
    assert all(e.venue for e in evs)


def test_squarespace_html():
    evs = check_events(list(platforms.squarespace(ctx({"stanleymarketplace": "squarespace.html"}), src("stanley"))), 2)
    assert all("images.squarespace-cdn" in e.image or e.image == "" for e in evs)


def test_denver_zoo():
    check_events(list(venues.denverzoo(ctx({"denverzoo": "zoo.html"}), src("denverzoo"))), 1)


def test_improv_calendar():
    evs = check_events(list(venues.improv(ctx({"improv.com": "improv.html"}), src("improv"))), 2)
    assert all(e.url.startswith("https://improv.com/denver/") for e in evs)


def test_bibliocommons_library_api():
    evs = check_events(list(platforms.bibliocommons(ctx({"bibliocommons": "bibliocommons.json"}), src("jeffcolibrary"))), 2)
    assert all(e.venue and e.address and "CO" in e.address for e in evs)
    assert all(e.lat and e.lng for e in evs)


def test_do303_listing_decodes():
    data = aggregators.devalue_unflatten(
        [n for n in json.loads((FIX / "do303_day.json").read_text())["nodes"] if n and n.get("type") == "data"][-1]["data"])
    groups = data["browse"]["data"]
    evs = [e for g in groups for e in g["events"]]
    assert evs and all(e["title"] and e["permalink"].startswith("/events/") and e["tz_adjusted_begin_time"] for e in evs)


@pytest.mark.parametrize("s", [s for s in DENVER], ids=lambda s: s.key)
def test_every_source_has_a_known_adapter(s):
    from denver_events.pipeline import ADAPTERS
    assert s.adapter in ADAPTERS and s.homepage.startswith("https://")


def test_library_held_at_regex_is_case_insensitive_on_the_verb():
    import re
    from denver_events.adapters import platforms
    src = open(platforms.__file__).read()
    assert "(?i:held|meets?" in src
