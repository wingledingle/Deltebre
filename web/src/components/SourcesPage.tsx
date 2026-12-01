import { AlertTriangle, CheckCircle2, CircleDashed, ExternalLink, Snowflake, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import clsx from "clsx";
import { formatDistanceToNow, parseISO } from "date-fns";
import { api, type SourceRow } from "../api";
import { useAsync } from "../lib/hooks";

const KIND_LABEL: Record<string, string> = {
  aggregator: "City-wide aggregators", venue: "Venues & attractions", library: "Libraries", university: "Universities",
  sports: "Pro sports (home games)", district: "Districts & markets",
};

function Status({ s }: { s: SourceRow }) {
  const map = {
    ok: { icon: CheckCircle2, cls: "text-emerald-800 bg-emerald-50 dark:bg-emerald-500/10 dark:text-emerald-400", label: "Live" },
    seasonal: { icon: Snowflake, cls: "text-sky-800 bg-sky-50 dark:bg-sky-500/10 dark:text-sky-400", label: "Off-season" },
    empty: { icon: CircleDashed, cls: "text-amber-800 bg-amber-50 dark:bg-amber-500/10 dark:text-amber-400", label: "No events" },
    error: { icon: XCircle, cls: "text-red-800 bg-red-50 dark:bg-red-500/10 dark:text-red-400", label: "Error" },
    stale: { icon: AlertTriangle, cls: "text-amber-800 bg-amber-50 dark:bg-amber-500/10 dark:text-amber-400", label: "Using last good run" },
  }[s.status];
  const I = map.icon;
  return (
    <span className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold", map.cls)} title={s.error || undefined}>
      <I size={12} /> {map.label}
    </span>
  );
}

export function SourcesPage() {
  const { data, error, loading } = useAsync((s) => api.sources().then((d) => { void s; return d; }), []);
  const [sort, setSort] = useState<"kind" | "count">("kind");
  const groups = useMemo(() => {
    if (!data) return [];
    const by: Record<string, SourceRow[]> = {};
    for (const s of data.sources) (by[sort === "kind" ? s.kind : "all"] ||= []).push(s);
    for (const k of Object.keys(by)) by[k].sort((a, b) => b.raw_count - a.raw_count);
    const order = ["aggregator", "venue", "district", "library", "university", "sports", "all"];
    return Object.entries(by).sort(([a], [b]) => order.indexOf(a) - order.indexOf(b));
  }, [data, sort]);

  if (loading) return <div className="mx-auto max-w-6xl px-4 py-16 text-center text-stone-500 dark:text-stone-400">Loading source health…</div>;
  if (error || !data) return <div className="mx-auto max-w-6xl px-4 py-16 text-center text-red-600">{error}</div>;
  const run = data.last_run;
  const live = data.sources.filter((s) => s.status === "ok").length;
  const seasonal = data.sources.filter((s) => s.status === "seasonal").length;
  const down = data.sources.length - live - seasonal;
  const raw = data.sources.reduce((a, s) => a + s.raw_count, 0);

  return (
    <div className="mx-auto max-w-6xl px-4 pb-24 pt-8">
      <h1 className="font-display text-3xl font-extrabold tracking-tight sm:text-4xl">Where the events come from</h1>
      <p className="mt-2 max-w-2xl text-stone-600 dark:text-stone-400">
        Every listing on Mile High Happenings is gathered automatically from these Denver sources ({live} live right now),
        then cleaned up, sorted into free or paid, tagged by category, and merged when the same event shows up in more than one place.
      </p>

      <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          { k: "Live sources", v: `${live}`, sub: `${seasonal} off-season${down ? ` · ${down} need attention` : ""} · ${data.sources.length} total` },
          { k: "Listings collected", v: raw.toLocaleString() },
          { k: "Unique events", v: data.events_total.toLocaleString() },
          { k: "Last refresh", v: run ? formatDistanceToNow(parseISO(run.finished || run.started), { addSuffix: true }) : "—" },
        ].map((x) => (
          <div key={x.k} className="card p-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-stone-500 dark:text-stone-400">{x.k}</p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums">{x.v}</p>
            {"sub" in x && x.sub && <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">{x.sub}</p>}
          </div>
        ))}
      </div>
      {run && (
        <p className="mt-3 text-xs text-stone-500 dark:text-stone-400">
          Last run gathered {run.raw_total.toLocaleString()} listings with {run.http_requests.toLocaleString()} HTTP requests
          and merged them into {run.deduped_total.toLocaleString()} unique events covering {run.window_start.slice(0, 10)} → {run.window_end.slice(0, 10)}.
        </p>
      )}

      <div className="mt-8 flex gap-2">
        <button className={clsx("chip", sort === "kind" && "chip-on")} onClick={() => setSort("kind")}>Group by type</button>
        <button className={clsx("chip", sort === "count" && "chip-on")} onClick={() => setSort("count")}>Sort by volume</button>
      </div>

      {groups.map(([kind, rows]) => (
        <section key={kind} className="mt-6">
          {sort === "kind" && <h2 className="mb-2 text-sm font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">{KIND_LABEL[kind] || kind} · {rows.length}</h2>}
          <div className="card overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="border-b border-stone-200 text-left text-xs uppercase tracking-wider text-stone-500 dark:text-stone-400 dark:border-ink-800">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Source</th>
                  <th className="px-3 py-2.5 font-semibold">Status</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Listings</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Free</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Paid</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Unique</th>
                  <th className="px-3 py-2.5 font-semibold">Method</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Time</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.key} className="border-b border-stone-100 last:border-0 dark:border-ink-850">
                    <td className="px-4 py-2.5">
                      <a href={s.homepage} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold hover:text-brand-600">
                        {s.name} <ExternalLink size={12} className="text-stone-500 dark:text-stone-400" />
                      </a>
                      {s.error && <p className="mt-0.5 flex items-center gap-1 text-xs text-red-600"><AlertTriangle size={11} />{s.error.slice(0, 90)}</p>}
                      {s.warnings.filter((w) => /dropped|filtered/.test(w)).map((w) => (
                        <p key={w} className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">{w}</p>
                      ))}
                    </td>
                    <td className="px-3 py-2.5"><Status s={s} /></td>
                    <td className="px-3 py-2.5 text-right font-semibold tabular-nums">{s.raw_count.toLocaleString()}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-emerald-700 dark:text-emerald-400">{s.free_count.toLocaleString()}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums">{s.paid_count.toLocaleString()}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-stone-500 dark:text-stone-400">{s.kept_count.toLocaleString()}</td>
                    <td className="px-3 py-2.5 text-stone-500 dark:text-stone-400">{s.platform}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-stone-500 dark:text-stone-400">{s.duration_s.toFixed(1)}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
      <p className="mt-6 text-xs text-stone-500 dark:text-stone-400">
        "Unique" counts events after cross-source merging; duplicates are credited to the most authoritative source (usually the venue itself)
        and the others are shown as "also listed on". Off-season sources (summer concert series, MLB) are checked every run.
      </p>
    </div>
  );
}
