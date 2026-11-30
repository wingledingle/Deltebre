import { useCallback, useEffect, useRef, useState } from "react";
import type { EventItem } from "../api";

function safeGet(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function safeSet(key: string, v: string) {
  try { localStorage.setItem(key, v); } catch { /* private mode */ }
}

/** Sync a flat state object with the URL query string, so every view is linkable. */
export function useUrlState<T extends Record<string, string | string[]>>(defaults: T) {
  const read = useCallback((): T => {
    const p = new URLSearchParams(location.search);
    const out: Record<string, string | string[]> = { ...defaults };
    for (const k of Object.keys(defaults)) {
      if (Array.isArray(defaults[k])) { const v = p.getAll(k); if (v.length) out[k] = v; }
      else { const v = p.get(k); if (v != null) out[k] = v; }
    }
    return out as T;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [state, setState] = useState<T>(read);
  useEffect(() => {
    const onPop = () => setState(read());
    addEventListener("popstate", onPop);
    return () => removeEventListener("popstate", onPop);
  }, [read]);
  const update = useCallback((patch: Partial<T>, replace = false) => {
    setState((prev) => {
      const next = { ...prev, ...patch };
      const p = new URLSearchParams();
      for (const [k, v] of Object.entries(next)) {
        const d = defaults[k];
        if (Array.isArray(v)) v.forEach((x) => p.append(k, x));
        else if (v && v !== d) p.set(k, v);
      }
      const url = `${location.pathname}${p.toString() ? "?" + p : ""}`;
      if (url !== location.pathname + location.search) history[replace ? "replaceState" : "pushState"](null, "", url);
      return next;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return [state, update] as const;
}

export function useFavorites() {
  const [favs, setFavs] = useState<Record<string, EventItem>>(() => {
    try { return JSON.parse(safeGet("favorites") || "{}"); } catch { return {}; }
  });
  useEffect(() => safeSet("favorites", JSON.stringify(favs)), [favs]);
  const toggle = useCallback((e: EventItem) => setFavs((f) => {
    const n = { ...f };
    if (n[e.id]) delete n[e.id]; else n[e.id] = e;
    return n;
  }), []);
  return { favs, toggle, has: (id: string) => !!favs[id] };
}

/** Follows the OS setting until the viewer picks a theme; only an explicit toggle is remembered. */
export function useTheme() {
  const [mq] = useState(() => (typeof matchMedia !== "undefined" ? matchMedia("(prefers-color-scheme: dark)") : null));
  const [choice, setChoice] = useState<string | null>(() => safeGet("theme"));
  const [system, setSystem] = useState(() => !!mq?.matches);
  useEffect(() => {
    if (!mq) return;
    const on = (e: MediaQueryListEvent) => setSystem(e.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, [mq]);
  const dark = choice ? choice === "dark" : system;
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); }, [dark]);
  const setDark = useCallback((d: boolean) => { const v = d ? "dark" : "light"; safeSet("theme", v); setChoice(v); }, []);
  return [dark, setDark] as const;
}

export function useDebounced<T>(value: T, ms = 250) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

/** Fetch with abort-on-change and stale-while-loading. */
export function useAsync<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  useEffect(() => {
    const ac = new AbortController();
    setLoading(true);
    setError("");
    fnRef.current(ac.signal)
      .then((d) => { setData(d); setLoading(false); })
      .catch((e) => { if (e.name !== "AbortError") { setError(String(e.message || e)); setLoading(false); } });
    return () => ac.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading };
}
