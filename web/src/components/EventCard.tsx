import { Clock, Heart, Layers, MapPin } from "lucide-react";
import { memo, useState } from "react";
import clsx from "clsx";
import type { EventItem } from "../api";
import { catMeta } from "../lib/categories";
import { dailyHours, fmtEventTime, fmtRange, priceLabel } from "../lib/format";

export function eventHref(id: string) {
  const p = new URLSearchParams(location.search);
  p.set("event", id);
  return `${location.pathname}?${p}`;
}

export function PriceBadge({ e, className }: { e: EventItem; className?: string }) {
  const label = priceLabel(e);
  return (
    <span
      title={e.price_inferred ? "Inferred — the source doesn't state a price" : undefined}
      className={clsx(
        "inline-flex items-center rounded-full px-2.5 py-1 text-xs font-bold tracking-wide shadow-sm",
        e.price_type === "free" && "bg-emerald-700 text-white",
        e.price_type === "paid" && "bg-white text-stone-900 dark:bg-ink-950 dark:text-white",
        e.price_type === "unknown" && "bg-white/90 text-stone-500 dark:bg-ink-950/90 dark:text-stone-400",
        className,
      )}
    >
      {label.toUpperCase() === "FREE" ? "FREE" : label}
      {e.price_inferred && <span aria-hidden className="ml-0.5 opacity-60">*</span>}
    </span>
  );
}

export function EventImage({ e, className, iconSize = 34 }: { e: EventItem; className?: string; iconSize?: number }) {
  const [failed, setFailed] = useState(false);
  const meta = catMeta(e.categories[0]);
  const Icon = meta.icon;
  if (e.image && !failed) {
    return (
      <img
        src={e.image}
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className={clsx("h-full w-full object-cover", className)}
      />
    );
  }
  return (
    <div className={clsx("flex h-full w-full items-center justify-center bg-gradient-to-br", meta.gradient, className)}>
      <Icon size={iconSize} className="text-white/85" strokeWidth={1.6} />
    </div>
  );
}

interface Props {
  e: EventItem;
  sourceName: (k: string) => string;
  onOpen: (e: EventItem) => void;
  saved: boolean;
  onSave: (e: EventItem) => void;
  showDate?: boolean;
  distance?: number | null;
}

