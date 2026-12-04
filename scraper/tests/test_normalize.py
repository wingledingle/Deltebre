import json
from datetime import date, datetime, timedelta

import pytest

from denver_events.adapters.aggregators import devalue_unflatten
from denver_events.adapters.base import event_from_jsonld
from denver_events.adapters.venues import _date_range
from denver_events.models import Event, Source
from denver_events.normalize import (TZ, classify_categories, classify_price, clean_text, dedupe_key, infer_year,
                                     merge_duplicates, parse_month_day, parse_time, text_says_free)

SRC = Source("t", "Test", "https://example.org", "jsonld", "test")


def ev(**kw):
    base = dict(source="t", title="Thing", start=datetime(2026, 12, 5, 19, 0, tzinfo=TZ))
    base.update(kw)
    return Event(**base)


@pytest.mark.parametrize("text,expected", [
    ("Free", True), ("FREE ADMISSION", True), ("Free and open to the public", True), ("No cover", True),
    ("$0.00", True), ("Free parking available", False), ("Gluten-free dinner", False), ("$25", False),
    ("Free jazz trio", False), ("", False),
])
def test_text_says_free(text, expected):
    assert text_says_free(text) is expected


def test_price_explicit_numbers_beat_defaults():
    e = ev(price_text="$15 – $30")
    classify_price(e, Source("s", "S", "", "x", "x", default_free=True))
    assert (e.price_type, e.price_min, e.price_max, e.price_inferred) == ("paid", 15, 30, False)


def test_price_zero_means_free():
    e = ev(price_min=0.0, price_max=0.0)
    classify_price(e, SRC)
    assert e.price_type == "free" and e.price_text == "Free"


def test_price_default_marked_inferred():
    e = ev()
    classify_price(e, Source("s", "S", "", "x", "x", default_free=False))
    assert e.price_type == "paid" and e.price_inferred


def test_price_unknown_when_nothing_known():
    e = ev()
    classify_price(e, SRC)
    assert e.price_type == "unknown"


def test_free_flag_with_paid_price_is_paid():
    e = ev(is_free=True, price_min=20.0, price_max=20.0)
    classify_price(e, SRC)
    assert e.price_type == "paid"


def test_pay_what_you_can_is_free():
    e = ev(description="Pay what you can at the door.")
    classify_price(e, SRC)
    assert e.price_type == "free"


@pytest.mark.parametrize("s,h,m", [("8 pm", 20, 0), ("Doors 7:30pm", 19, 30), ("noon", 12, 0), ("12 am", 0, 0),
                                   ("10:15 a.m.", 10, 15)])
def test_parse_time(s, h, m):
    t = parse_time(s)
    assert (t.hour, t.minute) == (h, m)


def test_parse_month_day_with_year():
    assert parse_month_day("Dec 31, 2026 at 4:30 pm") == date(2026, 12, 31)


def test_infer_year_rolls_forward():
    assert infer_year(1, 14, ref=date(2026, 11, 29)) == date(2027, 1, 14)
    assert infer_year(11, 25, ref=date(2026, 11, 29)) == date(2026, 11, 25)


def test_date_range_cross_month_and_same_month():
    assert _date_range("Nov 25 – Dec 27, 2026") == (date(2026, 11, 25), date(2026, 12, 27))
    assert _date_range("Dec 4 – 6, 2026") == (date(2026, 12, 4), date(2026, 12, 6))
    assert _date_range("Dec 20, 2026 – Jan 3, 2027") == (date(2026, 12, 20), date(2027, 1, 3))


def test_clean_text_strips_html_and_entities():
    assert clean_text("<p>Rock &amp; roll<br>tonight&nbsp;!</p>") == "Rock & roll\ntonight !"


def test_categories_from_title_and_aliases():
    e = ev(title="Holiday Jazz Brunch", categories=["Live Music"])
    classify_categories(e, SRC)
    assert e.categories[0] == "Music" and "Holiday" in e.categories and "Food & Drink" in e.categories


def test_dedupe_key_ignores_support_acts_and_punctuation():
    a = ev(title="Tori Rose w/ Nicole Sophia + Christian Musso")
    b = ev(title="TORI ROSE", start=datetime(2026, 12, 5, 20, 0, tzinfo=TZ))
    assert dedupe_key(a) == dedupe_key(b)


def test_merge_prefers_venue_source_and_keeps_provenance():
    agg = ev(source="do303", title="Big Show", description="from aggregator", neighborhood="RiNo")
    venue = ev(source="venue", title="Big Show", ticket_url="https://tix", source_id="1")
    agg.price_type, agg.is_free, venue.price_type = "free", True, "unknown"
    out = merge_duplicates([agg, venue], {"venue": 3, "do303": 0})
    assert len(out) == 1
    m = out[0]
    assert m.source == "venue" and m.neighborhood == "RiNo" and m.description == "from aggregator"
    assert m.price_type == "free" and m.also_on[0]["source"] == "do303"


