# Mile High Happenings

**Every free and paid event in Denver, every day**, gathered automatically from **40 local sources** (37 live year-round, 3 summer-only), then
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
- **Sources page** (`?view=sources`) shows the live health of every scraper: status, listing counts, free/paid breakdown, method, and run time.
- Dark mode, keyboard shortcuts (`/` to search, `Esc` to close), skeleton loading states, and a layout that works on phones.

## Sources (Denver)

| Type | Sources | Method |
|---|---|---|
| Aggregators | Do303, Eventbrite, Meetup, Visit Denver, AllEvents, Westword | SvelteKit data API, server-rendered JSON, Next.js Apollo state, JSON-LD, HTML |
| Libraries & universities | Denver Public Library, Auraria Library, MSU Denver | LibCal JSON, JSON-LD |
| Music venues | Red Rocks, Fillmore, Oriental Theater, HQ, Cervantes', Globe Hall, Larimer Lounge, Lost Lake, Swallow Hill | JSON-LD, RHP plugin HTML, HTML |
| Comedy & theatre | Denver Center for the Performing Arts, Denver Improv, Denver Comedy Lounge, Buntport Theater | HTML, JSON-LD, The Events Calendar API |
| Museums & attractions | Denver Zoo, Butterfly Pavilion, Clyfford Still Museum, Denver Botanic Gardens, Four Mile Historic Park, Wings Over the Rockies, Denver Astronomical Society | HTML, JSON-LD, Tribe API |
| Districts & markets | Larimer Square, Stanley Marketplace, Art District on Santa Fe, McGregor Square, Dairy Block | Squarespace JSON, Tribe API |
| Sports (home games) | Nuggets (NBA.com), Avalanche (NHL API), Broncos (team site), Rockies (MLB Stats API, seasonal) | JSON-LD, official APIs |
| Seasonal free concerts | City Park Jazz, Levitt Pavilion | Squarespace JSON (summer only) |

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

**Etiquette.** The scraper identifies itself (`DenverEventsBot` in the User-Agent), throttles to 4 requests per second per host,
caches detail pages for 20 hours, and reads only public pages. Sources that block automated clients (for example ESPN and
DU Athletics) were left out rather than worked around.

## Tests

```bash
python -m pytest -q scraper/tests server   # 51 tests: normalization, dedup, geo, junk filter, API
```

## Proof of work

See [`docs/PROOF_OF_WORK.md`](docs/PROOF_OF_WORK.md) for the scrape log, per-source counts, screenshots, and the independent review.
