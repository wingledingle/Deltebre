"""Adapters against real pages captured in tests/fixtures (refresh with tests/make_fixtures.py).
If a site changes its markup, these fail loudly instead of the source silently returning nothing."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from denver_events.adapters import aggregators, base, platforms, underground, venues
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


# ---- conventions (12-month horizon)
def test_convention_center_cards():
    from denver_events.adapters import conventions
    evs = check_events(list(conventions.convention_center(
        ctx({"denverconvention.com/events/p": "conventioncenter_empty.html", "denverconvention.com": "conventioncenter.html"},
            days=365), src("conventioncenter"))), 5)
    multi = [e for e in evs if e.end]
    assert multi and all(e.end > e.start for e in multi)
    assert all(e.address.startswith("700 14th St") for e in evs)


def test_milehicon_dates_and_ndk_past_con():
    from denver_events.adapters import conventions
    evs = list(conventions.milehicon(ctx({"hotel-location": "milehicon.html", "milehicon.org": "milehicon.html"}, days=365),
                                     src("milehicon")))
    assert len(evs) == 1 and evs[0].start.month == 10 and evs[0].end.day == 24 and evs[0].title.startswith("MileHiCon")
    ndk = list(conventions.nandesukan(ctx({"ndkdenver": "nandesukan.html"}), src("nandesukan")))
    assert ndk and ndk[0].title.startswith("Nan Desu Kan") and ndk[0].start.month == 9


def test_denfur_jsonld():
    evs = check_events(list(base.jsonld(ctx({"denfur.org": "denfur.html"}, days=365), src("denfur"))), 1)
    assert evs[0].start.year == 2027 and evs[0].start.month == 9 and "Sheraton" in evs[0].venue


def test_nineteenhz_table():
    from denver_events.adapters import underground
    evs = check_events(list(underground.nineteenhz(ctx({"19hz.info": "nineteenhz.html"}, start=datetime(2026, 12, 1, tzinfo=TZ)),
                                                   src("nineteenhz"))), 20)
    assert not any("private event" in e.title.lower() for e in evs)
    hitech = next(e for e in evs if "Techquavious" in e.title)
    assert hitech.venue == "Larimer Lounge" and "house" in hitech.tags and hitech.start.hour == 20
    late = [e for e in evs if e.end and e.end.date() > e.start.date()]
    assert late and all(e.end > e.start for e in evs if e.end)      # "10pm-2am" ends the next morning
    assert any(e.address.startswith("7 S Broadway") and not e.venue for e in evs)
    assert any(e.is_free for e in evs) and any(e.age_restriction == "21+" for e in evs)


def test_pdga_metro_only_and_weekly_league():
    from denver_events.adapters import underground
    evs = check_events(list(underground.pdga(ctx({"pdga.com": "pdga.html"}, start=datetime(2026, 12, 4, tzinfo=TZ), days=120),
                                             src("pdga"))), 5)
    cities = {e.address for e in evs}
    assert "Palisade, CO" not in cities and "Monument, CO" not in cities and "Thornton, CO" in cities
    league = [e for e in evs if "Owl's Den" in e.title]
    assert len(league) >= 5 and all(e.start.weekday() == 1 for e in league)    # every Tuesday only
    assert all(e.all_day for e in evs)


def test_rollerderby_and_meetup_topic_jsonld():
    evs = check_events(list(base._jsonld_inner(ctx({"humanitix": "rollerderby.html"}, days=180), src("rollerderby"))), 1)
    assert all("Roller Derby" in e.title for e in evs) and evs[0].address.startswith("2375 S Delaware")
    s = src("meetup_scenes")
    one = Source(s.key, s.name, s.homepage, s.adapter, s.platform, s.kind, config={"urls": [s.config["urls"][0]]})
    mt = check_events(list(base._jsonld_inner(ctx({"meetup.com": "meetup_topic.html"}), one)), 3)
    assert all("meetup.com" in e.url for e in mt)


def test_meetup_group_apollo_state():
    s = Source("mg", "Meetup groups", "https://www.meetup.com/", "meetup_groups", "x", config={"groups": ["colorado-furries"]})
    evs = check_events(list(underground.meetup_groups(ctx({"meetup.com": "meetup_group.html"}, start=datetime(2026, 12, 4, tzinfo=TZ)), s)))
    assert all("meetup.com/colorado-furries" in e.url for e in evs)
    assert all("Hosted by Colorado Furries" in e.description for e in evs)
    keys = [(e.title, e.start) for e in evs]
    assert len(keys) == len(set(keys)), "the same session posted twice should be listed once"


def test_nightly_ghost_tour_schedule():
    s = Source("gt", "Ghost tours", "https://ghostcitytours.com/denver/", "nightly_tours", "x",
               config={"urls": ["https://ghostcitytours.com/denver/ghosts-denver-tour/"]})
    evs = check_events(list(underground.nightly_tours(ctx({"ghostcitytours": "ghosttour.html"}), s)), 1)
    assert evs[0].start.hour >= 19 and evs[0].end and (evs[0].end - evs[0].start).days >= 30


def test_songkick_strip_at_venue():
    from denver_events.adapters.base import _ld_event
    ld = {"@type": "MusicEvent", "name": "Kip Moore @ Ogden Theatre", "startDate": "2026-12-10T20:00:00-07:00",
          "url": "https://www.songkick.com/concerts/1", "location": {"name": "Ogden Theatre", "address": {"streetAddress": "935 E Colfax Ave"}}}
    ev = _ld_event(ld, src("songkick"))
    assert ev.title == "Kip Moore" and ev.venue == "Ogden Theatre"


def test_squarespace_12hr_template_times():
    evs = check_events(list(platforms.squarespace(ctx({"akihabaraarcade": "akihabara.html"}), src("akihabara"))), 3)
    lb = [e for e in evs if e.title.strip() == "Losers Bracket"]
    assert lb and all(not e.all_day and e.start.hour == 19 for e in lb), "7:00 PM should not read as an all-day event"
    assert all(e.end is None or (e.end.hour, e.end.minute) != (23, 59) for e in evs if e.end and e.end.date() == e.start.date())
    from denver_events.pipeline import JUNK
    assert JUNK.search("CLOSED for the Holidays!!")


def test_rino_evcards_single_days_and_ranges():
    s = Source("rino", "RiNo", "https://rinoartdistrict.org", "rino", "x")
    evs = check_events(list(underground.rino(ctx({"rinoartdistrict": "rino.html"}, start=datetime(2026, 12, 4, tzinfo=TZ)), s)), 30)
    k = next(e for e in evs if "Krampusnacht" in e.title)
    assert (k.start.month, k.start.day, k.start.hour) == (12, 5, 19) and k.venue == "Bierstadt Lagerhaus"
    assert any(e.end and (e.end - e.start).days > 20 for e in evs), "date-range cards should keep their end date"


def test_weekly_tour_schedule_follows_the_stated_season():
    s = Source("gt", "Graffiti", "https://www.denvergraffititour.com", "weekly_tours", "x",
               config={"tours": [{"url": "https://www.denvergraffititour.com/original-tour", "title": "Graffiti Tour"}]})
    evs = check_events(list(underground.weekly_tours(ctx({"denvergraffititour": "graffititour.html"},
                                                         start=datetime(2026, 11, 23, tzinfo=TZ)), s)), 10)
    assert all(e.start.weekday() in (5, 6) for e in evs)
    nov = [e for e in evs if e.start.month == 11]
    dec = [e for e in evs if e.start.month == 12]
    assert nov and all(e.start.hour == 10 for e in nov), "10am through Nov 30"
    assert dec and all(e.start.hour == 12 for e in dec), "12pm from Dec 1"
    assert "Love This City" in evs[0].venue


def test_weekly_year_round_statement_in_a_directory_page():
    evs = check_events(list(underground.weekly_tours(ctx({"dagorhir.com": "dagorhir.html"}), src("dagorhir"))), 6)
    assert all(e.start.weekday() == 6 and e.start.hour == 13 and e.end.hour == 16 for e in evs)
    assert evs[0].venue.startswith("James A Bible Park")
    from denver_events.scenes import scenes_for
    assert "larp" in scenes_for(evs[0].title)
