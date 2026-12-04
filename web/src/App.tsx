import { CalendarHeart, CalendarPlus, Database, Flame, Heart, LayoutGrid, Link2, Map as MapIcon, Moon, Navigation, Search, Sparkles, Sun, X } from "lucide-react";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import clsx from "clsx";
import { api, type DayCount, type EventItem, type Facets, type Query } from "./api";
import { DateStrip } from "./components/DateNav";
import { EventCard, EventCardSkeleton, EventRow } from "./components/EventCard";
import { EventDrawer } from "./components/EventDrawer";
const MapView = lazy(() => import("./components/MapView").then((m) => ({ default: m.MapView })));
import { FilterBar } from "./components/Filters";
import { SourcesPage } from "./components/SourcesPage";
import { ScenesPage } from "./components/ScenesPage";
import { addDaysIso, denverToday, fmtLongDay, relDayLabel, timeBucket } from "./lib/format";
import { useAsync, useDebounced, useFavorites, useTheme, useUrlState } from "./lib/hooks";

const TODAY = denverToday();   // initial value only; see useToday() for the live one
const DEFAULTS = {
  view: "events", from: "", to: "", price: "all", category: [] as string[], source: [] as string[], q: "",
  neighborhood: "", time_of_day: "", sort: "time", event: "", layout: "list", scene: [] as string[],
};
const PAGE = 48;
const BUCKETS = ["Morning", "Afternoon", "Evening", "Late night", "Time not listed"] as const;

