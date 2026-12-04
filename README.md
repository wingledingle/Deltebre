# Mile High Happenings

**Every free and paid event in Denver, every day**, gathered automatically from **58 local sources** (54 live, 4 seasonal), crawled politely within each site's robots.txt, then
normalized, sorted into free or paid, categorized, de-duplicated across sources, and served in a fast, mobile-friendly calendar.

![Desktop day view](docs/screenshots/01-desktop-day.png)

| Free filter | Event details | Mobile | Dark mode |
|---|---|---|---|
| ![](docs/screenshots/02-desktop-free.png) | ![](docs/screenshots/03-detail-drawer.png) | ![](docs/screenshots/07-mobile.png) | ![](docs/screenshots/06-dark-weekend-music.png) |

## Quick start

```bash
./run.sh                 # installs deps, scrapes Denver (~10 min first run, faster after), builds UI, serves :8000
./run.sh --rescrape      # force a fresh scrape
```

Or step by step:

```bash
pip install -r requirements.txt
cd scraper && python -m denver_events scrape --db ../data/events.db   # --days 60, --only do303,dpl
cd ../web && npm install && npm run build
cd .. && uvicorn server.app:app --port 8000
```

Refresh daily with cron: `15 5 * * * cd /path/scraper && python -m denver_events scrape --db ../data/events.db`

## What you get

- **Day-by-day browsing**: a 60-day date strip whose activity bars show how busy each day is, a month picker shaded by event volume, and quick picks for today, tomorrow, this weekend, and the next 7 days.
- **Free vs. paid** on every event, with explicit prices where a source lists them. When free/paid is inferred rather than stated (a ticket-seller link with no price, or a Meetup with no fee), the badge shows an asterisk and the detail panel explains why. Events with no price evidence are marked *Price TBA* rather than guessed.
- **Filters**: 16 categories (selecting several widens the results), time of day, neighborhood, and source. You can also full-text search titles, venues, and descriptions, and sort by time, free first, or A–Z. Every filter is kept in the URL, so any view can be shared.
- **Ongoing & multi-day** exhibits, theatre runs, and recurring events appear in their own row, so they don't crowd the daily list.
- **Event details**: map link, Google Calendar and `.ics` export, share, save (kept on your device), and "Listed on" provenance showing every source that carries the event.
- **Map view** with clustered pins colored by price, and a **Near me** sort that shows distances (your location stays in the browser).
- **Calendar feeds**: download or subscribe (`webcal://`) to your saved events, or to any filtered view, e.g. *free music this month*. Feeds update themselves.
- **Installable** on phones (PWA).
- **Sources page** (`?view=sources`) shows the live health of every scraper: status, listing counts, free/paid breakdown, method, and run time.
- Dark mode, keyboard shortcuts (`/` to search, `Esc` to close), skeleton loading states, and a layout that works on phones.

## Sources (Denver)

| Type | Sources | Method |
|---|---|---|
| Aggregators | Do303, Eventbrite (plus a separate source of 49 scene keyword searches looking 6 months ahead), Meetup (city page, 23 scene topic pages, and 68 scene groups), Songkick (every Denver concert), Visit Denver, AllEvents, Westword | SvelteKit data API, server-rendered JSON, JSON-LD, HTML |
| Underground & scenes | 19hz (electronic, rave and bass listings with genres), Out x Out (LGBTQ+ nightlife), Denver Roller Derby (Humanitix), PDGA disc golf tournaments and leagues, Akihabara Arcade (fighting-game brackets), Ghost City Tours and US Ghost Adventures (nightly ghost tours, listed once as ongoing), RiNo Art District, Denver Graffiti Tour and Dagorhir Skyreach (weekly schedules stated on their own pages), SCA Kingdom of the Outlands (medieval) | HTML tables, JSON-LD, Meetup page data, stated schedules |
| Libraries & universities | Jefferson County Public Library, Arapahoe Libraries, MSU Denver | BiblioCommons API, JSON-LD |
| Music venues | Red Rocks, Oriental Theater, HQ, Cervantes', Globe Hall, Larimer Lounge, Lost Lake, Swallow Hill | JSON-LD, RHP plugin HTML, HTML |
| Comedy & theatre | Denver Center for the Performing Arts, Denver Improv, Denver Comedy Lounge, Buntport Theater | HTML, JSON-LD, The Events Calendar API |
| Museums & attractions | Denver Zoo, Butterfly Pavilion, Clyfford Still Museum, Denver Botanic Gardens, Four Mile Historic Park, Wings Over the Rockies, Denver Astronomical Society | HTML, JSON-LD, Tribe API |
| Districts & markets | Larimer Square, Stanley Marketplace, Art District on Santa Fe, McGregor Square, Dairy Block | Squarespace HTML, Tribe API |
| Sports (home games) | Nuggets (NBA.com), Avalanche (NHL API), Broncos (team site), Rockies (MLB Stats API, seasonal) | JSON-LD, official APIs |
| Seasonal free concerts | City Park Jazz, Levitt Pavilion | Squarespace HTML (summer only) |