function EventCardInner({ e, sourceName, onOpen, saved, onSave, showDate, distance }: Props) {
  const meta = catMeta(e.categories[0]);
  const CatIcon = meta.icon;
  return (
    <article className="group card relative flex flex-row overflow-hidden transition-all sm:flex-col focus-within:ring-2 focus-within:ring-brand-500 hover:-translate-y-0.5 hover:shadow-lift">
      <div className="relative w-28 shrink-0 self-stretch overflow-hidden bg-stone-100 dark:bg-ink-800 sm:aspect-[16/9] sm:w-auto sm:self-auto">
        <EventImage e={e} className="transition-transform duration-500 group-hover:scale-[1.04]" />
        <div className="absolute inset-0 flex items-start justify-between gap-1 p-1.5 sm:bottom-auto sm:p-2.5">
          <PriceBadge e={e} className="max-sm:absolute max-sm:bottom-1.5 max-sm:left-1.5 max-sm:!px-2 max-sm:!py-0.5 max-sm:text-[11px]" />
          <button
            type="button"
            aria-label={saved ? "Remove from saved" : "Save event"}
            aria-pressed={saved}
            onClick={(ev) => { ev.stopPropagation(); onSave(e); }}
            className={clsx(
              "relative z-10 ml-auto grid h-8 w-8 place-items-center rounded-full backdrop-blur transition",
              saved ? "bg-brand-500 text-white" : "bg-black/35 text-white opacity-90 hover:bg-black/55",
            )}
          >
            <Heart size={15} fill={saved ? "currentColor" : "none"} />
          </button>
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-3 sm:gap-2 sm:p-4">
        <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide">
          <CatIcon size={13} className={meta.hue} />
          <span className={meta.hue}>{e.categories[0] || "Event"}</span>
          {e.categories.length > 1 && (
            <span className="truncate font-medium normal-case tracking-normal text-stone-500 dark:text-stone-400">· {e.categories.slice(1, 3).join(", ")}</span>
          )}
        </div>
        <h3 className="line-clamp-2 font-display text-[15px] font-bold sm:text-[17px] leading-snug text-stone-900 dark:text-white">
          <a
            href={eventHref(e.id)}
            onClick={(ev) => {
              if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
              ev.preventDefault();
              onOpen(e);
            }}
            className="outline-none after:absolute after:inset-0 after:content-['']"
          >
            {e.title}
          </a>
        </h3>
        <div className="mt-auto space-y-0.5 pt-0.5 text-[13px] text-stone-600 dark:text-stone-400 sm:space-y-1 sm:pt-1 sm:text-sm">
          <p className="flex items-center gap-1.5">
            <Clock size={14} className="shrink-0 text-stone-500 dark:text-stone-400" />
            <span className="truncate">
              {showDate || e.ongoing ? `${fmtRange(e)}${e.ongoing ? dailyHours(e) : " · " + fmtEventTime(e)}` : fmtEventTime(e)}
            </span>
          </p>
          {e.venue && (
            <p className="flex items-center gap-1.5">
              <MapPin size={14} className="shrink-0 text-stone-500 dark:text-stone-400" />
              <span className="truncate">{e.venue}{e.neighborhood ? ` · ${e.neighborhood}` : ""}</span>
              {distance != null && <span className="ml-auto shrink-0 font-semibold text-stone-700 dark:text-stone-300">{distance < 0.1 ? "< 0.1" : distance.toFixed(1)} mi</span>}
            </p>
          )}
        </div>
        <div className="hidden items-center justify-between border-t border-stone-100 pt-2.5 text-xs sm:flex text-stone-500 dark:text-stone-400 dark:border-ink-800">
          <span className="truncate">via {sourceName(e.source)}</span>
          {e.also_on.length > 0 && (
            <span className="flex shrink-0 items-center gap-1" title={e.also_on.map((a) => sourceName(a.source)).join(", ")}>
              <Layers size={12} /> +{e.also_on.length} source{e.also_on.length > 1 ? "s" : ""}
            </span>
          )}
        </div>
      </div>
    </article>
  );
}

export const EventCard = memo(EventCardInner);

export function EventCardSkeleton() {
  return (
    <div className="card overflow-hidden">
      <div className="skeleton aspect-[16/9]" />
      <div className="space-y-3 p-4">
        <div className="skeleton h-3 w-24 rounded" />
        <div className="skeleton h-5 w-11/12 rounded" />
        <div className="skeleton h-4 w-2/3 rounded" />
        <div className="skeleton h-4 w-1/2 rounded" />
      </div>
    </div>
  );
}

/** Compact row used in "Ongoing" rail and list mode. */
export function EventRow({ e, onOpen, sourceName }: { e: EventItem; onOpen: (e: EventItem) => void; sourceName: (k: string) => string }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(e)}
      className="card group flex w-72 shrink-0 items-center gap-3 p-2.5 text-left transition hover:shadow-lift"
    >
      <div className="h-16 w-16 shrink-0 overflow-hidden rounded-xl">
        <EventImage e={e} iconSize={22} />
      </div>
      <div className="min-w-0 flex-1">
        <p className="line-clamp-2 text-sm font-semibold leading-snug">{e.title}</p>
        <p className="mt-0.5 truncate text-xs text-stone-500 dark:text-stone-400">{fmtRange(e)} · {e.venue || sourceName(e.source)}</p>
        <PriceBadge e={e} className="mt-1 !px-2 !py-0.5 !text-[10px] !shadow-none ring-1 ring-stone-200 dark:ring-ink-700" />
      </div>
    </button>
  );
}