/** Denver's current date, re-checked every minute so a tab left open past midnight rolls over. */
function useToday() {
  const [today, setToday] = useState(TODAY);
  useEffect(() => {
    const tick = () => setToday(denverToday());
    const t = setInterval(tick, 60_000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", tick); };
  }, []);
  return today;
}

export default function App() {
  const TODAY = useToday();
  const [state, setState] = useUrlState(DEFAULTS);
  const [dark, setDark] = useTheme();
  const { favs, toggle, has } = useFavorites();
  const [facets, setFacets] = useState<Facets | null>(null);
  const [search, setSearch] = useState(state.q);
  const [shown, setShown] = useState(PAGE);
  const [selected, setSelected] = useState<EventItem | null>(null);
  const [showAllOngoing, setShowAllOngoing] = useState(false);
  const [railOpen, setRailOpen] = useState(false);   // phones: collapsed so events show on the first screen
  const [gone, setGone] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const q = useDebounced(search, 300);

  useEffect(() => { api.facets().then(setFacets).catch(() => {}); }, []);
  const [updated, setUpdated] = useState<string>("");
  useEffect(() => {
    fetch("/api/health").then((r) => r.json()).then((h) => {
      if (typeof h.data_age_hours !== "number") return;
      const a = h.data_age_hours;
      setUpdated(a < 1 ? "updated within the hour" : a < 48 ? `updated ${Math.round(a)}h ago` : `updated ${Math.round(a / 24)} days ago`);
    }).catch(() => {});
  }, []);
  useEffect(() => { if (q !== state.q) setState({ q }, true); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setSearch(state.q); }, [state.q]);
  useEffect(() => setShown(PAGE), [state.from, state.to, state.price, state.category, state.source, state.q, state.neighborhood, state.time_of_day, state.sort, state.scene]);

  // keyboard: "/" focuses search
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "/" && !(e.target instanceof HTMLInputElement)) { e.preventDefault(); searchRef.current?.focus(); }
    };
    addEventListener("keydown", h);
    return () => removeEventListener("keydown", h);
  }, []);

  const from = state.from && state.from >= TODAY ? state.from : TODAY;
  // A search looks across the next 60 days (like Eventbrite/Do303) unless a range is already picked.
  const searching = !!state.q.trim();
  const pickedTo = state.to && state.to >= from ? state.to : from;
  const to = searching && pickedTo === from ? addDaysIso(from, 59) : pickedTo;
  const query: Query = {
    from, to, price: state.price as Query["price"],
    category: state.category, source: state.source, q: state.q, neighborhood: state.neighborhood,
    time_of_day: state.time_of_day, sort: state.sort, scene: state.scene,
  };
  const key = JSON.stringify(query);
  const events = useAsync((s) => api.events(query, s), [key]);
  const countsKey = JSON.stringify([query.price, query.category, query.source, query.q, query.neighborhood, query.time_of_day, query.scene, TODAY]);
  const days = useAsync((s) => api.days(query, TODAY, addDaysIso(TODAY, 75), s), [countsKey]);
  const counts = useMemo(() => Object.fromEntries((days.data?.days || []).map((d) => [d.day, d])) as Record<string, DayCount>, [days.data]);

  // deep link: ?event=<id>
  useEffect(() => {
    if (!state.event) { setSelected(null); return; }
    if (selected?.id === state.event) return;
    const local = events.data?.events.find((e) => e.id === state.event) || favs[state.event];
    if (local) setSelected(local);
    else if (!/^[a-f0-9]{8,40}$/.test(state.event)) { setGone(true); setState({ event: "" }, true); }
    else fetch(`/api/events/${encodeURIComponent(state.event)}`).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((e) => {
      if (e && typeof e.id === "string" && typeof e.title === "string" && Array.isArray(e.categories)) setSelected(e);
      else { setGone(true); setState({ event: "" }, true); }   // shared link to an event that's no longer listed
    });
  }, [state.event, events.data]); // eslint-disable-line react-hooks/exhaustive-deps

  // Opening pushes a history entry; closing pops it, so Back closes the drawer instead of reopening it.
  const pushedRef = useRef(false);
  const open = useCallback((e: EventItem) => {
    setSelected(e);
    pushedRef.current = true;
    setState({ event: e.id });
  }, [setState]);
  const close = useCallback(() => {
    setSelected(null);
    if (pushedRef.current) { pushedRef.current = false; history.back(); }
    else setState({ event: "" }, true);
  }, [setState]);
  useEffect(() => { if (!state.event) pushedRef.current = false; }, [state.event]);
  const [sceneNames, setSceneNames] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!state.scene.length || Object.keys(sceneNames).length) return;
    api.scenes().then((d) => setSceneNames(Object.fromEntries(d.scenes.map((x) => [x.key, x.label])))).catch(() => {});
  }, [state.scene.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const sceneLabel = (k: string) => sceneNames[k] || k.replace(/_/g, " ");
  const srcNames = useMemo(() => Object.fromEntries((facets?.sources || []).map((s) => [s.key, s.name])), [facets]);
  const sourceName = useCallback((k: string) => srcNames[k] || k, [srcNames]);

  const list = events.data?.events || [];
  const datedTotal = events.data?.dated_total ?? 0;
  const ongoing = list.filter((e) => e.ongoing);
  // "Nearest to me": distance computed in the browser; the location never leaves the device
  const [here, setHere] = useState<{ lat: number; lng: number } | null>(null);
  const [geoError, setGeoError] = useState("");
  useEffect(() => {
    if (query.sort !== "near" || here) return;
    if (!navigator.geolocation) { setGeoError("Your browser can't share a location."); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => { setHere({ lat: p.coords.latitude, lng: p.coords.longitude }); setGeoError(""); },
      () => setGeoError("Location permission was denied — showing events by start time instead."),
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 },
    );
  }, [query.sort, here]);
  const distanceOf = useCallback((e: EventItem) => {
    if (!here || e.lat == null || e.lng == null) return null;
    const R = 3958.8, toR = Math.PI / 180;
    const dLat = (e.lat - here.lat) * toR, dLng = (e.lng - here.lng) * toR;
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(here.lat * toR) * Math.cos(e.lat * toR) * Math.sin(dLng / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(a));
  }, [here]);
  const datedRaw = list.filter((e) => !e.ongoing);
  const dated = useMemo(() => {
    if (query.sort !== "near" || !here) return datedRaw;
    return [...datedRaw].sort((a, b) => (distanceOf(a) ?? 1e9) - (distanceOf(b) ?? 1e9) || a.start.localeCompare(b.start));
  }, [datedRaw, query.sort, here, distanceOf]); // eslint-disable-line react-hooks/exhaustive-deps
  const visible = dated.slice(0, shown);
  const multiDay = query.from !== query.to;

  const grouped = useMemo(() => {
    const out: { day: string; buckets: { name: string; items: EventItem[] }[] }[] = [];
    const byDay: Record<string, EventItem[]> = {};
    for (const e of visible) (byDay[e.day] ||= []).push(e);
    for (const day of Object.keys(byDay).sort()) {
      const items = byDay[day];
      if (query.sort !== "time") { out.push({ day, buckets: [{ name: "", items }] }); continue; }
      const b: Record<string, EventItem[]> = {};
      for (const e of items) (b[timeBucket(e)] ||= []).push(e);
      out.push({ day, buckets: BUCKETS.filter((n) => b[n]).map((n) => ({ name: n, items: b[n] })) });
    }
    return out;
  }, [visible, query.sort]);

  const freeCount = events.data?.free_total ?? 0;
  const headline = searching
    ? `Results for “${state.q.trim()}”`
    : multiDay
    ? `${fmtLongDay(query.from).replace(/^\w+, /, "")} – ${fmtLongDay(query.to).replace(/^\w+, /, "")}`
    : `${relDayLabel(query.from, TODAY)}${query.from === TODAY || query.from === addDaysIso(TODAY, 1) ? ", " + fmtLongDay(query.from).replace(/^\w+, /, "") : ", " + fmtLongDay(query.from).replace(/^\w+, /, "")}`;

  // refresh saved snapshots from the latest data when the Saved view opens
  const [freshSaved, setFreshSaved] = useState<Record<string, EventItem>>({});
  useEffect(() => {
    if (state.view !== "saved") return;
    const ids = Object.keys(favs);
    if (ids.length) api.byIds(ids).then((r) => setFreshSaved(Object.fromEntries(r.events.map((e) => [e.id, e])))).catch(() => {});
  }, [state.view]); // eslint-disable-line react-hooks/exhaustive-deps
  const savedList = Object.values(favs).map((e) => freshSaved[e.id] || e).sort((a, b) => a.start.localeCompare(b.start));
  const upcomingSaved = savedList.filter((e) => (e.end || e.start).slice(0, 10) >= TODAY);

  return (
    <div className="min-h-screen">
      {/* ---------------------------------------------------------------- header */}
      <a
        href="#results"
        onClick={(ev) => {   // move focus without adding "#results" to the URL/history
          ev.preventDefault();
          const el = document.getElementById("results");
          el?.focus();
          el?.scrollIntoView({ block: "start" });
        }}
        className="sr-only z-50 rounded-lg bg-brand-500 px-4 py-2 font-semibold text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-3">
        Skip to events
      </a>
      <header className="sticky top-0 z-30 border-b border-stone-200/80 bg-white/85 backdrop-blur-xl dark:border-ink-800 dark:bg-ink-950/85">
        <div className="mx-auto flex max-w-7xl items-center gap-3 px-4 py-3">
          <button onClick={() => setState({ view: "events" })} className="flex shrink-0 items-center gap-2" aria-label="Mile High Happenings home">
            <img src="/favicon.svg" alt="" className="h-9 w-9" />
            <span className="hidden font-display text-lg font-extrabold leading-none tracking-tight sm:block">
              Mile High<br /><span className="text-brand-700 dark:text-brand-400">Happenings</span>
            </span>
          </button>
          <div className="relative mx-auto w-full max-w-xl">
            <Search size={17} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-stone-500 dark:text-stone-400" />
            <input
              ref={searchRef}
              value={search}
              onChange={(e) => { setSearch(e.target.value); if (state.view !== "events") setState({ view: "events" }); }}
              placeholder="Search events, venues, artists…"
              aria-label="Search events"
              className="w-full rounded-full border border-stone-200 bg-stone-100/70 py-2.5 pl-10 pr-10 text-[15px] outline-none transition placeholder:text-stone-400 focus:border-brand-400 focus:bg-white focus:ring-4 focus:ring-brand-500/10 dark:border-ink-700 dark:bg-ink-900 dark:focus:bg-ink-900"
            />
            {search ? (
              <button onClick={() => setSearch("")} aria-label="Clear search" className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-stone-500 dark:text-stone-400 hover:bg-stone-200 dark:hover:bg-ink-800">
                <X size={15} />
              </button>
            ) : (
              <kbd className="absolute right-3.5 top-1/2 hidden -translate-y-1/2 rounded border border-stone-300 px-1.5 text-[11px] text-stone-500 dark:text-stone-400 dark:border-ink-700 sm:block">/</kbd>
            )}
          </div>
          <nav className="flex shrink-0 items-center gap-1">
            {[
              { v: "events", label: "Events", icon: CalendarHeart },
              { v: "saved", label: "Saved", icon: Heart, badge: upcomingSaved.length },
              { v: "scenes", label: "Scenes", icon: Flame },
              { v: "sources", label: "Sources", icon: Database },
            ].map((n) => (
              <button
                key={n.v}
                onClick={() => setState({ view: n.v })}
                className={clsx(
                  "relative inline-flex items-center gap-1.5 rounded-full px-3 py-2 text-sm font-semibold transition",
                  state.view === n.v ? "bg-stone-900 text-white dark:bg-white dark:text-ink-950" : "text-stone-600 hover:bg-stone-100 dark:text-stone-300 dark:hover:bg-ink-850",
                )}
                aria-current={state.view === n.v ? "page" : undefined}
                aria-label={n.badge ? `${n.label} (${n.badge})` : n.label}
              >
                <n.icon size={16} /> <span className="hidden md:inline">{n.label}</span>
                {!!n.badge && <span className="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center rounded-full bg-brand-500 px-1 text-[10px] font-bold text-white">{n.badge}</span>}
              </button>
            ))}
            <button onClick={() => setDark(!dark)} className="rounded-full p-2 text-stone-600 hover:bg-stone-100 dark:text-stone-300 dark:hover:bg-ink-850" aria-label="Toggle dark mode">
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
          </nav>
        </div>
      </header>

      {state.view === "sources" && <SourcesPage />}
      {state.view === "scenes" && (
        <ScenesPage onPick={(k) => { setState({ view: "events", scene: [k], from: TODAY, to: addDaysIso(TODAY, 179) }); scrollTo(0, 0); }} />
      )}

      {state.view === "saved" && (
        <main className="mx-auto max-w-7xl px-4 pb-24 pt-8">
          <h1 className="font-display text-3xl font-extrabold tracking-tight">Saved events</h1>
          <p className="mt-1 text-stone-500 dark:text-stone-400">Saved on this device. {upcomingSaved.length} upcoming.</p>
          {upcomingSaved.length > 0 && <CalendarActions ids={upcomingSaved.map((e) => e.id)} />}
          {upcomingSaved.length === 0 ? (
            <Empty title="Nothing saved yet" body="Tap the heart on any event to keep it here." action={() => setState({ view: "events" })} actionLabel="Browse events" />
          ) : (
            <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {upcomingSaved.map((e) => <EventCard key={e.id} e={e} sourceName={sourceName} onOpen={open} saved onSave={toggle} showDate distance={distanceOf(e)} />)}
            </div>
          )}
        </main>
      )}

      {state.view === "events" && (
        <main className="mx-auto max-w-7xl px-4 pb-24">
          {/* -------------------------------------------------------------- hero */}
          <section className="pb-3 pt-4 sm:pb-4 sm:pt-8">
            <p className="hidden items-center gap-1.5 text-sm font-semibold text-brand-700 dark:text-brand-400 sm:flex">
              <Sparkles size={15} /> Denver, CO · {facets ? `${facets.sources_live} live sources` : "Dozens of sources"}{updated ? ` · ${updated}` : ""} · times in Mountain Time
            </p>
            <h1 className="mt-1 font-display text-[26px] font-extrabold leading-tight tracking-tight sm:text-5xl">
              {headline}
            </h1>
            <p className="mt-1 text-stone-600 dark:text-stone-400 sm:mt-2" aria-live="polite">
              {events.loading && !events.data ? "Finding everything happening…" : (
                <>
                  <b className="text-stone-900 dark:text-white">{datedTotal.toLocaleString()}</b> events
                  {query.price === "all" && <> · <b className="text-emerald-700 dark:text-emerald-400">{freeCount.toLocaleString()} free</b></>}
                  {(events.data?.ongoing_total ?? 0) > 0 && <> · {events.data!.ongoing_total} ongoing</>}
                </>
              )}
            </p>
          </section>

          {gone && (
            <div role="status" className="mb-4 flex items-center justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
              That event is no longer listed — it may have been cancelled or already happened.
              <button onClick={() => setGone(false)} aria-label="Dismiss" className="rounded p-1 hover:bg-amber-100 dark:hover:bg-amber-500/20"><X size={15} /></button>
            </div>
          )}
          {searching && (
            <p className="mb-3 text-sm text-stone-500 dark:text-stone-400">Searching the next 60 days. Pick a single day to narrow it down.</p>
          )}
          <div className="space-y-3 sm:space-y-4">
            <DateStrip today={TODAY} from={query.from} to={query.to} counts={counts} maxDay={facets?.range.max}
              onChange={(from, to) => setState({ from, to })} />
            <FilterBar query={query} facets={facets} onChange={(p) => setState(p as Partial<typeof DEFAULTS>)} />
            {state.scene.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="text-stone-500 dark:text-stone-400">Scene:</span>
                {state.scene.map((k) => (
                  <button key={k} className="chip chip-on" onClick={() => setState({ scene: state.scene.filter((x) => x !== k) })}
                    aria-label={`Remove scene filter ${sceneLabel(k)}`}>
                    <Flame size={14} /> {sceneLabel(k)} <X size={13} />
                  </button>
                ))}
                <button className="text-sm font-semibold text-brand-700 underline dark:text-brand-400" onClick={() => setState({ view: "scenes" })}>All scenes</button>
              </div>
            )}
          </div>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 sm:mt-5 sm:gap-3">
            <div className="inline-flex rounded-xl border border-stone-200 bg-white p-1 dark:border-ink-700 dark:bg-ink-900" role="tablist" aria-label="Layout">
              {[{ v: "list", label: "List", icon: LayoutGrid }, { v: "map", label: "Map", icon: MapIcon }].map((t) => (
                <button key={t.v} role="tab" aria-selected={state.layout === t.v} onClick={() => setState({ layout: t.v })}
                  className={clsx("inline-flex min-h-[36px] items-center gap-1.5 rounded-lg px-3 text-sm font-semibold transition",
                    state.layout === t.v ? "bg-stone-900 text-white dark:bg-white dark:text-ink-950" : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-white")}>
                  <t.icon size={15} /> {t.label}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              {query.sort !== "near" && (
                <button className="chip" onClick={() => setState({ sort: "near" })}><Navigation size={14} /> Near me</button>
              )}
              {hasFilter(query) ? (
                <a className="chip" href={feedUrl(query)} title="Subscribe in Google Calendar, Apple Calendar or Outlook; it updates automatically">
                  <CalendarPlus size={14} /> Subscribe<span className="hidden sm:inline"> to these filters</span>
                </a>
              ) : (
                <span className="chip cursor-help border-dashed text-stone-600 dark:text-stone-400" title="Pick a price, category, neighborhood or search first — the whole city is too much for one calendar">
                  <CalendarPlus size={14} /> Subscribe<span className="hidden sm:inline"> (add a filter first)</span>
                </span>
              )}
            </div>
          </div>
          {query.sort === "near" && (geoError || !here) && (
            <p className="mt-3 flex flex-wrap items-center gap-2 text-sm text-stone-500 dark:text-stone-400" role="status">
              {geoError || "Finding your location…"}
              {geoError && (
                <>
                  <button className="font-semibold text-brand-700 underline dark:text-brand-400" onClick={() => { setGeoError(""); setHere(null); setState({ sort: "time" }); setTimeout(() => setState({ sort: "near" }), 0); }}>Try again</button>
                  <button className="font-semibold text-brand-700 underline dark:text-brand-400" onClick={() => { setGeoError(""); setState({ sort: "time" }); }}>Sort by time</button>
                </>
              )}
            </p>
          )}

          {events.error && (
            <div className="mt-8 rounded-2xl border border-red-200 bg-red-50 p-4 text-red-700 dark:border-red-500/30 dark:bg-red-500/10 dark:text-red-300">
              {/failed to fetch|network/i.test(events.error)
                ? "You're offline or the server can't be reached. Check your connection and try again."
                : `Couldn't load events: ${events.error}`}
            </div>
          )}

          {state.layout === "map" && events.data && (
            <Suspense fallback={<div className="skeleton mt-6 h-[68vh] min-h-[420px] rounded-2xl" aria-label="Loading map" />}>
              <MapView events={[...dated, ...ongoing]} onOpen={open} userLocation={here}
                total={events.data.total} truncated={events.data.truncated} />
            </Suspense>
          )}

          {/* ---------------------------------------------------------- ongoing rail */}
          {state.layout !== "map" && ongoing.length > 0 && (
            <section className="mt-6 sm:mt-8">
              <h2 className="mb-3 font-display text-xl font-bold">
                <button
                  className="flex w-full items-baseline gap-2 text-left sm:pointer-events-none"
                  aria-expanded={railOpen}
                  aria-controls="ongoing-rail"
                  onClick={() => setRailOpen((o) => !o)}
                >
                  Ongoing & multi-day <span className="text-sm font-medium text-stone-500 dark:text-stone-400">{ongoing.length}</span>
                  <span className="ml-auto text-sm font-semibold text-brand-700 dark:text-brand-400 sm:hidden">{railOpen ? "Hide" : "Show"}</span>
                </button>
              </h2>
              <div id="ongoing-rail" className={clsx("-mx-4 gap-3 overflow-x-auto px-4 pb-2 no-scrollbar sm:flex", railOpen ? "flex" : "hidden")}>
                {(showAllOngoing ? ongoing : ongoing.slice(0, 10)).map((e) => <EventRow key={e.id} e={e} onOpen={open} sourceName={sourceName} />)}
                {ongoing.length > 10 && (
                  <button onClick={() => setShowAllOngoing((v) => !v)} className="btn-ghost w-40 shrink-0 self-stretch">
                    {showAllOngoing ? "Show fewer" : `Show all ${ongoing.length}`}
                  </button>
                )}
              </div>
            </section>
          )}

          {/* ---------------------------------------------------------- results */}
          <div id="results" tabIndex={-1} hidden={state.layout === "map"} className={clsx("scroll-mt-24 outline-none transition-opacity", events.loading && events.data && "opacity-50")}>
            {events.loading && !events.data && (
              <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {Array.from({ length: 8 }, (_, i) => <EventCardSkeleton key={i} />)}
              </div>
            )}
            {!events.loading && dated.length === 0 && !events.error && (
              <Empty
                title="No events match"
                body={query.price === "free" ? "No free events for these filters — try another day or category." : "Try a different day, or clear a filter."}
                action={() => setState({ category: [], source: [], neighborhood: "", time_of_day: "", price: "all", q: "", scene: [] })}
                actionLabel="Clear filters"
              />
            )}
            {grouped.map((g) => (
              <section key={g.day} className="mt-8">
                {multiDay && (
                  <h2 className="sticky top-[65px] z-20 -mx-4 mb-1 bg-stone-50/90 px-4 py-2 font-display text-2xl font-bold backdrop-blur dark:bg-ink-950/90">
                    {relDayLabel(g.day, TODAY)} <span className="text-stone-500 dark:text-stone-400">· {fmtLongDay(g.day).replace(/^\w+, /, "")}</span>
                  </h2>
                )}
                {g.buckets.map((b) => (
                  <div key={b.name} className="mt-4">
                    {b.name && (
                      <h3 className="mb-3 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">
                        {b.name} <span className="h-px flex-1 bg-stone-200 dark:bg-ink-800" /> {b.items.length}
                      </h3>
                    )}
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                      {b.items.map((e) => (
                        <EventCard key={e.id} e={e} sourceName={sourceName} onOpen={open} saved={has(e.id)} onSave={toggle} distance={distanceOf(e)} />
                      ))}
                    </div>
                  </div>
                ))}
              </section>
            ))}
            {events.data?.truncated && dated.length <= shown && (
              <p className="mt-8 text-center text-sm text-stone-500 dark:text-stone-400">
                That's a lot of events — narrow the date range or add a filter to see the rest.
              </p>
            )}
            {dated.length > shown && (
              <div className="mt-10 flex flex-col items-center gap-2">
                <button className="btn-ghost px-6" onClick={() => setShown((s) => s + PAGE * 2)}>
                  Show more events
                </button>
                <span className="text-xs text-stone-500 dark:text-stone-400">Showing {shown.toLocaleString()} of {datedTotal.toLocaleString()}</span>
              </div>
            )}
          </div>
        </main>
      )}

      <footer className="border-t border-stone-200 py-8 text-center text-xs text-stone-500 dark:text-stone-400 dark:border-ink-800">
        Mile High Happenings gathers public listings from Denver venues and calendars. Always confirm details with the organizer.
        {" "}<button className="underline" onClick={() => setState({ view: "sources" })}>See all sources</button>
      </footer>

      <EventDrawer e={selected} onClose={close} sourceName={sourceName} saved={!!selected && has(selected.id)} onSave={toggle} />
    </div>
  );
}

function Empty({ title, body, action, actionLabel }: { title: string; body: string; action: () => void; actionLabel: string }) {
  return (
    <div className="mt-12 flex flex-col items-center rounded-3xl border border-dashed border-stone-300 px-6 py-16 text-center dark:border-ink-700">
      <div className="grid h-14 w-14 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:text-brand-400 dark:bg-brand-500/10"><CalendarHeart /></div>
      <h3 className="mt-4 font-display text-xl font-bold">{title}</h3>
      <p className="mt-1 max-w-sm text-stone-500 dark:text-stone-400">{body}</p>
      <button className="btn-primary mt-5" onClick={action}>{actionLabel}</button>
    </div>
  );
}


function feedUrl(q: Query) {
  const p = new URLSearchParams();
  if (q.price !== "all") p.set("price", q.price);
  q.category.forEach((c) => p.append("category", c));
  q.source.forEach((c) => p.append("source", c));
  q.scene.forEach((c) => p.append("scene", c));
  if (q.q) p.set("q", q.q);
  if (q.neighborhood) p.set("neighborhood", q.neighborhood);
  if (q.time_of_day) p.set("time_of_day", q.time_of_day);
  return `webcal://${location.host}/api/calendar.ics${p.toString() ? "?" + p : ""}`;
}

function CalendarActions({ ids }: { ids: string[] }) {
  const [copied, setCopied] = useState(false);
  const qs = new URLSearchParams();
  ids.forEach((i) => qs.append("ids", i));
  const https = `${location.origin}/api/calendar.ics?${qs}`;
  return (
    <div className="mt-4 flex flex-wrap gap-2">
      <a className="btn-ghost" href={https} download="my-denver-events.ics"><CalendarPlus size={16} /> Download all ({ids.length})</a>
      <a className="btn-ghost" href={https.replace(/^https?:/, "webcal:")}><CalendarPlus size={16} /> Subscribe (stays updated)</a>
      <button className="btn-ghost" onClick={async () => { try { await navigator.clipboard.writeText(https); setCopied(true); } catch { /* ignore */ } }}>
        <Link2 size={16} /> {copied ? "Feed link copied" : "Copy feed link"}
      </button>
    </div>
  );
}

function hasFilter(q: Query) {
  return q.price !== "all" || q.category.length > 0 || q.scene.length > 0 || q.source.length > 0 || !!q.q || !!q.neighborhood || !!q.time_of_day;
}
