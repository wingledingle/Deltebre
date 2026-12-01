"""Re-capture adapter fixtures from the live sites (robots-respecting). Run: python tests/make_fixtures.py"""
import json
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from denver_events.http import Http  # noqa: E402

OUT = Path(__file__).parent / "fixtures"
h = Http()


def keep(html, selector, n=3):
    s = BeautifulSoup(html, "lxml")
    items = s.select(selector)[:n]
    return "<html><body>" + "".join(str(i) for i in items) + "</body></html>"


pages = {
    "rhp.html": (keep(h.get("https://larimerlounge.com/"), ".rhpSingleEvent", 4)),
    "redrocks.html": keep(h.get("https://www.redrocksonline.com/events/"), ".card-event"),
    "westword.html": keep(h.get("https://www.westword.com/eventsearch/?narrowByDate=2026-12-12"), ".events-calendar__list-item", 4),
    "squarespace.html": keep(h.get("https://www.stanleymarketplace.com/all-events"), "article.eventlist-event--upcoming", 3),
    "zoo.html": keep(h.get("https://denverzoo.org/things-to-do/?_to_do_by_type=atomic-event"), ".urbi-card", 3),
    "improv.html": keep(h.get("https://improv.com/denver/calendar/"), "a.item[href]", 3),
}
for name, body in pages.items():
    (OUT / name).write_text(body)

bib = h.json("https://gateway.bibliocommons.com/v2/libraries/jeffcolibrary/events",
              params={"startDate": "2026-12-05", "endDate": "2026-12-06", "limit": 3, "page": 1})
bib["events"]["pagination"]["pages"] = 1
for k in ("eventSeries", "eventPrograms", "eventLanguages", "specialHours", "places", "images"):
    bib["entities"].pop(k, None)
(OUT / "bibliocommons.json").write_text(json.dumps(bib))
(OUT / "do303_day.json").write_text(h.get("https://do303.com/events/__data.json?date=2026-12-12&page_size=3&page=1"))
print("ok", sorted(p.name for p in OUT.iterdir()))
