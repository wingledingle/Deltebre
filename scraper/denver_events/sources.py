"""Registry of every Denver source. Add a city by adding a list like this one."""
from __future__ import annotations

from datetime import datetime

from .models import Source

S = Source

DENVER: list[Source] = [
    # ------------------------------------------------------------------ city-wide aggregators
    S("do303", "Do303", "https://do303.com", "do303", "SvelteKit data API", "aggregator",
      config={"max_days": 60}),
    S("eventbrite", "Eventbrite", "https://www.eventbrite.com/d/co--denver/", "eventbrite",
      "Server-rendered search data", "aggregator", config={"max_pages_per_week": 20}),
    S("meetup", "Meetup", "https://www.meetup.com/cities/us/co/denver/", "jsonld",
      "schema.org JSON-LD (city page; search pages are robots-disallowed)", "aggregator",
      config={"urls": ["https://www.meetup.com/cities/us/co/denver/"], "detail_prices": True}),
    S("visitdenver", "Visit Denver", "https://visitdenver.com", "jsonld_pages", "schema.org JSON-LD",
      "aggregator", config={"detail_prices": True, "pages": [
          {"path": "/events/"}, {"path": "/events/free-events/", "free": True},
          {"path": "/events/arts-culture/", "category": "Arts & Exhibits"},
          {"path": "/events/comedy-shows/", "category": "Comedy"},
          {"path": "/events/concerts-live-music/", "category": "Music"},
          {"path": "/events/dance/", "category": "Theatre & Dance"},
          {"path": "/events/festivals/", "category": "Markets & Festivals"},
          {"path": "/events/film-literature/", "category": "Film"},
          {"path": "/events/food-drink/", "category": "Food & Drink"},
          {"path": "/events/history-heritage/", "category": "Learning & Talks"},
          {"path": "/events/holiday-events/", "category": "Holiday"},
          {"path": "/events/kids-families/", "category": "Family & Kids"},
          {"path": "/events/museums-exhibits/", "category": "Arts & Exhibits"},
          {"path": "/events/science-nature/", "category": "Outdoors & Fitness"},
          {"path": "/events/annual-events/"},
      ]}),
    S("allevents", "AllEvents", "https://allevents.in/denver", "jsonld_pages", "schema.org JSON-LD", "aggregator",
      config={"detail_times": True, "utc_stamp_is_local": True, "detail_prices": True, "pages": [{"path": "https://allevents.in/denver/all"}] +
              [{"path": f"https://allevents.in/denver/all?page={p}"} for p in range(2, 9)] +
              [{"path": "https://allevents.in/denver/free", "free": True}] +
              [{"path": f"https://allevents.in/denver/{c}"} for c in
               ("music", "nightlife", "arts", "food-drinks", "comedy", "sports", "kids", "workshops",
                "festivals", "business", "health-wellness", "theatre")]}),
    S("westword", "Westword", "https://www.westword.com/eventsearch/", "westword", "HTML (per-day listings)",
      "aggregator", config={"max_days": 60}),

    # ------------------------------------------------------------------ libraries & universities
    S("jeffcolibrary", "Jefferson County Public Library", "https://jeffcolibrary.bibliocommons.com/v2/events",
      "bibliocommons", "BiblioCommons events API", "library", config={"library": "jeffcolibrary"},
      default_free=True, default_categories=["Learning & Talks"]),
    S("arapahoelibraries", "Arapahoe Libraries", "https://arapahoelibraries.bibliocommons.com/v2/events",
      "bibliocommons", "BiblioCommons events API", "library", config={"library": "arapahoelibraries"},
      default_free=True, default_categories=["Learning & Talks"]),
    S("msudenver", "MSU Denver", "https://www.msudenver.edu/events/", "jsonld", "schema.org JSON-LD", "university",
      config={"urls": ["https://www.msudenver.edu/events/"], "page_url": "https://www.msudenver.edu/events/?page={page}",
              "max_pages": 6},
      default_free=True, default_venue="MSU Denver (Auraria Campus)", default_address="890 Auraria Pkwy, Denver, CO 80204"),

    # ------------------------------------------------------------------ music venues
    S("redrocks", "Red Rocks Amphitheatre", "https://www.redrocksonline.com/events/", "redrocks", "HTML cards",
      default_free=False, default_categories=["Music"], default_address="18300 W Alameda Pkwy, Morrison, CO 80465"),
    S("oriental", "Oriental Theater", "https://www.theorientaltheater.com/", "jsonld", "schema.org JSON-LD",
      config={"urls": ["https://www.theorientaltheater.com/"]}, default_free=False,
      default_venue="Oriental Theater", default_address="4335 W 44th Ave, Denver, CO 80212"),
    S("hq", "HQ Denver", "https://hqdenver.com/", "jsonld", "schema.org JSON-LD",
      config={"urls": ["https://hqdenver.com/"]}, default_free=False, default_categories=["Music"],
      default_venue="HQ", default_address="60 S Broadway, Denver, CO 80209"),
    S("cervantes", "Cervantes' Masterpiece & Other Side", "https://cervantesmasterpiece.com/", "rhp",
      "RHP WordPress plugin", default_free=False, default_categories=["Music"],
      default_address="2637 Welton St, Denver, CO 80205"),
    S("globehall", "Globe Hall", "https://globehall.com/", "rhp", "RHP WordPress plugin", default_free=False,
      default_categories=["Music"], default_venue="Globe Hall", default_address="4483 Logan St, Denver, CO 80216"),
    S("larimerlounge", "Larimer Lounge", "https://larimerlounge.com/", "rhp", "RHP WordPress plugin",
      default_free=False, default_categories=["Music"], default_venue="Larimer Lounge",
      default_address="2721 Larimer St, Denver, CO 80205"),
    S("lostlake", "Lost Lake Lounge", "https://lost-lake.com/", "rhp", "RHP WordPress plugin", default_free=False,
      default_categories=["Music"], default_venue="Lost Lake Lounge", default_address="3602 E Colfax Ave, Denver, CO 80206"),
    S("swallowhill", "Swallow Hill Music", "https://swallowhillmusic.org/concerts/", "swallowhill", "HTML grid",
      default_free=False, default_categories=["Music"], default_address="71 E Yale Ave, Denver, CO 80210"),

    # ------------------------------------------------------------------ comedy & theatre
    S("dcpa", "Denver Center for the Performing Arts", "https://www.denvercenter.org/tickets-events/", "dcpa",
      "HTML (WP Grid Builder)", default_free=False, default_categories=["Theatre & Dance"],
      default_address="1101 13th St, Denver, CO 80204"),
    S("improv", "Denver Improv", "https://improv.com/denver/calendar/", "improv", "HTML calendar",
      default_free=False, default_categories=["Comedy"], default_address="8246 Northfield Blvd, Denver, CO 80238"),
    S("comedylounge", "Denver Comedy Lounge", "https://www.denvercomedylounge.com/", "jsonld", "schema.org JSON-LD",
      config={"urls": ["https://www.denvercomedylounge.com/"]}, default_free=False, default_categories=["Comedy"],
      default_venue="Denver Comedy Lounge", default_address="1556 Blake St, Denver, CO 80202"),
    S("buntport", "Buntport Theater", "https://buntport.com", "tribe", "The Events Calendar REST API",
      default_categories=["Theatre & Dance"], default_venue="Buntport Theater", default_address="717 Lipan St, Denver, CO 80204"),

    # ------------------------------------------------------------------ museums, attractions, culture
    S("denverzoo", "Denver Zoo", "https://denverzoo.org/things-to-do/", "denverzoo", "HTML cards",
      default_free=False, default_categories=["Family & Kids"], default_address="2300 Steele St, Denver, CO 80205"),
    S("butterfly", "Butterfly Pavilion", "https://butterflies.org/events/", "butterfly", "HTML cards",
      default_free=False, default_categories=["Family & Kids"], default_address="6252 W 104th Ave, Westminster, CO 80020"),
    S("clyffordstill", "Clyfford Still Museum", "https://clyffordstillmuseum.org/events/", "clyffordstill",
      "HTML list", default_categories=["Arts & Exhibits"], default_address="1250 Bannock St, Denver, CO 80204"),
    S("botanicgardens", "Denver Botanic Gardens", "https://www.botanicgardens.org/events/public-events", "jsonld",
      "schema.org JSON-LD", config={"urls": ["https://www.botanicgardens.org/events/public-events",
                                             "https://www.botanicgardens.org/events"], "naive_utc": True, "link_by_name": True,
              "detail_prices": True},
      default_categories=["Outdoors & Fitness"], default_venue="Denver Botanic Gardens",
      default_address="1007 York St, Denver, CO 80206"),
    S("fourmile", "Four Mile Historic Park", "https://www.fourmilepark.org", "tribe", "The Events Calendar REST API",
      default_categories=["Learning & Talks"], default_venue="Four Mile Historic Park", default_address="715 S Forest St, Denver, CO 80246"),
    S("wings", "Wings Over the Rockies", "https://wingsmuseum.org", "tribe", "The Events Calendar REST API",
      config={"detail_prices": True}, default_categories=["Learning & Talks"], default_address="7711 E Academy Blvd, Denver, CO 80230"),
    S("denverastro", "Denver Astronomical Society", "https://denverastro.org/events/", "jsonld", "schema.org JSON-LD",
      config={"urls": ["https://denverastro.org/events/"],
              "exclude": r"^(new|full|first quarter|last quarter|third quarter) moon$",
              "no_default_venue_if": r"dark (sky|site)|banquet|gala|dinner|party",
              "ld_zero_is_unknown": True},
      default_free=True, default_categories=["Learning & Talks"], default_venue="Chamberlin Observatory",
      default_address="2930 E Warren Ave, Denver, CO 80210"),

    # ------------------------------------------------------------------ districts & markets
    S("larimersquare", "Larimer Square", "https://www.larimersquare.com", "squarespace", "Squarespace HTML",
      config={"paths": ["/events"], "detail_prices": True}, default_venue="Larimer Square", default_address="1430 Larimer St, Denver, CO 80202"),
    S("stanley", "Stanley Marketplace", "https://www.stanleymarketplace.com", "squarespace", "Squarespace HTML",
      config={"paths": ["/all-events"], "detail_prices": True}, default_venue="Stanley Marketplace",
      default_address="2501 Dallas St, Aurora, CO 80010"),
    S("mcgregor", "McGregor Square", "https://www.mcgregorsquare.com", "tribe", "The Events Calendar REST API",
      "district", default_venue="McGregor Square", default_address="1901 Wazee St, Denver, CO 80202"),
    S("dairyblock", "Dairy Block", "https://www.dairyblock.com", "tribe", "The Events Calendar REST API", "district",
      default_venue="Dairy Block", default_address="1800 Wazee St, Denver, CO 80202"),
    S("santafe", "Art District on Santa Fe", "https://denversartdistrict.org", "squarespace", "Squarespace HTML",
      config={"paths": ["/events"], "detail_prices": True}, default_categories=["Arts & Exhibits"],
      default_venue="Art District on Santa Fe",
      default_address="Santa Fe Dr, Denver, CO 80204"),
    # ------------------------------------------------------------------ pro & college sports (home games only)
    S("nuggets", "Denver Nuggets", "https://www.nba.com/nuggets/schedule", "jsonld", "schema.org JSON-LD (NBA.com)",
      "sports", config={"urls": ["https://www.nba.com/nuggets/schedule"], "home_team": "Denver Nuggets",
                        "hours": 2.5}, default_free=False, default_address="1000 Chopper Cir, Denver, CO 80204"),
    S("avalanche", "Colorado Avalanche", "https://www.nhl.com/avalanche/schedule", "nhl", "NHL official API", "sports",
      config={"team": "COL", "name": "Colorado Avalanche"}, default_free=False, default_venue="Ball Arena",
      default_address="1000 Chopper Cir, Denver, CO 80204"),
    S("broncos", "Denver Broncos", "https://www.denverbroncos.com/schedule/", "jsonld",
      "schema.org JSON-LD (team site)", "sports",
      config={"urls": ["https://www.denverbroncos.com/schedule/"], "home_team": "Denver Broncos", "naive_utc": True,
              "hours": 3.25}, default_free=False, default_address="1701 Bryant St, Denver, CO 80204"),
    S("rockies", "Colorado Rockies", "https://www.mlb.com/rockies/schedule", "mlb", "MLB Stats API", "sports",
      config={"team": 115}, default_free=False, seasonal=True),

    # ------------------------------------------------------------------ conventions & fandom (12-month horizon)
    S("conventioncenter", "Colorado Convention Center", "https://denverconvention.com/events", "convention_center",
      "HTML cards (paginated)", "convention", config={"horizon_days": 365},
      default_venue="Colorado Convention Center",
      default_address="700 14th St, Denver, CO 80202"),
    S("fanexpo", "FAN EXPO Denver", "https://fanexpohq.com/fanexpodenver/", "jsonld", "schema.org JSON-LD", "convention",
      config={"urls": ["https://fanexpohq.com/fanexpodenver/"], "horizon_days": 365},
      default_free=False, default_categories=["Fandom & Cons"], default_venue="Colorado Convention Center",
      default_address="700 14th St, Denver, CO 80202"),
    S("milehicon", "MileHiCon (sci-fi & fantasy)", "https://milehicon.org/", "milehicon", "HTML text", "convention",
      config={"horizon_days": 365, "hotel_url": "https://milehicon.org/home/about-milehicon/hotel-location/"},
      default_free=False, default_categories=["Fandom & Cons"]),
    S("nandesukan", "Nan Desu Kan (anime)", "https://ndkdenver.org/", "nandesukan", "HTML text", "convention",
      config={"horizon_days": 365}, default_free=False, default_categories=["Fandom & Cons"], seasonal=True,
      default_venue="Gaylord Rockies Resort & Convention Center",
      default_address="6700 N Gaylord Rockies Blvd, Aurora, CO 80019"),

    # ------------------------------------------------------------------ seasonal (summer) free concert series
    S("cityparkjazz", "City Park Jazz", "https://cityparkjazz.org", "squarespace", "Squarespace HTML",
      config={"paths": [f"/{datetime.now().year}-concert-calendar"]}, default_free=True, default_categories=["Music"],
      default_venue="City Park Pavilion", default_address="2001 Steele St, Denver, CO 80205", seasonal=True),
    S("levitt", "Levitt Pavilion Denver", "https://www.levittdenver.org", "squarespace", "Squarespace HTML",
      config={"paths": ["/full-calendar"]}, default_categories=["Music"], default_venue="Levitt Pavilion Denver",
      default_address="1380 W Florida Ave, Denver, CO 80223", seasonal=True),
]

CITIES = {"denver": DENVER}
