export type PriceType = "free" | "paid" | "unknown";

export interface EventItem {
  id: string;
  source: string;
  source_id: string;
  title: string;
  start: string;
  end: string | null;
  day: string;
  all_day: boolean;
  url: string;
  description: string;
  image: string;
  venue: string;
  address: string;
  neighborhood: string;
  lat: number | null;
  lng: number | null;
  price_min: number | null;
  price_max: number | null;
  price_text: string;
  price_type: PriceType;
  price_inferred: boolean;
  ticket_url: string;
  categories: string[];
  tags: string[];
  age_restriction: string;
  also_on: { source: string; url: string }[];
  ongoing: boolean;
}

export interface EventsResponse {
  total: number; dated_total: number; ongoing_total: number; free_total: number; truncated: boolean;
  from: string; to: string; events: EventItem[];
}
export interface DayCount { day: string; n: number; free: number; paid: number }
export interface Facets {
  categories: { name: string; count: number }[];
  neighborhoods: { neighborhood: string; n: number }[];
  prices: Partial<Record<PriceType, number>>;
  sources: { key: string; name: string; kind: string; kept_count: number; status: string }[];
  sources_live: number;
  range: { min: string; max: string };
}
export interface SourceRow {
  key: string; name: string; homepage: string; platform: string; kind: string; seasonal: number;
  status: "ok" | "error" | "empty" | "seasonal" | "stale"; raw_count: number; kept_count: number; free_count: number;
  paid_count: number; unknown_count: number; duration_s: number; error: string; warnings: string[]; last_run: string;
}
export interface SourcesResponse {
  sources: SourceRow[];
  events_total: number;
  last_run: { started: string; finished: string; raw_total: number; deduped_total: number; sources_ok: number;
    sources_total: number; http_requests: number; window_start: string; window_end: string } | null;
}

export interface Query {
  from: string; to: string; price: "all" | PriceType; category: string[]; source: string[]; q: string;
  neighborhood: string; time_of_day: string; sort: string; scene: string[];
}
export interface SceneRow {
  key: string; label: string; group: string; count: number; next_day: string | null; venues: number; sources: number;
  samples: string[]; status: "covered" | "thin" | "gap";
}
export interface ScenesResponse {
  scenes: SceneRow[]; tagged: boolean; summary: { covered: number; thin: number; gap: number };
}

function qs(params: Record<string, string | string[] | undefined>) {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) v.forEach((x) => u.append(k, x));
    else if (v) u.set(k, v);
  }
  return u.toString();
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(path, { signal });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `Request failed (${r.status})`);
  return r.json();
}

export const api = {
  events: (q: Query, signal?: AbortSignal) =>
    get<EventsResponse>(`/api/events?${qs({ ...q, price: q.price === "all" ? undefined : q.price })}`, signal),
  byIds: (ids: string[]) => get<{ events: EventItem[] }>(`/api/events?${qs({ ids })}`),
  days: (q: Pick<Query, "price" | "category" | "source" | "q" | "neighborhood" | "time_of_day" | "scene">, from: string, to: string,
    signal?: AbortSignal) =>
    get<{ days: DayCount[] }>(`/api/days?${qs({ ...q, from, to, price: q.price === "all" ? undefined : q.price })}`, signal),
  facets: () => get<Facets>("/api/facets"),
  sources: () => get<SourcesResponse>("/api/sources"),
  scenes: () => get<ScenesResponse>("/api/scenes"),
};
