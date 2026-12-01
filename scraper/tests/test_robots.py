from denver_events.robots import Robots

MEETUP_LIKE = """
User-agent: *
Disallow: /files/

User-agent: *
Disallow: /*?location=*
Disallow: /*&source=*
"""


def test_multiple_star_groups_are_merged():
    r = Robots(MEETUP_LIKE)
    assert not r.allowed("https://x.com/find/?location=us--co--denver")
    assert not r.allowed("https://x.com/files/a")
    assert r.allowed("https://x.com/cities/us/co/denver/")


def test_wildcards_and_dollar():
    r = Robots("User-agent: *\nDisallow: /*?format=json\nDisallow: /*.pdf$\nAllow: /api/ui-extensions/\nDisallow: /api/")
    assert not r.allowed("https://s.com/events?format=json")
    assert r.allowed("https://s.com/events")
    assert not r.allowed("https://s.com/a/b.pdf") and r.allowed("https://s.com/a/b.pdf?x=1")
    assert r.allowed("https://s.com/api/ui-extensions/x") and not r.allowed("https://s.com/api/other")


def test_specific_agent_group_wins_over_star():
    r = Robots("User-agent: *\nDisallow: /\n\nUser-agent: DenverEventsBot\nAllow: /")
    assert r.allowed("https://s.com/anything")


def test_disallow_all_and_crawl_delay():
    r = Robots("User-agent: *\nCrawl-delay: 10\nDisallow: /")
    assert not r.allowed("https://lib.com/ajax/calendar/list") and r.crawl_delay == 10
    assert r.allowed("https://lib.com/robots.txt")


def test_empty_disallow_allows_everything():
    assert Robots("User-agent: *\nDisallow:").allowed("https://s.com/x")


def test_http_client_refuses_disallowed_urls():
    import pytest
    from denver_events.http import Http, RobotsDisallowed
    h = Http()
    h.robots._cache["https://blocked.example"] = Robots("User-agent: *\nDisallow: /private")
    with pytest.raises(RobotsDisallowed):
        h.get("https://blocked.example/private/page")


def test_product_token_matching_is_exact():
    assert Robots("User-agent: bot\nDisallow: /").allowed("https://s.com/x")          # not a substring match
    assert not Robots("User-agent: DenverEventsBot/1.0\nDisallow: /").allowed("https://s.com/x")
