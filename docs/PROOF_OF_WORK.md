# Proof of work

All numbers below come from the committed dataset (`data/events.db`, scrape run #9, 2026-11-30 21:34 MST).
The raw log is in [`scrape-log.txt`](scrape-log.txt).

## Headline numbers

| | |
|---|---|
| Sources configured | **39** |
| Sources live (returned events this run) | **36** |
| Off-season (checked every run, empty in winter) | 3: Rockies, City Park Jazz, Levitt Pavilion |
| Failed sources | 0 |
| Requests refused by robots.txt during the run | 0 (every adapter stays on allowed paths) |
| Listings collected | 11,242 |
| Unique events after cleaning and cross-source merging | **7,997** (501 of them ongoing or multi-day) |
| Free / paid / unknown | 38% / 46% / 16% |
| Automated tests | 117 pass (`python -m pytest -q`): normalization, dedup, geo, robots, 8 adapters on real pages, API |
| Browser checks | 26 / 26 pass (`node tests/ui-verify.js docs/screenshots`), including axe-core WCAG 2.1 AA |

Every day in the window has events (single-day events per day: average 169 over the first 30 days, 80 over the next 29).

## robots.txt compliance (added after the reviews)

The crawler now follows RFC 9309, including `Crawl-delay`. Python's built-in robots parser gave wrong answers here:
it keeps only the first `User-agent: *` group and ignores wildcards, so I wrote a compliant matcher (`robots.py`, 6 tests).
Honoring the rules changed 3 sources:

| Source | robots.txt says | What changed |
|---|---|---|
| Denver Public Library (LibCal) | `User-agent: *` / `Disallow: /` | **Removed** (it had supplied about 940 free events). Replaced by Jefferson County Public Library and Arapahoe Libraries through the BiblioCommons API, which is allowed |
| Meetup | search URLs (`?location=`, `&source=`) disallowed | Now reads the allowed `/cities/us/co/denver/` page: about 55 events instead of about 690 |
| 5 Squarespace sites | `?format=json` disallowed | Read the normal HTML events page instead (same events) |

While adding libraries I mistakenly added "aurora" on BiblioCommons. It turned out to be **Aurora, Ontario**: the metro filter
dropped all 228 of its events, and I removed it. The pipeline now flags any source whose listings are 100% out of area as an error,
so that kind of misconfiguration can't pass silently.

## Per-source results

| Source | Type | Listings | Free | Paid | Unknown | Method |
|---|---|---:|---:|---:|---:|---|
| Eventbrite | aggregator | 4,737 | 2,004 | 2,733 | 0 | Server-rendered search data |
| Do303 | aggregator | 2,871 | 224 | 1,732 | 915 | SvelteKit data API |
| Westword | aggregator | 1,175 | 119 | 233 | 823 | HTML (per-day listings) |
| Jefferson County Public Library | library | 1,042 | 1,042 | 0 | 0 | BiblioCommons events API |
| Arapahoe Libraries | library | 283 | 283 | 0 | 0 | BiblioCommons events API |
| AllEvents | aggregator | 278 | 45 | 93 | 140 | schema.org JSON-LD |
| Meetup | aggregator | 55 | 1 | 0 | 54 | schema.org JSON-LD (city page; search pages are robots-disallowed) |
| Dairy Block | district | 53 | 1 | 9 | 43 | The Events Calendar REST API |
| Larimer Lounge | venue | 51 | 26 | 25 | 0 | RHP WordPress plugin |
| Cervantes' Masterpiece & Other Side | venue | 49 | 0 | 49 | 0 | RHP WordPress plugin |
| Stanley Marketplace | venue | 44 | 5 | 2 | 37 | Squarespace HTML |
| Visit Denver | aggregator | 35 | 2 | 0 | 33 | schema.org JSON-LD |
| Butterfly Pavilion | venue | 33 | 3 | 30 | 0 | HTML cards |
| Red Rocks Amphitheatre | venue | 32 | 0 | 32 | 0 | HTML cards |
| McGregor Square | district | 32 | 27 | 0 | 5 | The Events Calendar REST API |
| MSU Denver | university | 24 | 24 | 0 | 0 | schema.org JSON-LD |
| HQ Denver | venue | 21 | 1 | 20 | 0 | schema.org JSON-LD |
| Clyfford Still Museum | venue | 20 | 0 | 0 | 20 | HTML list |
| Oriental Theater | venue | 18 | 0 | 18 | 0 | schema.org JSON-LD |
| Globe Hall | venue | 15 | 0 | 15 | 0 | RHP WordPress plugin |
| Lost Lake Lounge | venue | 15 | 1 | 14 | 0 | RHP WordPress plugin |
| Larimer Square | venue | 15 | 0 | 4 | 11 | Squarespace HTML |
| Denver Nuggets | sports | 15 | 0 | 15 | 0 | schema.org JSON-LD (NBA.com) |
| Colorado Avalanche | sports | 14 | 0 | 14 | 0 | NHL official API |
| Denver Improv | venue | 12 | 0 | 12 | 0 | HTML calendar |
| Buntport Theater | venue | 11 | 1 | 3 | 7 | The Events Calendar REST API |
| Art District on Santa Fe | venue | 11 | 1 | 0 | 10 | Squarespace HTML |
| Denver Astronomical Society | venue | 10 | 10 | 0 | 0 | schema.org JSON-LD |
| Denver Center for the Performing Arts | venue | 9 | 0 | 9 | 0 | HTML (WP Grid Builder) |
| Wings Over the Rockies | venue | 9 | 1 | 1 | 7 | The Events Calendar REST API |
| Swallow Hill Music | venue | 8 | 1 | 7 | 0 | HTML grid |
| Denver Comedy Lounge | venue | 6 | 0 | 6 | 0 | schema.org JSON-LD |
| Four Mile Historic Park | venue | 5 | 1 | 0 | 4 | The Events Calendar REST API |
| Denver Botanic Gardens | venue | 2 | 0 | 0 | 2 | schema.org JSON-LD |
| Denver Zoo | venue | 2 | 0 | 2 | 0 | HTML cards |
| Denver Broncos | sports | 2 | 0 | 2 | 0 | schema.org JSON-LD (team site) |
| Colorado Rockies | sports | 0 | | | | MLB Stats API (off-season) |
| City Park Jazz | venue | 0 | | | | Squarespace HTML (off-season) |
| Levitt Pavilion Denver | venue | 0 | | | | Squarespace HTML (off-season) |

Five sources contribute fewer than 5 events in this window (Four Mile, Auraria Library, Zoo, Botanic Gardens, Broncos).
That's how much they publish; they are not padding. Even excluding them and the 3 off-season sources, 31 sources contribute.

**Sources I did not use:** "Fillmore Auditorium" (fillmoreauditorium.org) was dropped after round 2 found it is an unofficial resale fan site, not the venue. ESPN and DU Athletics reject identified bots, so they are excluded rather than worked around.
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

A second fresh agent, which did not see round 1, reviewed the fixed version. It checked 21 events against the live
pages and got **84% strictly correct** on its random sample (16 of 19), up from 56% in round 1. Its scores: sources 7/10,
coverage 5/10, accuracy 6/10, UX 7/10, code and security 4/10. The security score came from one Critical bug. Everything it raised is fixed except where noted:

| Finding | Fix |
|---|---|
| **Critical: path traversal** (`/..%2f..%2fetc/passwd` served files) | The static route resolves the path and refuses anything outside `web/dist`; regression test `test_no_path_traversal` |
| "Fillmore Auditorium" was a resale fan site, and its dates were a day early | Source removed. Midnight-UTC JSON-LD timestamps are now read as dates (`test_jsonld_midnight_utc_is_date_only`) |
| Clyfford Still "10:30–12:30 PM" stored as 10:30 pm | AM/PM decided from the end time (`test_clyfford_bare_start_time_takes_correct_half_day`) |
| Search only looked at the selected day | Search covers the next 60 days ("nuggets" from Today now finds 30 events) |
| Westword: no prices and only 30 per day | Ticket line parsed (priced events 1 → 233); extra per-day concert pass |
| Breckenridge, Loveland, Boulder and online (Zoom) events leaked through | Town names in venue/title checked; online venues filtered (0 left) |
| More junk (academic deadlines, shop discounts, memberships, Zoom seminars) | Filter extended (`test_more_junk`, `test_academic_deadline_variants`) |
| "SCFD Free Day" shown as paid $15 | A "Free day/admission" title wins over an aggregator price |
| Zoo Lights listed both as ongoing and as a one-day card | One-day copies fold into the ongoing event (`test_one_day_copy_folds_into_ongoing`) |
| Event IDs changed when titles changed (broke shared and saved links) | IDs come from the source's own ID; a link to a removed event shows a notice |
| `limit=-1` bypassed the row cap | Rejected with 422 |
| Dark mode stopped following the system | Follows the OS until the viewer toggles it |
| 60 events had no link | They fall back to the source homepage (0 left) |
| 12 am placeholder times, street addresses as venue names, "Hosted by …", microseconds, leftover `</p>` | Normalized |
| No time-zone label; small tap targets | "Times in Mountain Time" plus "MT" in the detail panel; price toggle at least 36 px tall |

**Still open:**
- No map view, and no accounts or sync (Saved is per device).
- Westword still loads beyond about 50 items per day only through JavaScript, which isn't scraped.
- The crawler doesn't read `robots.txt`.
- January coverage is thinner than December.

## Screenshots

`docs/screenshots/`: desktop day view, Free filter, event detail, Sources page, month picker, dark mode,
mobile, mobile event detail, mobile month picker.
