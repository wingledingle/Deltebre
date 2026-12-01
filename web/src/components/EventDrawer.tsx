import {
  CalendarPlus, Check, Clock, ExternalLink, Heart, Info, Layers, MapPin, Share2, Ticket, X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import clsx from "clsx";
import type { EventItem } from "../api";
import { catMeta } from "../lib/categories";
import { dailyHours, fmtEventTime, fmtLongDay, fmtRange, googleCalUrl, hostOf, mapsUrl, priceLabel } from "../lib/format";
import { EventImage } from "./EventCard";

interface Props {
  e: EventItem | null;
  onClose: () => void;
  sourceName: (k: string) => string;
  saved: boolean;
  onSave: (e: EventItem) => void;
}

export function EventDrawer({ e: listEvent, onClose, sourceName, saved, onSave }: Props) {
  const [copied, setCopied] = useState(false);
  const [full, setFull] = useState<EventItem | null>(null);
  const panel = useRef<HTMLDivElement>(null);
  const isOpen = !!listEvent;

  // list rows carry a short description; load the full record
  useEffect(() => {
    setFull(null);
    setCopied(false);
    if (!listEvent) return;
    const ac = new AbortController();
    fetch(`/api/events/${listEvent.id}`, { signal: ac.signal })
      .then((r) => (r.ok ? r.json() : null)).then((d) => d && setFull(d)).catch(() => {});
    return () => ac.abort();
  }, [listEvent]);

  useEffect(() => {
    if (!isOpen) return;
    const opener = document.activeElement as HTMLElement | null;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") { onClose(); return; }
      if (ev.key !== "Tab" || !panel.current) return;
      const f = [...panel.current.querySelectorAll<HTMLElement>("a[href], button:not([disabled]), [tabindex='0']")];
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (ev.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) {
        ev.preventDefault(); last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault(); first.focus();
      }
    };
    addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel.current?.focus();
    return () => {
      removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
      if (opener && document.contains(opener)) opener.focus();
    };
  }, [isOpen, onClose]);

  if (!listEvent) return null;
  const e = full && full.id === listEvent.id ? full : listEvent;
  const meta = catMeta(e.categories[0]);
  const ticket = e.ticket_url || e.url;

  const share = async () => {
    const url = `${location.origin}/?event=${e.id}`;
    try {
      if (navigator.share) await navigator.share({ title: e.title, url });
      else { await navigator.clipboard.writeText(url); setCopied(true); }
    } catch { /* user cancelled */ }
  };

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
      <div className="absolute inset-0 animate-fade-in bg-black/45 backdrop-blur-[2px]" onClick={onClose} />
      <div
        ref={panel}
        tabIndex={-1}
        className={clsx(
          "absolute flex flex-col overflow-hidden bg-white shadow-2xl outline-none dark:bg-ink-900",
          "inset-x-0 bottom-0 max-h-[92vh] animate-slide-up rounded-t-3xl",
          "sm:inset-y-0 sm:left-auto sm:right-0 sm:max-h-none sm:w-[520px] sm:animate-slide-in sm:rounded-none",
        )}
      >
        <div className="relative h-56 shrink-0 sm:h-64">
          <EventImage e={e} iconSize={56} />
          <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-black/0 to-black/20" />
          <button
            onClick={onClose}
            aria-label="Close"
            className="absolute right-3 top-3 grid h-9 w-9 place-items-center rounded-full bg-black/45 text-white backdrop-blur hover:bg-black/65"
          >
            <X size={18} />
          </button>
          <div className="absolute bottom-3 left-4 flex gap-2">
            {e.categories.map((c) => {
              const M = catMeta(c).icon;
              return (
                <span key={c} className="inline-flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-1 text-xs font-semibold text-stone-800 backdrop-blur">
                  <M size={12} /> {c}
                </span>
              );
            })}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-5 pb-28 pt-5 sm:px-6">
          <h2 id="drawer-title" className="font-display text-2xl font-extrabold leading-tight text-stone-900 dark:text-white">
            {e.title}
          </h2>

          <div className="mt-5 space-y-4 text-[15px]">
            <div className="flex gap-3">
              <Clock className="mt-0.5 shrink-0 text-stone-500 dark:text-stone-400" size={18} />
              <div>
                <h3 className="sr-only">When</h3>
                <p className="font-semibold">{e.ongoing ? fmtRange(e) : fmtLongDay(e.start.slice(0, 10))}</p>
                <p className="text-stone-500 dark:text-stone-400">{e.ongoing ? (e.all_day ? "Multi-day" : `Daily${dailyHours(e).replace(" ·", "")} MT`) : `${fmtEventTime(e)}${e.all_day ? "" : " MT"}`}</p>
              </div>
            </div>
            {(e.venue || e.address) && (
              <div className="flex gap-3">
                <MapPin className="mt-0.5 shrink-0 text-stone-500 dark:text-stone-400" size={18} />
                <div className="min-w-0">
                  <h3 className="sr-only">Where</h3>
                  <p className="font-semibold">{e.venue || "Location"}</p>
                  {e.address && <p className="text-stone-500 dark:text-stone-400">{e.address}</p>}
                  {e.neighborhood && <p className="text-stone-500 dark:text-stone-400">{e.neighborhood}</p>}
                  <a href={mapsUrl(e)} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-sm font-semibold text-brand-700 hover:underline dark:text-brand-400">
                    Open in Maps <ExternalLink size={13} />
                  </a>
                </div>
              </div>
            )}
            <div className="flex gap-3">
              <Ticket className="mt-0.5 shrink-0 text-stone-500 dark:text-stone-400" size={18} />
              <div>
                <h3 className="sr-only">Price</h3>
                <p className={clsx("font-semibold", e.price_type === "free" && "text-emerald-700 dark:text-emerald-400")}>
                  {priceLabel(e)}
                  {e.price_text && e.price_text !== priceLabel(e) && e.price_text.toLowerCase() !== "free" && (
                    <span className="font-normal text-stone-500 dark:text-stone-400"> · {e.price_text}</span>
                  )}
                </p>
                {e.price_inferred && (
                  <p className="mt-0.5 flex items-center gap-1 text-xs text-stone-500 dark:text-stone-400">
                    <Info size={12} className="shrink-0" />
                    {e.price_type === "free"
                      ? "No admission fee is listed by the source — confirm with the organizer."
                      : "Sold through a ticketing site; the source doesn't list the price."}
                  </p>
                )}
                {e.price_type === "unknown" && (
                  <p className="mt-0.5 text-xs text-stone-500 dark:text-stone-400">The source didn't say — check the listing.</p>
                )}
                {e.age_restriction && <p className="text-sm text-stone-500 dark:text-stone-400">{e.age_restriction}</p>}
              </div>
            </div>
          </div>

          <div className="mt-6 grid grid-cols-2 gap-2">
            <a href={googleCalUrl(e)} target="_blank" rel="noreferrer" className="btn-ghost">
              <CalendarPlus size={16} /> Google Cal
            </a>
            <a href={`/api/events/${e.id}.ics`} className="btn-ghost">
              <CalendarPlus size={16} /> .ics file
            </a>
            <button onClick={() => onSave(e)} className={clsx("btn-ghost", saved && "!border-brand-500 !text-brand-700 dark:text-brand-400 dark:!text-brand-400")}>
              <Heart size={16} fill={saved ? "currentColor" : "none"} /> {saved ? "Saved" : "Save"}
            </button>
            <button onClick={share} className="btn-ghost">
              {copied ? <Check size={16} /> : <Share2 size={16} />} {copied ? "Link copied" : "Share"}
            </button>
          </div>

          {e.description && (
            <section className="mt-7">
              <h3 className="text-xs font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">About</h3>
              <p className="mt-2 whitespace-pre-line text-[15px] leading-relaxed text-stone-700 dark:text-stone-300">
                {e.description}
              </p>
            </section>
          )}

          {e.tags.filter((t) => !["recurring", "run"].includes(t)).length > 0 && (
            <div className="mt-5 flex flex-wrap gap-1.5">
              {e.tags.filter((t) => !["recurring", "run"].includes(t)).slice(0, 8).map((t) => (
                <span key={t} className="rounded-md bg-stone-100 px-2 py-0.5 text-xs text-stone-600 dark:bg-ink-800 dark:text-stone-400">{t}</span>
              ))}
            </div>
          )}

          <section className="mt-7 rounded-2xl bg-stone-50 p-4 dark:bg-ink-850">
            <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-stone-500 dark:text-stone-400">
              <Layers size={13} /> Listed on
            </h3>
            <ul className="mt-2 space-y-1.5 text-sm">
              {[{ source: e.source, url: e.url }, ...e.also_on].map((s) => (
                <li key={s.source} className="flex items-center justify-between gap-3">
                  <span className="font-medium">{sourceName(s.source)}</span>
                  {s.url && (
                    <a href={s.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 truncate text-brand-700 hover:underline dark:text-brand-400">
                      {hostOf(s.url)} <ExternalLink size={12} />
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </div>

        <div className="absolute inset-x-0 bottom-0 border-t border-stone-200 bg-white/95 p-4 backdrop-blur dark:border-ink-800 dark:bg-ink-900/95">
          <a href={ticket} target="_blank" rel="noreferrer" className={clsx("btn-primary w-full !py-3 text-base", meta && "")}>
            {e.price_type === "free" ? "View event details" : e.ticket_url ? "Get tickets" : "View event"}
            <ExternalLink size={16} />
          </a>
        </div>
      </div>
    </div>
  );
}