def test_jsonld_offers_and_location():
    o = {"@type": "MusicEvent", "name": "Show", "startDate": "2026-12-03T19:00:00-07:00",
         "location": {"@type": "Place", "name": "Hall", "address": {"streetAddress": "1 Main", "addressLocality": "Denver"},
                      "geo": {"latitude": "39.7", "longitude": "-104.9"}},
         "offers": [{"@type": "Offer", "price": "33", "url": "https://t"}, {"price": "45"}]}
    e = event_from_jsonld(o, SRC)
    assert (e.venue, e.address, e.price_min, e.price_max, e.ticket_url, e.lat) == ("Hall", "1 Main, Denver", 33, 45, "https://t", 39.7)


def test_jsonld_skips_online():
    o = {"@type": "Event", "name": "Webinar", "startDate": "2026-12-03", "location": "Online"}
    assert event_from_jsonld(o, SRC) is None


def test_devalue_unflatten():
    arr = [{"a": 1, "b": 2}, "x", [3, 3], 7]
    assert devalue_unflatten(arr) == {"a": "x", "b": [7, 7]}


def test_clean_address_dedupes_city_state():
    from denver_events.normalize import clean_address
    assert clean_address("2165 Curtis Street,Denver, Colorado, Denver, CO") == "2165 Curtis Street, Denver, CO"
    assert clean_address("1 Main St, Denver, CO 80202") == "1 Main St, Denver, CO 80202"


def test_dedupe_v_vs_and_tickets_suffix():
    a = ev(source="westword", title="Denver Nuggets v Toronto Raptors", venue="Ball Arena")
    b = ev(source="nuggets", title="Denver Nuggets vs. Toronto Raptors", venue="Ball Arena", source_id="9")
    c = ev(source="do303", title="Denver Nuggets vs. Toronto Raptors Tickets", venue="Ball Arena")
    out = merge_duplicates([a, b, c], {"nuggets": 4})
    assert len(out) == 1 and out[0].source == "nuggets" and len(out[0].also_on) == 2


def test_dedupe_does_not_merge_generic_titles_at_different_venues():
    a = ev(source="do303", title="Trivia Night", venue="Lowry Beer Garden")
    b = ev(source="eventbrite", title="Trivia Night", venue="Improper City")
    assert len(merge_duplicates([a, b], {})) == 2


def test_dedupe_fuzzy_same_venue_close_time():
    a = ev(source="allevents", title="The Nutcracker - Colorado Ballet", venue="Ellie Caulkins Opera House")
    b = ev(source="dcpa", title="Colorado Ballet's The Nutcracker", venue="Ellie Caulkins Opera House",
           start=datetime(2026, 12, 5, 19, 30, tzinfo=TZ))
    assert len(merge_duplicates([a, b], {})) == 1


def test_dedupe_keeps_distinct_occurrences_from_one_source():
    a = ev(source="improv", source_id="1-7pm", title="Comic", venue="Improv")
    b = ev(source="improv", source_id="1-9pm", title="Comic", venue="Improv", start=datetime(2026, 12, 5, 21, 0, tzinfo=TZ))
    assert len(merge_duplicates([a, b], {})) == 2


def test_in_metro():
    from denver_events.geo import in_metro
    assert in_metro(ev(lat=39.665, lng=-105.205))            # Red Rocks
    assert not in_metro(ev(lat=40.015, lng=-105.27))         # Boulder
    assert not in_metro(ev(address="Winter Park Resort, Winter Park, CO"))
    assert in_metro(ev(address="1510 Clarkson St, Denver, CO"))


def test_junk_filter():
    from denver_events.pipeline import JUNK
    for t in ("Gift Card Sale", "Last Day to Drop Classes", "Studio Space for Rent", "Faculty and Staff Holiday Fest",
              "Cyber Monday 10 Show Punch Card Sale"):
        assert JUNK.search(t), t
    for t in ("Holiday Market", "Drop-In Tech Help", "Staff Picks Book Club"):
        assert not JUNK.search(t), t


def test_stated_outside_city_beats_bad_coordinates():
    from denver_events.geo import in_metro, address_city
    assert address_city("200 E. South Boulder Road, Lafayette, CO, 80026") == "Lafayette"
    assert not in_metro(ev(address="190 S. Cascade Ave., Colorado Springs, CO", lat=39.739, lng=-104.985))
    assert not in_metro(ev(address="200 E. South Boulder Road, Lafayette, CO, 80026", lat=39.98, lng=-105.09))
    assert in_metro(ev(address="1503 Boulder Street, Denver, CO, 80211", lat=39.758, lng=-105.011))


def test_dedupe_title_containment_same_venue():
    a = ev(source="westword", title="The Nutcracker", venue="Ellie Caulkins Opera House", all_day=True)
    b = ev(source="do303", title="Colorado Ballet - The Nutcracker", venue="Ellie Caulkins Opera House", source_id="1")
    c = ev(source="do303", title="International Youth Ballet's Nutcracker", venue="Parsons Theatre", source_id="2")
    assert len(merge_duplicates([a, b, c], {})) == 2


def test_jsonld_midnight_utc_is_date_only():
    o = {"@type": "Event", "name": "Imminence", "startDate": "2026-12-03T00:00:00+00:00"}
    e = event_from_jsonld(o, Source("t", "T", "https://x.org", "jsonld", "x", config={"midnight_utc_is_date": True}))
    assert e.start.date() == date(2026, 12, 3) and e.all_day


