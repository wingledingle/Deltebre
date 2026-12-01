import { ArrowDownUp, Check, ChevronDown, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import clsx from "clsx";
import type { Facets, Query } from "../api";
import { CATEGORY_ORDER, catMeta } from "../lib/categories";

interface Props {
  query: Query;
  facets: Facets | null;
  onChange: (patch: Partial<Query>) => void;
}

const PRICES: { v: Query["price"]; label: string }[] = [
  { v: "all", label: "All prices" },
  { v: "free", label: "Free" },
  { v: "paid", label: "Paid" },
];
const TIMES = [
  { v: "", label: "Any time" }, { v: "morning", label: "Morning" }, { v: "afternoon", label: "Afternoon" },
  { v: "evening", label: "Evening" }, { v: "night", label: "Late night" },
];
const SORTS = [{ v: "time", label: "Start time" }, { v: "near", label: "Nearest to me" }, { v: "price", label: "Free first, then price" }, { v: "title", label: "A–Z" }];

function Popover({ label, active, children, icon, align = "left" }: {
  label: ReactNode; active?: boolean; children: (close: () => void) => ReactNode; icon?: ReactNode; align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const k = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", h);
    addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); removeEventListener("keydown", k); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button className={clsx("chip", active && "chip-on")} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {icon}{label}<ChevronDown size={14} className={clsx("transition", open && "rotate-180")} />
      </button>
      {open && (
        <div className={clsx("card absolute top-11 z-40 max-h-[60vh] w-64 animate-fade-in overflow-y-auto p-1.5 shadow-lift", align === "right" ? "right-0" : "left-0")}>
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

function Option({ on, onClick, children, count }: { on: boolean; onClick: () => void; children: ReactNode; count?: number }) {
  return (
    <button onClick={onClick} className={clsx("flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-stone-100 dark:hover:bg-ink-800", on && "font-semibold")}>
      <span className={clsx("grid h-4 w-4 shrink-0 place-items-center rounded border", on ? "border-brand-500 bg-brand-500 text-white" : "border-stone-300 dark:border-ink-700")}>
        {on && <Check size={11} strokeWidth={3} />}
      </span>
      <span className="flex-1 truncate">{children}</span>
      {count != null && <span className="text-xs tabular-nums text-stone-500 dark:text-stone-400">{count.toLocaleString()}</span>}
    </button>
  );
}

export function FilterBar({ query, facets, onChange }: Props) {
  const catCounts = Object.fromEntries((facets?.categories || []).map((c) => [c.name, c.count]));
  const cats = CATEGORY_ORDER.filter((c) => catCounts[c]);
  const toggleCat = (c: string) =>
    onChange({ category: query.category.includes(c) ? query.category.filter((x) => x !== c) : [...query.category, c] });
  const toggleSrc = (s: string) =>
    onChange({ source: query.source.includes(s) ? query.source.filter((x) => x !== s) : [...query.source, s] });
  const [more, setMore] = useState(false);
  const moreCount = query.source.length + (query.neighborhood ? 1 : 0) + (query.time_of_day ? 1 : 0) + (query.sort !== "time" ? 1 : 0);
  const activeCount = query.category.length + query.source.length + (query.neighborhood ? 1 : 0) +
    (query.time_of_day ? 1 : 0) + (query.price !== "all" ? 1 : 0) + (query.q ? 1 : 0);

  return (
    <div className="space-y-2 sm:space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="inline-flex rounded-full border border-stone-200 bg-white p-1 dark:border-ink-700 dark:bg-ink-900" role="radiogroup" aria-label="Price">
          {PRICES.map((p) => (
            <button
              key={p.v}
              role="radio"
              aria-checked={query.price === p.v}
              onClick={() => onChange({ price: p.v })}
              className={clsx(
                "min-h-[36px] rounded-full px-3.5 py-1.5 text-sm font-semibold transition",
                query.price === p.v
                  ? p.v === "free" ? "bg-emerald-700 text-white" : "bg-stone-900 text-white dark:bg-white dark:text-ink-950"
                  : "text-stone-600 hover:text-stone-900 dark:text-stone-400 dark:hover:text-white",
              )}
            >
              {p.label}
            </button>
          ))}
        </div>

        <button
          className={clsx("chip sm:hidden", moreCount > 0 && "chip-on")}
          aria-expanded={more}
          aria-controls="more-filters"
          onClick={() => setMore((m) => !m)}
        >
          <SlidersHorizontal size={14} /> {more ? "Fewer filters" : "More filters"}{moreCount ? ` (${moreCount})` : ""}
        </button>
        <div id="more-filters" className={clsx("w-full flex-wrap items-center gap-2 sm:flex sm:w-auto sm:flex-1", more ? "flex" : "hidden")}>
          <Popover label={TIMES.find((t) => t.v === query.time_of_day)?.label || "Any time"} active={!!query.time_of_day}>
            {(close) => TIMES.map((t) => (
              <Option key={t.v} on={query.time_of_day === t.v} onClick={() => { onChange({ time_of_day: t.v }); close(); }}>{t.label}</Option>
            ))}
          </Popover>

          {facets && facets.neighborhoods.length > 0 && (
            <Popover label={query.neighborhood || "Neighborhood"} active={!!query.neighborhood}>
              {(close) => (
                <>
                  <Option on={!query.neighborhood} onClick={() => { onChange({ neighborhood: "" }); close(); }}>All neighborhoods</Option>
                  {facets.neighborhoods.map((n) => (
                    <Option key={n.neighborhood} count={n.n} on={query.neighborhood === n.neighborhood}
                      onClick={() => { onChange({ neighborhood: n.neighborhood }); close(); }}>{n.neighborhood}</Option>
                  ))}
                </>
              )}
            </Popover>
          )}

          {facets && (
            <Popover icon={<SlidersHorizontal size={14} />} label={query.source.length ? `${query.source.length} source${query.source.length > 1 ? "s" : ""}` : "Sources"} active={query.source.length > 0}>
              {() => (
                <>
                  {query.source.length > 0 && <Option on={false} onClick={() => onChange({ source: [] })}>Clear sources</Option>}
                  {facets.sources.filter((s) => s.kept_count > 0).sort((a, b) => b.kept_count - a.kept_count).map((s) => (
                    <Option key={s.key} count={s.kept_count} on={query.source.includes(s.key)} onClick={() => toggleSrc(s.key)}>{s.name}</Option>
                  ))}
                </>
              )}
            </Popover>
          )}

          <div className="ml-auto">
            <Popover icon={<ArrowDownUp size={14} />} label={SORTS.find((s) => s.v === query.sort)?.label} align="right">
              {(close) => SORTS.map((s) => (
                <Option key={s.v} on={query.sort === s.v} onClick={() => { onChange({ sort: s.v }); close(); }}>{s.label}</Option>
              ))}
            </Popover>
          </div>
        </div>
      </div>

      <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 no-scrollbar sm:mx-0 sm:flex-wrap sm:px-0">
        {cats.map((c) => {
          const M = catMeta(c).icon;
          const on = query.category.includes(c);
          return (
            <button key={c} onClick={() => toggleCat(c)} className={clsx("chip", on && "chip-on")} aria-pressed={on}>
              <M size={14} className={on ? "" : catMeta(c).hue} /> {c}
            </button>
          );
        })}
        {activeCount > 0 && (
          <button
            onClick={() => onChange({ category: [], source: [], neighborhood: "", time_of_day: "", price: "all", q: "" })}
            className="chip !border-dashed text-brand-700 dark:text-brand-400"
          >
            <X size={14} /> Clear all ({activeCount})
          </button>
        )}
      </div>
    </div>
  );
}
