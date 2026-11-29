import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import clsx from "clsx";
import { addDays, endOfMonth, format, getDay, startOfMonth } from "date-fns";
import type { DayCount } from "../api";
import { addDaysIso, dayFromIso, isoDay } from "../lib/format";

interface Props {
  today: string;
  from: string;
  to: string;
  counts: Record<string, DayCount>;
  maxDay?: string;
  onChange: (from: string, to: string) => void;
}

function weekendRange(today: string): [string, string] {
  const d = dayFromIso(today);
  const dow = getDay(d); // 0 Sun..6 Sat
  if (dow === 0) return [today, today];
  if (dow === 6) return [today, addDaysIso(today, 1)];
  const fri = addDaysIso(today, 5 - dow);
  return [fri, addDaysIso(fri, 2)];
}

export function DateStrip({ today, from, to, counts, maxDay, onChange }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const [calOpen, setCalOpen] = useState(false);
  const days = useMemo(() => {
    const last = maxDay && maxDay > addDaysIso(today, 30) ? maxDay : addDaysIso(today, 45);
    const out: string[] = [];
    for (let d = today; d <= last && out.length < 75; d = addDaysIso(d, 1)) out.push(d);
    return out;
  }, [today, maxDay]);
  const maxN = Math.max(1, ...Object.values(counts).map((c) => c.n));
  const [wkFrom, wkTo] = weekendRange(today);
  const single = from === to;

  useEffect(() => {
    const el = scroller.current?.querySelector<HTMLElement>(`[data-day="${from}"]`);
    el?.scrollIntoView({ inline: "center", block: "nearest", behavior: "smooth" });
  }, [from]);

  const quick = [
    { label: "Today", f: today, t: today },
    { label: "Tomorrow", f: addDaysIso(today, 1), t: addDaysIso(today, 1) },
    { label: "This weekend", f: wkFrom, t: wkTo },
    { label: "Next 7 days", f: today, t: addDaysIso(today, 6) },
  ];

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 overflow-x-auto no-scrollbar">
        {quick.map((q) => (
          <button key={q.label} onClick={() => onChange(q.f, q.t)} className={clsx("chip", from === q.f && to === q.t && "chip-on")}>
            {q.label}
          </button>
        ))}
        <div className="relative">
          <button onClick={() => setCalOpen((o) => !o)} className={clsx("chip", calOpen && "chip-on")} aria-expanded={calOpen}>
            <CalendarDays size={15} /> Pick a date
          </button>
          {calOpen && (
            <MonthPicker
              today={today}
              selected={from}
              counts={counts}
              onPick={(d) => { onChange(d, d); setCalOpen(false); }}
              onClose={() => setCalOpen(false)}
            />
          )}
        </div>
      </div>

      <div className="relative">
        <button
          aria-label="Scroll dates left"
          onClick={() => scroller.current?.scrollBy({ left: -400, behavior: "smooth" })}
          className="absolute -left-3 top-1/2 z-10 hidden h-9 w-9 -translate-y-1/2 place-items-center rounded-full border border-stone-200 bg-white shadow-card hover:bg-stone-50 dark:border-ink-700 dark:bg-ink-900 md:grid"
        >
          <ChevronLeft size={18} />
        </button>
        <div ref={scroller} className="flex gap-2 overflow-x-auto scroll-smooth py-1 no-scrollbar md:px-1">
          {days.map((d) => {
            const date = dayFromIso(d);
            const c = counts[d];
            const inRange = d >= from && d <= to;
            const active = single ? d === from : inRange;
            const intensity = c ? c.n / maxN : 0;
            const isFirstOfMonth = date.getDate() === 1;
            return (
              <button
                key={d}
                data-day={d}
                onClick={() => onChange(d, d)}
                className={clsx(
                  "group relative flex w-[62px] shrink-0 flex-col items-center rounded-2xl border px-1 pb-2 pt-1.5 transition",
                  active
                    ? "border-stone-900 bg-stone-900 text-white dark:border-white dark:bg-white dark:text-ink-950"
                    : "border-stone-200 bg-white hover:border-stone-300 dark:border-ink-800 dark:bg-ink-900 dark:hover:border-ink-700",
                )}
              >
                <span className={clsx("text-[11px] font-semibold uppercase tracking-wide", active ? "opacity-80" : "text-stone-500 dark:text-stone-400")}>
                  {d === today ? "Today" : format(date, "EEE")}
                </span>
                <span className="font-display text-xl font-bold leading-tight">{format(date, "d")}</span>
                <span className={clsx("text-[10px] font-medium", active ? "opacity-70" : "text-stone-400")}>
                  {isFirstOfMonth || d === today ? format(date, "MMM") : c ? `${c.n}` : "–"}
                </span>
                <span className="mt-1 h-1 w-8 overflow-hidden rounded-full bg-stone-100 dark:bg-ink-800">
                  <span
                    className={clsx("block h-full rounded-full", active ? "bg-brand-400" : "bg-brand-500")}
                    style={{ width: `${Math.max(intensity * 100, c ? 8 : 0)}%` }}
                  />
                </span>
              </button>
            );
          })}
        </div>
        <button
          aria-label="Scroll dates right"
          onClick={() => scroller.current?.scrollBy({ left: 400, behavior: "smooth" })}
          className="absolute -right-3 top-1/2 z-10 hidden h-9 w-9 -translate-y-1/2 place-items-center rounded-full border border-stone-200 bg-white shadow-card hover:bg-stone-50 dark:border-ink-700 dark:bg-ink-900 md:grid"
        >
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}