def test_clyfford_bare_start_time_takes_correct_half_day():
    from types import SimpleNamespace
    from denver_events.adapters import venues
    html = ('<div class="recent-news-box"><h4><a href="https://x/a">Maker Mornings</a></h4>'
            '<small>Sat, Dec 12, 2026 10:30 - 12:30 PM MST</small></div>'
            '<div class="recent-news-box"><h4><a href="https://x/b">Evening Talk</a></h4>'
            '<small>Sat, Dec 12, 2026 06:00 - 08:00 PM MST</small></div>')
    ctx = SimpleNamespace(http=SimpleNamespace(get=lambda u, **kw: html), warn=lambda m: None)
    out = {e.title: (e.start.hour, e.start.minute, e.end.hour) for e in venues.clyffordstill(ctx, SRC)}
    assert out == {"Maker Mornings": (10, 30, 12), "Evening Talk": (18, 0, 20)}


def test_title_free_day_beats_aggregator_price():
    e = ev(title="SCFD Free Day at the Denver Art Museum", price_min=15.0, price_max=15.0, is_free=False)
    classify_price(e, SRC)
    assert e.price_type == "free"


def test_online_and_outside_town_filtered():
    from denver_events.pipeline import ONLINE
    from denver_events.geo import in_metro
    assert ONLINE.search("Online") and ONLINE.search("Zoom") and not ONLINE.search("Onlinebrew Taproom")
    assert not in_metro(ev(title="Breckenridge Distillery Christmas Pop-Up", venue="Distillery", address="1925 Airport Rd"))


def test_more_junk():
    from denver_events.pipeline import JUNK
    for t in ("Spring 2027 Tuition Payment Deadline", "Fall 2026 Grades Available Online in Student Hub",
              "true. boutique 20% off everything", "New Birthday Brunch Deal at Tamayo", "Dazzle Membership"):
        assert JUNK.search(t), t


def test_one_day_copy_folds_into_ongoing():
    from denver_events.normalize import absorb_into_ongoing
    run = ev(source="visitdenver", title="Zoo Lights", venue="Denver Zoo", start=datetime(2026, 11, 20, tzinfo=TZ),
             end=datetime(2027, 1, 3, tzinfo=TZ))
    copy = ev(source="allevents", title="Zoo Lights 2026", venue="Denver Zoo", all_day=True)
    other = ev(source="allevents", title="Holiday Market", venue="Denver Zoo")
    out = absorb_into_ongoing([run, copy, other], {})
    assert len(out) == 2 and run.also_on[0]["source"] == "allevents"


def test_ids_stable_across_title_and_time_edits():
    a = ev(source_id="123"); a.compute_id()
    b = ev(source_id="123", title="Thing (Updated!)", start=datetime(2026, 12, 5, 20, 0, tzinfo=TZ)); b.compute_id()
    assert a.id == b.id


def test_academic_deadline_variants():
    from denver_events.pipeline import JUNK
    assert JUNK.search("Fall 2026 Institutional COF Waiver Deadline")
    assert JUNK.search("Spring 2027 Academic Suspension Appeal Deadline (Academic Standing)")
    assert not JUNK.search("Deadline Comedy Night")


def test_same_start_specific_title_merges_across_old_venue_names():
    a = ev(source="westword", title="Colorado Avalanche v Dallas Stars", venue="Pepsi Center")
    b = ev(source="avalanche", title="Colorado Avalanche vs. Dallas Stars", venue="Ball Arena", source_id="1")
    assert len(merge_duplicates([a, b], {"avalanche": 4})) == 1


def test_room_names_alias_to_venue():
    a = ev(source="do303", title="TLoop Night", venue="Larimer Lounge")
    b = ev(source="larimerlounge", title="TLoop Night", venue="Campground", source_id="9")
    assert len(merge_duplicates([a, b], {})) == 1


def test_title_noise_and_address_repeat():
    from denver_events.normalize import clean_address, clean_title
    assert clean_title("Holiday Party (30+ going) **FRIDAY 12/11**") == "Holiday Party FRIDAY 12/11"
    assert clean_address("2250 E Jewell Ave, Denver, CO 80210, CO") == "2250 E Jewell Ave, Denver, CO 80210"


def test_audit3_junk_and_online():
    from denver_events.pipeline import JUNK, ONLINE
    for t in ("Banner Schedule Training for Department Staff/Faculty", "Spring 2027 Financial Aid Disbursement Begins",
              "Panhellenic Executive Board Meeting", "Annual Commission Update (CE credit)"):
        assert JUNK.search(t), t
    assert ONLINE.search("Canvas Basics Webinar")
    assert not JUNK.search("Staff Picks: Holiday Reads")


# ---- accuracy-audit regressions
def test_page_prices_from_detail_text():
    from denver_events.adapters.venues import page_prices
    assert page_prices("Buell Theatre TICKET PRICES $40.00 – $159") == (40.0, 159.0)
    assert page_prices("Cost: Members: $12 | Non-members: $15 More information") == (12.0, 15.0)
    assert page_prices("Fee: $50/$55") == (50.0, 55.0)
    assert page_prices("Raised $1,000,000 last year for the arts") is None


def test_pay_what_you_wish_hyphenated_is_free():
    e = ev(title="December Pay-What-You-Wish Day")
    classify_price(e, SRC)
    assert e.price_type == "free"