**Conventions & subcultures.** Five long-lead sources look **12 months ahead** instead of 60 days:
- The Colorado Convention Center calendar: expos, trade shows and Bellco Theatre shows.
- FAN EXPO Denver (comics and pop culture).
- MileHiCon (sci-fi and fantasy).
- DenFur (furry).
- Nan Desu Kan (anime). It's seasonal: it reappears when the next con's dates are posted.

Two categories, **Fandom & Cons** (anime, cosplay, sci-fi and fantasy, comics, tabletop and video games, furry, LARP, steampunk) and **Scenes & Subcultures** (goth, punk, emo, metal, drag, burlesque, kink, witchy and occult, tattoo, rave, queer), tag matching events from every source.

**Scenes.** Every event is also matched against 77 Denver subcultures (`scraper/denver_events/scenes.py`) by
keywords in its title, venue, description and the source's own genre tags. The **Scenes** page and `/api/scenes`
show how many upcoming events each scene has, flag the ones with none as gaps, and filter the calendar by scene.
`python -m denver_events scenes` re-tags the database and prints the same report.

Sites I checked but didn't add:
- animecons.com, fancons.com, Repticon and StarFest return 403 to bots.
- The Mile High Horror Film Festival's robots.txt disallows crawling.
- The Colorado Renaissance Festival is in Larkspur, outside the metro radius.
- Resident Advisor returns 403; Dice has no public city page; start.gg (fighting-game brackets) and Meetup's
  search pages disallow crawling in robots.txt.
- Bandsintown, Tracks and flodenver return 403. Su Teatro and WhimsyCon disallow crawling.
- Historic Denver's walking tours book through FareHarbor, whose booking pages robots.txt disallows (their tours
  still arrive via Do303). Caerthe (SCA) and Dagorhir's Google Calendars are robots-disallowed; Front Porch NE
  serves a bot challenge. USA BMX track schedules load from an undocumented app API, which I didn't use, and the
  metro tracks are closed for winter, so BMX is the one scene with nothing listed.
- Meetup groups with no upcoming events right now (checked, kept out until they post): Caerthe (SCA), Amtgard Denver,
  Denver LARP Community, Victorian Society of Colorado. AnomalyCon (steampunk) ended in 2017; Alliance and Dystopia
  Rising LARP run in Ward, outside the metro, with no 2027 dates yet.
- Mercury Cafe has no public event feed; Black & Read lists no upcoming events; Denver Roller Derby's own site only
  links out to Humanitix, which is used instead.

**Data quality steps** applied on every run: drop listings outside a 32 km radius of downtown (a city named in the address beats coordinates), filter non-events (gift-card sales, rentals, academic deadlines), merge duplicates across sources (title normalization, fuzzy matching on the same venue and time, and a venue check so two different "Trivia Night"s stay separate), and keep a source's previous events, marked stale, if a run fails. The CLI exits non-zero when 3 or more sources fail, so cron can alert.

## Architecture

```
scraper/denver_events/
  sources.py        registry: one line per source (add a city = add a list)
  adapters/         platform adapters (JSON-LD, Tribe, Squarespace, RHP, LibCal, NHL, MLB),
                    aggregators (Do303, Eventbrite, Meetup, Westword), and venue-specific HTML parsers
  normalize.py      dates/timezones, free-vs-paid classification, categories, cross-source dedupe
  pipeline.py       concurrent runner, per-source error isolation, SQLite persistence and health stats
  http.py           polite client: identifies itself, per-host throttling, retries, response cache
server/app.py       FastAPI: /api/events, /api/days, /api/facets, /api/sources, /api/events/{id}.ics
web/                React + TypeScript + Tailwind (Vite)
```

**Etiquette.** The scraper identifies itself (`DenverEventsBot` in the User-Agent), **obeys robots.txt (RFC 9309) and Crawl-delay**, throttles to 4 requests per second per host,
caches detail pages for 20 hours, and reads only public pages. Sources that block automated clients (for example ESPN and
DU Athletics) were left out rather than worked around.

## Deploy

```bash
docker build -t denver-events . && docker run -p 8000:8000 -v events-data:/data denver-events
```
The image ships with the current dataset, refreshes itself every 24 hours (`REFRESH_HOURS`), and reports health and data freshness at `/api/health`.

## Tests

```bash
python -m pytest -q                       # 232 tests: normalization, dedup, geo, robots, adapters on real pages, API, security
node tests/ui-verify.js docs/screenshots  # 29 browser checks incl. axe-core at desktop + phone width (server must be running)
```

## Proof of work

See [`docs/PROOF_OF_WORK.md`](docs/PROOF_OF_WORK.md) for the scrape log, per-source counts, screenshots, and the independent review.
