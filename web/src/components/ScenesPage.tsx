import { ArrowRight, CircleSlash, Search } from "lucide-react";
import { useMemo, useState } from "react";
import clsx from "clsx";
import { api, type SceneRow } from "../api";
import { fmtLongDay } from "../lib/format";
import { useAsync } from "../lib/hooks";

const STATUS = {
  covered: { label: "Covered", cls: "bg-emerald-50 text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-400" },
  thin: { label: "Thin", cls: "bg-amber-50 text-amber-800 dark:bg-amber-500/10 dark:text-amber-400" },
  gap: { label: "Gap", cls: "bg-red-50 text-red-800 dark:bg-red-500/10 dark:text-red-400" },
} as const;

type Show = "all" | "gap" | "thin" | "covered";

export function ScenesPage({ onPick }: { onPick: (key: string) => void }) {
  const { data, error, loading } = useAsync(() => api.scenes(), []);
  const [show, setShow] = useState<Show>("all");
  const [filter, setFilter] = useState("");
  const groups = useMemo(() => {
    const by: [string, SceneRow[]][] = [];
    for (const s of data?.scenes || []) {
      if (show !== "all" && s.status !== show) continue;
      if (filter && !s.label.toLowerCase().includes(filter.toLowerCase())) continue;
      let g = by.find(([k]) => k === s.group);
      if (!g) by.push((g = [s.group, []]));
      g[1].push(s);
    }
    return by;
  }, [data, show, filter]);

  if (loading) return <div className="mx-auto max-w-6xl px-4 py-16 text-center text-stone-500 dark:text-stone-400">Loading scenes…</div>;
  if (error || !data) return <div className="mx-auto max-w-6xl px-4 py-16 text-center text-red-600">{error}</div>;
  const sm = data.summary;
  const max = Math.max(1, ...data.scenes.map((s) => s.count));

  return (
    <div className="mx-auto max-w-6xl px-4 pb-24 pt-8">
      <h1 className="font-display text-3xl font-extrabold tracking-tight sm:text-4xl">Denver's scenes</h1>
      <p className="mt-2 max-w-2xl text-stone-600 dark:text-stone-400">
        77 Denver subcultures and how many upcoming events our sources reach for each. Red means none of the sources
        list anything for that scene right now. Pick a scene to see its events.
      </p>
      {!data.tagged && (
        <p className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
          The events haven't been tagged yet. The next scrape tags them, or run <code>python -m denver_events scenes</code> now.
        </p>
      )}

      <div className="mt-6 grid grid-cols-3 gap-3">
        {(["covered", "thin", "gap"] as const).map((k) => (
          <button key={k} onClick={() => setShow(show === k ? "all" : k)} aria-pressed={show === k}
            className={clsx("card p-4 text-left transition hover:shadow-md", show === k && "ring-2 ring-stone-900 dark:ring-white")}>
            <p className="text-xs font-semibold uppercase tracking-wider text-stone-500 dark:text-stone-400">{STATUS[k].label}</p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums">{sm[k]}</p>
            <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">
              {k === "covered" ? "5+ upcoming events" : k === "thin" ? "1–4 upcoming events" : "nothing listed"}
            </p>
          </button>
        ))}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <label className="relative flex-1 sm:max-w-xs">
          <Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-stone-400" />
          <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Find a scene"
            className="w-full rounded-xl border border-stone-200 bg-white py-2 pl-9 pr-3 text-sm dark:border-ink-700 dark:bg-ink-900" />
        </label>
        {(["all", "gap", "thin", "covered"] as const).map((k) => (
          <button key={k} className={clsx("chip", show === k && "chip-on")} onClick={() => setShow(k)}>
            {k === "all" ? "All 77" : STATUS[k].label}
          </button>
        ))}
      </div>

      {groups.length === 0 && <p className="mt-10 text-center text-stone-500 dark:text-stone-400">No scenes match.</p>}
      {groups.map(([group, rows]) => (
        <section key={group} className="mt-8">
          <h2 className="mb-3 font-display text-lg font-bold">{group}</h2>
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {rows.map((s) => (
              <li key={s.key}>
                <button onClick={() => s.count && onPick(s.key)} disabled={!s.count}
                  className={clsx("card group flex h-full w-full flex-col p-3.5 text-left transition",
                    s.count ? "hover:shadow-md" : "cursor-default border-dashed opacity-90")}>
                  <div className="flex w-full items-start justify-between gap-2">
                    <span className="font-semibold leading-snug">{s.label}</span>
                    <span className={clsx("shrink-0 rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums", STATUS[s.status].cls)}>
                      {s.status === "gap" ? "Gap" : s.count}
                    </span>
                  </div>
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-stone-100 dark:bg-ink-800" aria-hidden>
                    <div className={clsx("h-full rounded-full", s.status === "covered" ? "bg-emerald-500" : "bg-amber-500")}
                      style={{ width: `${s.count ? Math.max(3, (Math.log(s.count + 1) / Math.log(max + 1)) * 100) : 0}%` }} />
                  </div>
                  {s.count ? (
                    <>
                      <p className="mt-2 line-clamp-2 text-xs text-stone-600 dark:text-stone-400">{s.samples.join(" · ")}</p>
                      <p className="mt-auto flex items-center gap-1 pt-2 text-xs text-stone-500 dark:text-stone-400">
                        {s.next_day ? `Next: ${fmtLongDay(s.next_day)}` : "Ongoing"} · {s.venues} venue{s.venues === 1 ? "" : "s"}
                        <ArrowRight size={12} className="ml-auto transition group-hover:translate-x-0.5" />
                      </p>
                    </>
                  ) : (
                    <p className="mt-2 flex items-center gap-1.5 text-xs text-stone-500 dark:text-stone-400">
                      <CircleSlash size={12} /> None of our sources list events for this scene yet.
                    </p>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="mt-10 max-w-2xl text-xs text-stone-500 dark:text-stone-400">
        Scenes are matched by keywords in each event's title, venue and description, plus a few venues that are a
        scene's home base. Words that mean different things in different places ("house", "metal", "bass") only count
        in the title, so some events will be missed and a few will be tagged wrongly.
      </p>
    </div>
  );
}