def test_free_for_students_but_public_pays():
    e = ev(title="Mariachi Concert", description="FREE to MSU Denver students with ID. General Public Tickets: $12")
    classify_price(e, Source("m", "M", "", "x", "x", default_free=True))
    assert e.price_type == "paid" and e.price_min == 12


def test_same_start_different_venues_not_merged():
    a = ev(source="dairyblock", title="Geeks Who Drink | Trivia Night Live", venue="Milk Market")
    b = ev(source="do303", title="Geeks Who Drink Trivia Night Live", venue="Spangalang Brewery")
    assert len(merge_duplicates([a, b], {})) == 2


def test_merges_do_not_chain_through_a_venueless_listing():
    a = ev(source="swallowhill", source_id="1", title="Open Mic Night", venue="Swallow Hill Music")
    bridge = ev(source="westword", title="Open Mic Night", venue="")
    c = ev(source="do303", title="Open Mic Night", venue="Monkey Barrel", source_id="2")
    out = merge_duplicates([a, bridge, c], {"swallowhill": 3})
    assert not any({x.source for x in [o] + []} == {"swallowhill"} and any(s["source"] == "do303" for s in o.also_on) for o in out)


def test_ongoing_does_not_swallow_a_distinct_special_night():
    from denver_events.normalize import absorb_into_ongoing
    run = ev(source="visitdenver", title="Blossoms of Light", venue="Denver Botanic Gardens",
             start=datetime(2026, 11, 20, tzinfo=TZ), end=datetime(2027, 1, 3, tzinfo=TZ))
    special = ev(source="allevents", title="Blossoms of Light Sensory-Friendly Night", venue="Denver Botanic Gardens")
    assert len(absorb_into_ongoing([run, special], {})) == 2


def test_jsonld_end_times_typo_dropped_but_runs_kept():
    typo = {"@type": "Event", "name": "Show", "startDate": "2026-12-31T21:00:00-07:00", "endDate": "2027-01-01T13:00:00-07:00"}
    run = {"@type": "Event", "name": "Blossoms", "startDate": "2026-11-20T16:30:00-07:00", "endDate": "2027-01-10T21:00:00-07:00"}
    assert event_from_jsonld(typo, SRC).end is None
    assert event_from_jsonld(run, SRC).end is not None


# ---- accuracy re-audit (seed 4242) regressions
@pytest.mark.parametrize("text,expected", [
    ("Join us for drag bingo! $24 bottomless mimosas available, reservations not required.", None),
    ("Colorado Gives Day: help us reach our $1 million+ Incentive Fund goal.", None),
    ("The market runs all weekend with 40 vendors and live music. It is free and open to the public.", ("free", None)),
    ("Skate nights with themes every week; festivities are free to attend.", ("free", None)),
    ("Name your price $0.00 – support the theater!", ("pwyw", None)),
    ("Prices vary by date and time. Reserve ahead.", ("paid", None)),
    ("Carolers in the lobby, included with Museum admission.", ("paid", None)),
    ("Cost: $10 CASH at the door", ("paid", (10.0, 10.0))),
    ("General admission tickets $25, VIP $60", ("paid", (25.0, 60.0))),
])
def test_price_evidence(text, expected):
    from denver_events.normalize import price_evidence
    assert price_evidence(text) == expected


def test_zero_price_with_tickets_required_is_paid():
    e = ev(price_min=0.0, price_max=0.0, description="*Tickets are required. You can purchase your tickets HERE.")
    classify_price(e, SRC)
    assert e.price_type == "paid" and e.price_inferred and e.price_min is None


def test_date_only_end_on_start_day_is_dropped():
    o = {"@type": "Event", "name": "Ensembles", "startDate": "2026-12-02T19:30:00-07:00", "endDate": "2026-12-02"}
    assert event_from_jsonld(o, SRC).end is None


def test_closures_are_not_events():
    from denver_events.pipeline import JUNK
    assert JUNK.search("Air & Space Museum Closure") and JUNK.search("Library Closed for Holiday")
    assert not JUNK.search("Closing Night Party") and not JUNK.search("Disclosure DJ Set")


def test_sports_record_does_not_absorb_invented_end():
    a = ev(source="avalanche", source_id="1", title="Colorado Avalanche vs. Washington Capitals", venue="Ball Arena", tags=["no_end"])
    b = ev(source="allevents", title="Colorado Avalanche vs Washington Capitals", venue="Ball Arena",
           end=datetime(2026, 12, 5, 21, 0, tzinfo=TZ))
    out = merge_duplicates([a, b], {"avalanche": 4})
    assert len(out) == 1 and out[0].end is None


def test_double_posted_listing_merges_but_branches_do_not():
    a = ev(source="eventbrite", source_id="1", title="Singles Mixer in Broomfield CO!", venue="Aloft Broomfield")
    b = ev(source="eventbrite", source_id="2", title="Singles Mixer in Broomfield CO!", venue="Aloft Broomfield")
    assert len(merge_duplicates([a, b], {})) == 1
    c = ev(source="jeffcolibrary", source_id="3", title="Family Time", venue="Belmar Library")
    d = ev(source="jeffcolibrary", source_id="4", title="Family Time", venue="Lakewood Library")
    assert len(merge_duplicates([c, d], {})) == 2


