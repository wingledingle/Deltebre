# Proof of work

All numbers below come from the committed dataset (`data/events.db`, scrape run #6, 2026-11-30 01:12–01:18 MST).
The raw log is in [`scrape-log.txt`](scrape-log.txt). Re-check them yourself with
`sqlite3 data/events.db "select key,status,raw_count from sources"`.

## Headline numbers

| | |
|---|---|
| Sources configured | **40** |
| Sources live (returned events this run) | **37** |
| Off-season (checked every run, empty in winter) | 3: Rockies, City Park Jazz, Levitt Pavilion |
| Failed sources | 0 |
| Listings collected | 10,156 |
| Dropped as outside the Denver metro | 1,202 |
| Unique events after cross-source merging | **7,922** (542 of them ongoing or multi-day) |
| Date window | Nov 30, 2026 → Jan 28, 2027 (60 days) |
| Free / paid / unknown | 44% / 37% / 18% |
| HTTP requests | 802 (5 min 16 s, with the 20-hour cache warm) |
| Automated tests | 51 pass (`python -m pytest -q`) |
| Browser checks | 15 / 15 pass (`node tests/ui-verify.js docs/screenshots`) |

Every one of the 60 days has events, and every day has free ones. Single-day events per day:
Dec 1–20: 122–338. Dec 21–Jan 3: 49–135 (the holidays are genuinely quiet). January: 32–105.
Venues post fewer listings that far ahead, so later days will fill in on future runs.

## Per-source results

| Source | Type | Listings | Free | Paid | Unknown | Method |
|---|---|---:|---:|---:|---:|---|
| Eventbrite | aggregator | 3,911 | 2,224 | 1,687 | 0 | Server-rendered search data (free/paid facets, paged by week) |
| Do303 | aggregator | 2,716 | 209 | 1,652 | 855 | SvelteKit data API + detail pages |
| Westword | aggregator | 1,020 | 2 | 0 | 1,018 | HTML, per-day listings (Westword publishes no prices) |
| Denver Public Library | library | 944 | 944 | 0 | 0 | LibCal JSON |
| Meetup | aggregator | 691 | 606 | 85 | 0 | Next.js Apollo state, per day |
| AllEvents | aggregator | 274 | 47 | 98 | 129 | JSON-LD + detail pages for times |
| Larimer Lounge | venue | 54 | 29 | 25 | 0 | RHP plugin HTML |
| Dairy Block | district | 53 | 1 | 8 | 44 | The Events Calendar API |
| Cervantes' | venue | 49 | 0 | 49 | 0 | RHP plugin HTML |
| Stanley Marketplace | district | 45 | 7 | 4 | 34 | Squarespace JSON |
| Visit Denver | aggregator | 36 | 2 | 0 | 34 | JSON-LD, 15 category pages |
| Butterfly Pavilion | venue | 34 | 3 | 31 | 0 | HTML |
| Red Rocks | venue | 33 | 0 | 33 | 0 | HTML |
| McGregor Square | district | 32 | 27 | 0 | 5 | The Events Calendar API |
| MSU Denver | university | 29 | 29 | 0 | 0 | JSON-LD |
| HQ | venue | 25 | 3 | 22 | 0 | JSON-LD |
| Oriental Theater | venue | 18 | 0 | 18 | 0 | JSON-LD |
| Clyfford Still Museum | museum | 18 | 0 | 0 | 18 | HTML |
| Lost Lake | venue | 15 | 1 | 14 | 0 | RHP plugin HTML |
| Globe Hall | venue | 15 | 0 | 15 | 0 | RHP plugin HTML |
| Denver Nuggets | sports | 15 | 0 | 15 | 0 | JSON-LD (NBA.com), home games |
| Colorado Avalanche | sports | 14 | 0 | 14 | 0 | NHL official API, home games |
| Fillmore Auditorium | venue | 13 | 0 | 13 | 0 | JSON-LD |
| Denver Improv | venue | 12 | 0 | 12 | 0 | HTML |
| Larimer Square | district | 12 | 0 | 4 | 8 | Squarespace JSON |
| Buntport Theater | venue | 11 | 1 | 1 | 9 | The Events Calendar API |
| Art District on Santa Fe | district | 11 | 0 | 0 | 11 | Squarespace JSON |
| Denver Astronomical Society | venue | 10 | 10 | 0 | 0 | JSON-LD |
| Denver Center for the Performing Arts | venue | 9 | 0 | 9 | 0 | HTML (show runs) |
| Wings Over the Rockies | museum | 9 | 1 | 1 | 7 | The Events Calendar API |
| Swallow Hill Music | venue | 8 | 0 | 8 | 0 | HTML |
| Denver Comedy Lounge | venue | 6 | 0 | 6 | 0 | JSON-LD |
| Four Mile Historic Park | museum | 5 | 1 | 0 | 4 | The Events Calendar API |
| Auraria Library | library | 3 | 3 | 0 | 0 | LibCal JSON |
| Denver Zoo | venue | 2 | 0 | 2 | 0 | HTML |
| Denver Botanic Gardens | venue | 2 | 0 | 0 | 2 | JSON-LD (multi-week light shows) |
| Denver Broncos | sports | 2 | 0 | 2 | 0 | JSON-LD (team site), home games |
| Colorado Rockies | sports | 0 | | | | MLB Stats API, off-season |
| City Park Jazz | venue | 0 | | | | Squarespace JSON, summer only |
| Levitt Pavilion | venue | 0 | | | | Squarespace JSON, summer only |

Five sources contribute fewer than 5 events in this window (Four Mile, Auraria Library, Zoo, Botanic Gardens, Broncos).
That's how much they publish; they are not padding. Even excluding them and the 3 off-season sources, 32 sources contribute.

**Sources I did not use:** ESPN and DU Athletics reject identified bots, so they are excluded rather than worked around.
Ticketmaster, Bandsintown, Songkick, DMNS and the AEG venues (Mission Ballroom, Ogden, Bluebird, Gothic) returned 403.
Colorado Symphony and Dazzle render their calendars only with JavaScript.

## Independent review: round 1

A separate agent, with no access to my reasoning, audited the first version against the live source sites.
It verified 16 events from 15 sources: 9 were fully correct (56%), titles and dates were right for all 14 real events,
and the free/paid label was correct and supported by evidence for 9 of 16. It found 28 issues. All of these are fixed:

| Finding | Fix | Evidence |
|---|---|---|
| Month picker never visible (clipped) | Rendered through a portal and clamped to the viewport; bottom sheet on phones | UI checks 1, 2 and 13; `05-month-picker.png`, `09-mobile-month.png` |
| Event cards not reachable by keyboard | Title is a real link stretched over the card; "Skip to events" link; arrow keys on the date strip | UI checks 3–7 |
| Free/paid guessed from any link (Do303) or from a default (Meetup) | Paid needs a `$` or a known ticket seller; such labels are flagged as inferred (asterisk plus explanation); explicit labels outrank inferred ones when merging | `aggregators.py` `TICKET_SELLERS`; Do303 now 855 unknown instead of 2 |
| Coverage fell off after about 3 weeks | Do303, Westword and the library at 60 days; Meetup at 45; Eventbrite paged week by week | Per-day table above |
| Duplicates missed ("v" vs "vs.", "Tickets", "Org - Title") | Title normalization, fuzzy matching on the same venue and time, title containment | `test_dedupe_*` (5 tests); Avalanche games now merge 3 sources |
| Different events wrongly merged ("Trivia Night") | Venues must be compatible before merging | `test_dedupe_does_not_merge_generic_titles_at_different_venues` |
| Botanic Gardens times 7 hours off | `naive_utc` for that feed | Blossoms of Light now 4:30–9:00 pm |
| AllEvents lost all times | Detail pages fetched for times | All-day share 100% → 13% |
| About 320 out-of-area events | 32 km radius; a city named in the address beats bad coordinates | `test_in_metro`, `test_stated_outside_city_beats_bad_coordinates`; 1,202 dropped, 0 left |
| Junk / private listings | Non-event filter (gift cards, rentals, academic deadlines, …) | `test_junk_filter`; 0 left |
| A failed source wiped its events | Previous rows kept and marked stale; exit code 1 when 3+ sources fail | `pipeline.py` `_previous_events` |
| Categories combined with AND | Changed to OR | `test_categories_are_or`; UI check 9 |
| Noisy categories ("game" → Sports) | Regexes tightened | `normalize.py` |
| Neighborhoods on 28% of events | Neighborhood centroids learned from the data, venue lookup, suburbs from addresses | Coverage now 68% |
| "40 sources" overstated | UI and docs say 37 live + 3 off-season | Header, Sources page, README |
| Share link duplicated the event parameter; Back reopened the drawer; no focus trap | Fixed | UI checks 6 and 8 |
| Over 2,000 results silently cut off; headline count wrong | Lighter list payload, limit 5,000, true totals, a notice when truncated | `test_day_includes_overlapping_ongoing` |
| Date-strip counts ignored some filters | `/api/days` takes every filter and today's cutoff | `test_days_counts_respect_filters` |
| "Night" missed events after midnight | 21:00–04:59 | `test_night_includes_after_midnight` |
| On Sunday, "This weekend" was the same as Today | Shows "Next weekend" on Sundays | `DateNav.tsx` |
| "Today" went stale after midnight | Re-checked every minute | `useToday` in `App.tsx` |
| Saved events were frozen snapshots | Refreshed from the API when the Saved view opens | `api.byIds` |
| Meetup hard-coded the −07:00 offset | Offset computed per date (DST-safe) | `aggregators.py` |
| ICS lines not folded; search wildcards not escaped | RFC 5545 folding; `LIKE … ESCAPE` | `test_ics_is_folded_and_valid`, `test_search_escapes_like_wildcards` |

## Independent review: round 2

A second fresh agent, which did not see round 1, reviewed the fixed version. Its results are below.

_Pending: this section is filled in when the round-2 review completes._

## Screenshots

`docs/screenshots/`: desktop day view, Free filter, event detail, Sources page, month picker, dark mode,
mobile, mobile event detail, mobile month picker.
