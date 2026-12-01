# What's still needed

Gathered from both independent reviews, comparing against Eventbrite, Fever, Do303 and Luma, and the user's goal of a
professional product. Status is updated as items ship.

| # | Item | Why it matters | Status |
|---|---|---|---|
| 1 | **Map view** with clustered pins, synced to the filters | Every competitor has one. "What's near me tonight?" is the main use case | ☐ |
| 2 | **"Near me" sort** using browser location, with distance on cards | Pairs with the map; Fever and Eventbrite both do this | ☐ |
| 3 | **Export saved events** as one calendar file, plus a subscribable feed URL | Stands in for accounts: plans reach the calendar people already use | ☐ |
| 4 | **Automatic daily refresh** built into the server | "Every day" shouldn't depend on someone running a command | ☐ |
| 5 | **Deployable**: Dockerfile and a health check that reports data freshness | Needed to run it anywhere other than this machine | ☐ |
| 6 | **Respect robots.txt** in the crawler | Etiquette flagged by review 2 | ☐ |
| 7 | **Installable on phones** (PWA manifest, icons) | Feels like an app on the home screen | ☐ |
| 8 | **Adapter tests on saved pages** (fixtures for the main parsers) | Today only normalization and the API are tested; a site redesign would break silently | ☐ |
| 9 | **Automated accessibility audit** (axe-core) in the UI checks | Prove accessibility claims instead of asserting them | ☐ |
| 10 | **Westword beyond about 50 per day** (JavaScript pagination) | Coverage gap | ☐ investigate; skip if it needs a browser |
| 11 | Accounts and cross-device sync | Real product feature, but needs auth, storage and privacy work | Out of scope for this pass (3 covers the need) |