# ---- accuracy audit 3 (seed 9001) regressions
@pytest.mark.parametrize("text,expected", [
    ("Santa Photo Sessions $150 / 5 min chat with Santa", ("paid", (150.0, 150.0))),
    ("Giant snow globes: a free, one-day experience for the whole family", ("free", None)),
    ("A timed-entry, ticketed exhibition. Access is included with the purchase of your ticket.", ("paid", None)),
    ("Please rsvp for free; free concert with a suggested donation", ("pwyw", None)),
    ("Plan-Ahead Pricing: $19–$45 ($16–$38 member)", ("paid", (16.0, 45.0))),
])
def test_price_evidence_round3(text, expected):
    from denver_events.normalize import price_evidence
    assert price_evidence(text) == expected


def test_do303_redirect_loop_suffix_stripped():
    import re
    assert re.sub(r"(-tickets)-[A-Za-z0-9]{5,10}/?$", r"\1", "/events/2026/12/9/josh-blue-tickets-kexWM6K") == \
        "/events/2026/12/9/josh-blue-tickets"


def test_exchange_fee_in_next_sentence_does_not_replace_ticket_price():
    from denver_events.normalize import price_evidence
    assert price_evidence("Plan-Ahead Pricing: $19–$45. Date exchanges are possible with a $5 fee.") == ("paid", (19.0, 45.0))


def test_price_per_time_slot_counts():
    from denver_events.normalize import price_evidence
    assert price_evidence("Studio address (80211). $150 / 5 min chat with Santa + buffer") == ("paid", (150.0, 150.0))



# ---- accuracy audit 4 (seed 31337) regressions
def test_midnight_utc_is_a_real_time_by_default():
    o = {"@type": "Event", "name": "St Nicholas Potluck", "startDate": "2026-12-07T00:00:00Z"}
    e = event_from_jsonld(o, SRC)
    assert not e.all_day and (e.start.month, e.start.day, e.start.hour) == (12, 6, 17)


def test_promo_code_is_not_a_price():
    e = ev(price_text="Use Code: dostuff for $10 off tickets")
    classify_price(e, SRC)
    assert e.price_min is None and e.price_type == "unknown"


def test_session_prices_in_parentheses():
    from denver_events.normalize import price_evidence
    text = "Choose a session: Wreaths ($70), Ornaments ($70), Garland ($70) or the Workshop ($65)."
    assert price_evidence(text) == ("paid", (65.0, 70.0))


def test_venueless_generic_record_does_not_absorb_other_events():
    a = ev(source="allevents", title="Kids' Matinee: The Playmakers, A Christmas Carol, an Interactive Event.", venue="")
    b = ev(source="westword", title="A Christmas Carol", venue="The Commons")
    c = ev(source="eventbrite", title="Christmas Concert", venue="Bethany Lutheran Church", source_id="9")
    out = merge_duplicates([a, b, c], {})
    assert len(out) == 3



# ---- accuracy audit 5 (seed 777) regressions
@pytest.mark.parametrize("text,expected", [
    ("DJ Dungheap spins every week. 21+ FREE Every Saturday", ("free", None)),
    ("Select a seated brunch ticket or General Admission for just a fraction of the cost", ("paid", None)),
    ("Avg. DCPA ticket prices: $40-200", ("paid", (40.0, 200.0))),
    ("Wreaths ($70), Ornaments ($70), Garland ($70), Workshop ($65)", ("paid", (65.0, 70.0))),
    ("Drop-ins: $15 per student per class", ("paid", (15.0, 15.0))),
])
def test_round7_price_phrasings(text, expected):
    from denver_events.normalize import price_evidence
    assert price_evidence(text) == expected


def test_price_range_tail_not_confused_with_times():
    from denver_events.normalize import parse_prices
    assert parse_prices("$40-200") == [40.0, 200.0]
    assert parse_prices("$10 - 8pm doors") == [10.0]


def test_different_locations_of_same_chain_do_not_merge():
    a = ev(source="eventbrite", source_id="1", title="Gingerbread House Party at HashTAG Wheat Ridge", venue="HashTAG Wheat Ridge")
    b = ev(source="allevents", title="Gingerbread House Party at HashTAG Downtown", venue="HashTAG Downtown Denver")
    assert len(merge_duplicates([a, b], {})) == 2


def test_recurring_daily_occurrence_is_not_ongoing():
    from denver_events.pipeline import is_ongoing
    assert not is_ongoing(ev(tags=["recurring"], end=datetime(2026, 12, 5, 21, 0, tzinfo=TZ)))
    assert is_ongoing(ev(end=datetime(2026, 12, 20, 21, 0, tzinfo=TZ)))


def test_donation_drives_are_not_events():
    from denver_events.pipeline import JUNK
    assert JUNK.search("Colorado Gives Day") and JUNK.search("Giving Tuesday Donation Drive")


def test_run_source_end_to_end_with_described_range():
    """Exercises pipeline.run_source's whole per-event path (it crashed once on a shadowed variable)."""
    from denver_events import pipeline
    from denver_events.models import Source as S

    def fake_adapter(ctx, src):
        yield ev(source="fake", source_id="1", title="Miracle Pop-up Bar", venue="Union Station",
                 description="Daily, 7 PM–Midnight. Doors at 7pm | Music At 8pm")
    pipeline.ADAPTERS["fake"] = fake_adapter
    try:
        src = S("fake", "Fake", "https://example.org", "fake", "test")
        start = datetime(2026, 12, 1, tzinfo=TZ)
        r = pipeline.run_source(src, http=None, start=start, end=start + timedelta(days=30))
    finally:
        pipeline.ADAPTERS.pop("fake", None)
    assert not r["error"] and len(r["events"]) == 1 and isinstance(r["duration"], float)



