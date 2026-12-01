import { useEffect, useMemo, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "leaflet.markercluster";
import "leaflet.markercluster/dist/MarkerCluster.css";
import "leaflet.markercluster/dist/MarkerCluster.Default.css";
import { MapPinOff } from "lucide-react";
import type { EventItem } from "../api";
import { fmtEventTime, fmtRange, priceLabel } from "../lib/format";

const DENVER: L.LatLngTuple = [39.7392, -104.9903];

function esc(s: string) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
}

function pinIcon(e: EventItem) {
  const cls = e.price_type === "free" ? "pin-free" : e.price_type === "paid" ? "pin-paid" : "pin-unknown";
  return L.divIcon({ className: "", html: `<span class="event-pin ${cls}"></span>`, iconSize: [18, 18], iconAnchor: [9, 9] });
}

interface Props {
  events: EventItem[];
  onOpen: (e: EventItem) => void;
  userLocation: { lat: number; lng: number } | null;
  total?: number;
  truncated?: boolean;
}

/** Clustered map of the current results. Pins are colored by price; clicking a pin's title opens the detail panel. */
export function MapView({ events, onOpen, userLocation, total, truncated }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.MarkerClusterGroup | null>(null);
  const me = useRef<L.CircleMarker | null>(null);
  const byIdRef = useRef<Record<string, EventItem>>({});
  const openRef = useRef(onOpen);
  openRef.current = onOpen;

  const located = useMemo(() => events.filter((e) => e.lat != null && e.lng != null), [events]);

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = L.map(el.current, { center: DENVER, zoom: 11, scrollWheelZoom: true, zoomControl: true });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(m);
    layer.current = L.markerClusterGroup({ showCoverageOnHover: false, maxClusterRadius: 45, spiderfyOnMaxZoom: true });
    m.addLayer(layer.current);
    // Leaflet stops click propagation inside popups, so wire the popup's button when it opens
    m.on("popupopen", (pe) => {
      const btn = pe.popup.getElement()?.querySelector<HTMLButtonElement>("[data-open]");
      if (!btn) return;
      const src = (pe.popup as unknown as { _source?: L.Marker })._source;
      btn.onclick = () => {
        const hit = byIdRef.current[btn.dataset.open || ""];
        if (!hit) return;
        const pinEl = src?.getElement();
        m.closePopup();
        pinEl?.focus();              // the drawer returns focus here when it closes
        openRef.current(hit);
      };
      btn.focus();
    });
    map.current = m;
    return () => { m.remove(); map.current = null; };
  }, []);

  useEffect(() => {
    const m = map.current, lg = layer.current;
    if (!m || !lg) return;
    lg.clearLayers();
    const byId: Record<string, EventItem> = {};
    const markers = located.map((e) => {
      byId[e.id] = e;
      const when = e.ongoing ? fmtRange(e) : fmtEventTime(e);
      return L.marker([e.lat!, e.lng!], { icon: pinIcon(e), title: e.title, keyboard: true })
        .bindPopup(
          `<div class="map-pop"><button type="button" data-open="${esc(e.id)}" class="map-pop-title">${esc(e.title)}</button>` +
          `<div class="map-pop-meta">${esc(when)} · <b>${esc(priceLabel(e))}</b></div>` +
          `<div class="map-pop-meta">${esc(e.venue || "")}</div></div>`,
        );
    });
    byIdRef.current = byId;
    lg.addLayers(markers);
    if (markers.length) {
      const b = lg.getBounds();
      if (b.isValid()) m.fitBounds(b.pad(0.08), { maxZoom: 14 });
    } else {
      m.setView(DENVER, 11);
    }
  }, [located]);

  useEffect(() => {
    const m = map.current;
    if (!m) return;
    me.current?.remove();
    if (userLocation) {
      me.current = L.circleMarker([userLocation.lat, userLocation.lng], {
        radius: 8, color: "#fff", weight: 3, fillColor: "#2563eb", fillOpacity: 1,
      }).addTo(m).bindTooltip("You are here");
    }
  }, [userLocation]);

  return (
    <div className="relative mt-6">
      <div ref={el} className="h-[68vh] min-h-[420px] w-full overflow-hidden rounded-2xl border border-stone-200 dark:border-ink-800"
        role="region" aria-label="Map of events" />
      <div className="pointer-events-none absolute bottom-3 left-3 z-[500] flex flex-wrap gap-2 rounded-xl bg-white/90 px-3 py-2 text-xs font-medium shadow dark:bg-ink-900/90">
        <span className="flex items-center gap-1"><span className="event-pin pin-free !static" /> Free</span>
        <span className="flex items-center gap-1"><span className="event-pin pin-paid !static" /> Paid</span>
        <span className="flex items-center gap-1"><span className="event-pin pin-unknown !static" /> Price TBA</span>
      </div>
      {truncated && (
        <p role="status" className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
          This range has {(total ?? events.length).toLocaleString()} events, too many to map at once. Only the first {events.length.toLocaleString()} are shown; pick fewer days or add a filter.
        </p>
      )}
      <p className="mt-2 flex items-center gap-1.5 text-xs text-stone-500 dark:text-stone-400">
        {events.length - located.length > 0 && <MapPinOff size={13} />}
        {located.length.toLocaleString()} of {(total ?? events.length).toLocaleString()} events are on the map
        {events.length - located.length > 0 ? " — the rest don't list an exact location; switch to List to see them." : "."}
      </p>
    </div>
  );
}
