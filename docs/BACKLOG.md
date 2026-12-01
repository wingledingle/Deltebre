# What's still needed

Gathered from both independent reviews, comparing against Eventbrite, Fever, Do303 and Luma, and the user's goal of a
professional product. Status is updated as items ship.

| # | Item | Why it matters | Status |
|---|---|---|---|
| 1 | **Map view** with clustered pins, synced to the filters | Every competitor has one. "What's near me tonight?" is the main use case | ✅ Done: List/Map toggle, clustered pins colored by price, click a pin to open the event, lazy-loaded |
| 2 | **"Near me" sort** using browser location, with distance on cards | Pairs with the map; Fever and Eventbrite both do this | ✅ Done: computed in the browser (location never sent to the server), distances on cards |
| 3 | **Export saved events** as one calendar file, plus a subscribable feed URL | Stands in for accounts: plans reach the calendar people already use | ✅ Done: download all saved events, a `webcal://` subscription that stays updated, and "Subscribe to this view" for any filter combination |
| 4 | **Automatic daily refresh** built into the server | "Every day" shouldn't depend on someone running a command | ✅ Done: `REFRESH_HOURS` runs the scraper in the background (Docker image defaults to 24) |
| 5 | **Deployable**: Dockerfile and a health check that reports data freshness | Needed to run it anywhere other than this machine | ✅ Done: multi-stage Dockerfile with HEALTHCHECK; `/api/health` reports data age, live sources and the next refresh. *The image itself was not built here (no Docker daemon); its steps were replayed by hand and the health check passed* |
| 6 | **Respect robots.txt** in the crawler | Etiquette flagged by review 2 | ✅ Done: RFC 9309 matcher plus Crawl-delay. It changed 3 sources (see PROOF_OF_WORK) |
| 7 | **Installable on phones** (PWA manifest, icons) | Feels like an app on the home screen | ✅ Done: manifest, 192/512/maskable icons, network-first service worker (app shell only; event data is never cached) |
| 8 | **Adapter tests on saved pages** (fixtures for the main parsers) | Today only normalization and the API are tested; a site redesign would break silently | ✅ Done: 8 parsers tested against captured real pages, plus a re-capture script |
| 9 | **Automated accessibility audit** (axe-core) in the UI checks | Prove accessibility claims instead of asserting them | ✅ Done: axe-core in `tests/ui-verify.js` at desktop **and phone** width (audit 3 caught that phone width was missing); zero serious/critical WCAG 2.1 AA violations |
| 10 | **Westword beyond about 50 per day** (JavaScript pagination) | Coverage gap | ❌ Not done: the next page loads through a nonce-protected `admin-ajax` call I couldn't trace; the per-day Concert pass partly compensates |
| 11 | Accounts and cross-device sync | Real product feature, but needs auth, storage and privacy work | Out of scope for this pass (3 covers the need) |