# ---- accuracy audit 6 (seed 2468) regressions
def test_round8_under21_surcharge_is_not_a_ticket_price():
    from denver_events.normalize import price_evidence
    assert price_evidence("ALL PATRONS UNDER 21 WILL PAY A $5 SURCHARGE AT THE DOOR") is None


def test_round8_banquet_never_defaults_to_free():
    e = ev(title="DAS Holiday Banquet")
    classify_price(e, Source("d", "D", "", "x", "x", default_free=True))
    assert e.price_type == "unknown"


def test_round8_price_text_rounds_half_up_like_the_ui():
    e = ev(price_min=14.5, price_max=14.5)
    classify_price(e, SRC)
    assert e.price_text == "$15"


# ---- accuracy audit 8 (seed 97531) regressions
def _e(**kw):
    from datetime import datetime
    from denver_events.models import Event
    from denver_events.normalize import TZ
    base = dict(source="do303", title="X", start=datetime(2026, 12, 11, 19, 0, tzinfo=TZ))
    base.update(kw)
    return Event(**base)


def test_round10_same_street_address_is_same_venue():
    from denver_events.normalize import is_duplicate
    a = _e(source="stanley", title="Live Music: Karli + Toni", venue="Cheluna Brewing", address="2501 Dallas Street, Aurora")
    b = _e(title="Live Music: Karli + Toni", venue="Stanley Marketplace", address="2501 Dallas St, Aurora, CO")
    assert is_duplicate(a, b)


def test_round10_same_source_double_post_with_title_variant():
    from denver_events.normalize import is_duplicate
    a = _e(source="eventbrite", source_id="1", title="Snap Crackle Poetry! Open Mic!", venue="Mutiny Comics & Coffee",
           address="3483 South Broadway, Englewood")
    b = _e(source="eventbrite", source_id="2", title="Snap Crackle Poetry", venue="Mutiny Information Cafe",
           address="3483 South Broadway, Englewood")
    assert is_duplicate(a, b)
    c = _e(source="eventbrite", source_id="3", title="Snap Crackle Poetry", venue="Mutiny Information Cafe",
           address="3483 South Broadway, Englewood", start=b.start.replace(hour=21))
    assert not is_duplicate(b, c)     # same source, different time: a second session


def test_round10_doors_vs_show_and_venue_beats_aggregator_time():
    from denver_events.normalize import is_duplicate
    a = _e(title="Saturnalia - 18+", venue="Marquis")
    b = _e(source="westword", title="Saturnalia – 18+", venue="Marquis Theater", start=a.start.replace(hour=20))
    assert is_duplicate(a, b)
    c = _e(title="Drag Queen Bingo Brunch", venue="Dairy Block", address="1800 Wazee Street")
    d = _e(source="dairyblock", title="Drag Queen Bingo Brunch", venue="Denver Milk Market",
           address="1800 Wazee St Suite 100", start=c.start.replace(hour=11))
    assert is_duplicate(c, d)
    e = _e(source="westword", title="Drag Queen Bingo Brunch", venue="Dairy Block", start=c.start.replace(hour=11))
    assert not is_duplicate(c, e)     # two aggregators 8 h apart: could be two shows


def test_round10_suggested_donation_is_pwyw():
    from denver_events.normalize import price_evidence
    assert price_evidence("Free to attend. We suggest a $5 donation.")[0] == "pwyw"
    assert price_evidence("Suggested minimum donation: $5")[0] == "pwyw"


def test_round10_westword_weekday_segment_and_through_date():
    from datetime import date
    from denver_events.adapters.aggregators import _past_through, _segment_for_day
    occ = ("Every Monday, Tuesday, Wednesday, Thursday, Friday, 3:00 PM – 9:30 PM, through Jan 3 | "
           "Every Sunday, Saturday, 12:00 PM – 9:30 PM")
    assert _segment_for_day(occ, date(2026, 12, 26)).startswith("Every Sunday")
    assert _segment_for_day(occ, date(2026, 12, 22)).startswith("Every Monday")
    assert _past_through("Every -1th Tuesday of every month, 7:00 PM – 9:00 PM, through Nov 30", date(2026, 12, 29))
    assert not _past_through(occ, date(2026, 12, 29))


def test_round10_weekly_series_becomes_weekly_events():
    from datetime import datetime, timedelta
    from denver_events.normalize import TZ
    from denver_events.pipeline import _weekly_occurrences
    s = datetime(2026, 12, 4, 19, 0, tzinfo=TZ)
    e = _e(source="allevents", title="MindFree Friday: Sound Healing", start=s, end=datetime(2027, 2, 12, 19, 0, tzinfo=TZ))
    occ = _weekly_occurrences(e, s + timedelta(days=60), s)
    assert [o.start.date().isoformat() for o in occ[:2]] == ["2026-12-04", "2026-12-11"]
    assert all(o.end is None for o in occ) and len({o.source_id for o in occ}) == len(occ)
    run = _e(title="Holiday Market", start=s, end=s + timedelta(days=14))
    assert _weekly_occurrences(run, s + timedelta(days=60), s) == [run]