function MonthPicker({ today, selected, counts, onPick, onClose }: {
  today: string; selected: string; counts: Record<string, DayCount>; onPick: (d: string) => void; onClose: () => void;
}) {
  const [month, setMonth] = useState(() => startOfMonth(dayFromIso(selected)));
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onDoc = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) onClose(); };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    setTimeout(() => document.addEventListener("mousedown", onDoc));
    addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDoc); removeEventListener("keydown", onKey); };
  }, [onClose]);
  const first = startOfMonth(month);
  const last = endOfMonth(month);
  const cells: (Date | null)[] = Array(getDay(first)).fill(null);
  for (let d = first; d <= last; d = addDays(d, 1)) cells.push(d);
  const maxN = Math.max(1, ...Object.values(counts).map((c) => c.n));
  return (
    <div ref={ref} className="card absolute left-0 top-11 z-40 w-[320px] animate-fade-in p-4 shadow-lift">
      <div className="mb-3 flex items-center justify-between">
        <button className="grid h-8 w-8 place-items-center rounded-lg hover:bg-stone-100 dark:hover:bg-ink-800" onClick={() => setMonth(addDays(first, -1))} aria-label="Previous month">
          <ChevronLeft size={16} />
        </button>
        <span className="font-display font-bold">{format(month, "MMMM yyyy")}</span>
        <button className="grid h-8 w-8 place-items-center rounded-lg hover:bg-stone-100 dark:hover:bg-ink-800" onClick={() => setMonth(addDays(last, 1))} aria-label="Next month">
          <ChevronRight size={16} />
        </button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-semibold text-stone-400">
        {["S", "M", "T", "W", "T", "F", "S"].map((d, i) => <span key={i}>{d}</span>)}
      </div>
      <div className="mt-1 grid grid-cols-7 gap-1">
        {cells.map((d, i) => {
          if (!d) return <span key={i} />;
          const iso = isoDay(d);
          const c = counts[iso];
          const past = iso < today;
          const a = c ? 0.12 + 0.6 * (c.n / maxN) : 0;
          return (
            <button
              key={i}
              disabled={past}
              onClick={() => onPick(iso)}
              title={c ? `${c.n} events · ${c.free} free` : "No events loaded"}
              className={clsx(
                "relative aspect-square rounded-lg text-sm font-medium transition",
                past && "cursor-not-allowed text-stone-300 dark:text-ink-700",
                iso === selected && "ring-2 ring-stone-900 dark:ring-white",
                iso === today && "font-extrabold",
                !past && "hover:ring-2 hover:ring-brand-300",
              )}
              style={!past && c ? { backgroundColor: `rgba(254,74,17,${a})` } : undefined}
            >
              {d.getDate()}
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-xs text-stone-500">Shading shows how many events are scheduled each day.</p>
    </div>
  );
}