# ---- accuracy audit 9 (seed 86420) regressions
def test_round11_headliner_and_presenter_titles_merge():
    from denver_events.normalize import is_duplicate
    a = _e(title="Beltran, RED AXES", venue="Fillmore Auditorium")
    b = _e(source="westword", title="Beltran", venue="Fillmore Auditorium", start=a.start.replace(hour=18))
    c = _e(source="allevents", title="Factory 93 Presents: Beltran @ Fillmore Denver 12/11", venue="Fillmore Auditorium")
    assert is_duplicate(a, b) and is_duplicate(a, c)
    d = _e(source="westword", title="Beltran", venue="Bluebird Theater", start=a.start.replace(hour=18))
    assert not is_duplicate(a, d)


def test_round11_doors_vs_show_with_tour_suffix_and_weekday_series():
    from denver_events.normalize import is_duplicate
    a = _e(source="westword", title="THE KILANS – COULD YOU KEEP IT DARK? TOUR", venue="Marquis Theater")
    b = _e(title="The Kilans Could You Keep It Dark? Tour", venue="Marquis", start=a.start.replace(hour=20))
    assert is_duplicate(a, b)
    c = _e(source="cervantes", title="SHIFT Ft. Bass, Bars, & Beatbox ft. Cofresi", venue="Cervantes’ Other Side",
           start=a.start.replace(hour=20, minute=30))
    d = _e(source="westword", title="Shift Thursdays", venue="Cervantes’ Other Side", start=a.start.replace(hour=20))
    assert is_duplicate(c, d)


def test_round11_donation_phrasings_and_voucher():
    from denver_events.normalize import price_evidence
    assert price_evidence("Entry is a donation at the door")[0] == "pwyw"
    assert price_evidence("sliding-scale ticket donations, no one is turned away")[0] == "pwyw"
    assert price_evidence("Free RSVP. Book a $59 facial voucher at the event.") != ("paid", (59.0, 59.0))


def test_round11_westword_rule_must_match_weekday():
    from datetime import date
    from denver_events.adapters.aggregators import _rule_matches
    seg = "Every 1st Monday of every month, 1:00 PM – 3:00 PM"
    assert not _rule_matches(seg, date(2027, 1, 3))      # a Sunday
    assert _rule_matches(seg, date(2027, 1, 4))
    assert not _rule_matches(seg, date(2027, 1, 11))     # 2nd Monday
    assert _rule_matches("Every -1th Tuesday of every month, 7:00 PM", date(2026, 12, 29))
    assert _rule_matches("Every day, 3:00 PM – 5:30 PM", date(2026, 12, 26))


def test_round11_title_date_fixes_off_by_one():
    from denver_events.pipeline import _title_date_fix
    e = _e(source="allevents", title="Merry & Bright, December 6", start=_e().start.replace(day=5, hour=18))
    _title_date_fix(e)
    assert e.start.day == 6 and e.start.hour == 18


# ---- accuracy audit 10 (seed 11235) regressions
def test_round12_same_room_same_minute_overlapping_titles():
    from denver_events.normalize import is_duplicate
    a = _e(source="westword", title="Krueger Brothers Sextet", venue="Bar 404")
    b = _e(title="Jazz 404 - Krueger Brothers Quartet", venue="Bar 404")
    assert is_duplicate(a, b)
    c = _e(source="eventbrite", source_id="1", title="Mind Hive: Strategic Team Trivia at Odell Brewing Sloan's Lake",
           venue="Odell Brewing Sloan's Lake Brewhouse", address="1625 Perry Street, Denver")
    d = _e(source="eventbrite", source_id="2", title="Trivia Night @ Odell Sloan's Lake",
           venue="Odell Brewing Sloan's Lake Brewhouse, Perry Street", address="1625 Perry Street, Denver")
    assert is_duplicate(c, d)
    e = _e(source="eventbrite", source_id="3", title="Holiday Market", venue="Odell Brewing Sloan's Lake Brewhouse",
           address="1625 Perry Street, Denver")
    assert not is_duplicate(c, e)


def test_round12_year_prefix_is_title_noise():
    from denver_events.normalize import norm_title
    assert norm_title("2027 Stockyards Beef Festival") == norm_title("Stockyards Beef Festival")


def test_round12_holders_get_free_is_not_a_free_event():
    from denver_events.normalize import text_says_free
    assert not text_says_free("Portal Pass holders enjoy FREE ENTRY and additional discounts.")
    assert text_says_free("Free admission. Members get in free too.")


def test_round12_price_evidence_ignores_conditional_free():
    from denver_events.normalize import price_evidence
    assert price_evidence("Portal Pass holders enjoy FREE ENTRY and additional discounts.") is None


# ---- accuracy audit 11 (seed 31415) regressions
def test_round13_season_card_folds_into_performances_but_exhibitions_stay():
    from datetime import timedelta
    from denver_events.normalize import drop_redundant_runs
    s = _e().start
    run = _e(source="visitdenver", title="The Nutcracker", venue="Ellie Caulkins Opera House", start=s,
             end=s + timedelta(days=20))
    perfs = [_e(title="Colorado Ballet - The Nutcracker", venue="Ellie Caulkins Opera House", source_id=str(i),
                start=s + timedelta(days=i)) for i in (1, 2, 3)]
    out = drop_redundant_runs([run] + perfs, {"visitdenver": 0, "do303": 0})
    assert run not in out and any(a["source"] == "visitdenver" for a in perfs[0].also_on)
    expo = _e(source="visitdenver", title="DIVA", venue="Denver Art Museum", start=s, end=s + timedelta(days=90))
    talks = [_e(title=t, venue="Denver Art Museum", source_id=t, start=s + timedelta(days=i))
             for i, t in enumerate(("DIVA Member Morning", "Live Printing with Lily at DIVA", "DIVA After Dark"), 1)]
    assert expo in drop_redundant_runs([expo] + talks, {"visitdenver": 0, "do303": 0})


def test_round13_same_headliner_doors_vs_show_and_same_address_overlap():
    from denver_events.normalize import is_duplicate
    a = _e(source="westword", title="Friends on The Hill", venue="hi-dive", start=_e().start.replace(hour=20))
    b = _e(title="Friends on The Hill + Clove + Shorts", venue="Hi-Dive")
    assert is_duplicate(a, b)
    c = _e(title="Mini Money Holiday Market Launchpad", venue="", address="1035 Osage St., Denver, CO")
    d = _e(source="westword", title="Mini Money Holiday Market: Shop Gifts From Denver's Youngest Entrepreneurs",
           venue="Mini Money", address="1035 Osage St.")
    assert is_duplicate(c, d)


# ---- conventions & subcultures
def test_fandom_and_scene_categories():
    from denver_events.normalize import classify_categories
    from denver_events.models import Source
    s = Source("x", "X", "", "x", "x")
    for title, cat in [("Anime Cosplay Meetup", "Fandom & Cons"), ("MileHiCon 59", "Fandom & Cons"),
                       ("Dungeons & Dragons Newbie Night", "Fandom & Cons"), ("Goth Night", "Scenes & Subcultures"),
                       ("Drag Queen Bingo", "Scenes & Subcultures"), ("Decibel Metal & Beer Fest", "Scenes & Subcultures")]:
        e = _e(title=title)
        classify_categories(e, s)
        assert cat in e.categories, (title, e.categories)
    e = _e(title="Career Education Convention")
    classify_categories(e, s)
    assert "Fandom & Cons" not in e.categories


def test_adapter_category_names_are_kept():
    from denver_events.normalize import classify_categories
    from denver_events.models import Source
    e = _e(title="NACUA 2027 Annual Meeting", categories=["Tech & Business"])
    classify_categories(e, Source("x", "X", "", "x", "x"))
    assert "Tech & Business" in e.categories


def test_address_stops_after_state_zip():
    from denver_events.normalize import clean_address
    assert clean_address("700 14th St, Denver, CO 80202, United States, Denver CO") == "700 14th St, Denver, CO 80202"


def test_partial_run_merges_against_other_sources(tmp_path):
    """`scrape --only b` must not duplicate events that source a already holds (it used to)."""
    import sqlite3
    from denver_events import pipeline
    from denver_events.models import Source as S
    when = (datetime.now(TZ) + timedelta(days=2)).replace(hour=20, minute=0, second=0, microsecond=0)

    def adapter(ctx, src):
        yield Event(source=src.key, source_id="1", title="Kip Moore", start=when, venue="Ogden Theatre",
                    url=f"https://{src.key}.example.org/kip", address="935 E Colfax Ave, Denver, CO")
    pipeline.ADAPTERS["fake2"] = adapter
    pipeline.CITIES["testcity"] = [S("a", "A", "https://a.example.org", "fake2", "x", "venue"),
                                   S("b", "B", "https://b.example.org", "fake2", "x", "aggregator")]
    db = str(tmp_path / "e.db")
    try:
        pipeline.run("testcity", db_path=db, verbose=False)
        pipeline.run("testcity", db_path=db, only=["b"], verbose=False)
    finally:
        pipeline.ADAPTERS.pop("fake2", None)
        pipeline.CITIES.pop("testcity", None)
    rows = sqlite3.connect(db).execute("SELECT source, also_on FROM events").fetchall()
    assert len(rows) == 1, rows
    assert [a["source"] for a in json.loads(rows[0][1])] == ["b"], rows


def test_out_of_state_and_out_of_metro_zips_are_dropped():
    from denver_events.geo import in_metro
    def at(addr, **kw):
        return in_metro(ev(title="x", address=addr, **kw))
    assert not at("2111 S. 1st Ave, Cheyenne, Wyoming, 82007")
    assert not at("5421 Johnson Dr, Mission, KS 66205, USA")
    assert not at("3311 W County Road 54G, Laporte, CO, 80535")
    assert not at("Missouri Gulch Road, Blackhawk, Colorado, 80422")
    assert at("18300 W Alameda Pkwy, Morrison, CO 80465")          # Red Rocks
    assert at("1317 14th St., Denver, DE, 80202")                   # feed's typo for CO
    assert at("9755 Henderson Rd, Brighton, Colorado, 80601")
