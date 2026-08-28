import { useCallback, useEffect, useRef } from "react";
import maplibregl, { Map as MlMap } from "maplibre-gl";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { ScatterplotLayer } from "@deck.gl/layers";
import { STATUS_COLOR, STATUS_STROKE, type Claim, type ClaimStatus } from "../types";

/** Hex → deck.gl RGB triplet (the palettes themselves live in types.ts). */
function hexToRgb(hex: string): [number, number, number] {
  const v = hex.replace("#", "");
  return [
    Number.parseInt(v.slice(0, 2), 16),
    Number.parseInt(v.slice(2, 4), 16),
    Number.parseInt(v.slice(4, 6), 16),
  ];
}

interface Props {
  claims: Claim[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  theme?: "dark" | "light";
}

const STYLES = {
  dark: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
  light: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
} as const;

/** deck.gl scatterplot over a free CARTO basemap (no API key) — adapts to theme. */
export default function MapView({ claims, selectedId, onSelect, theme = "dark" }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const fittedRef = useRef(false);
  const selectRef = useRef(onSelect);
  selectRef.current = onSelect;

  const fit = useCallback((cs: Claim[]) => {
    const map = mapRef.current;
    if (!map || cs.length === 0) return;
    const valid = cs.filter((c) => Number.isFinite(c.lat) && Number.isFinite(c.lon));
    if (valid.length === 0) return;
    let latMin = Infinity;
    let latMax = -Infinity;
    let lonMin = Infinity;
    let lonMax = -Infinity;
    for (const c of valid) {
      latMin = Math.min(latMin, c.lat);
      latMax = Math.max(latMax, c.lat);
      lonMin = Math.min(lonMin, c.lon);
      lonMax = Math.max(lonMax, c.lon);
    }
    if (!Number.isFinite(latMin) || !Number.isFinite(lonMin) || !Number.isFinite(latMax) || !Number.isFinite(lonMax)) return;
    // Degenerate single-point bounds → nudge so fitBounds doesn't produce NaN camera.
    if (latMin === latMax && lonMin === lonMax) {
      const d = 0.05;
      latMin -= d;
      latMax += d;
      lonMin -= d;
      lonMax += d;
    }
    try {
      map.fitBounds(
        [
          [lonMin, latMin],
          [lonMax, latMax],
        ],
        { padding: 80, maxZoom: 9, duration: 600 },
      );
    } catch {
      // Invalid bounds (e.g. transient NaN during HMR) — ignore, next fit will retry.
    }
  }, []);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: STYLES[theme],
      center: [10, 28],
      zoom: 2.4,
      attributionControl: { compact: true },
    });
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), "top-left");
    const overlay = new MapboxOverlay({ layers: [] });
    overlayRef.current = overlay;
    map.addControl(overlay);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
      fittedRef.current = false;
    };
  }, [theme]);

  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay) return;
    const layer = new ScatterplotLayer<Claim>({
      id: "claims",
      data: claims,
      getPosition: (d) => [d.lon, d.lat],
      getRadius: (d) => 6 + d.severity * 14 + (d.claim_id === selectedId ? 3 : 0),
      radiusUnits: "pixels",
      radiusMinPixels: 4,
      radiusMaxPixels: 26,
      getFillColor: (d) => [...hexToRgb(STATUS_COLOR[d.status] ?? "#94a3b8"), 210],
      stroked: true,
      // The stroke always encodes status; selection widens it and lifts the marker.
      getLineColor: (d) => [...hexToRgb(STATUS_STROKE[d.status] ?? "#94a3b8"), 255],
      getLineWidth: (d) => (d.claim_id === selectedId ? 4 : 1),
      lineWidthUnits: "pixels",
      lineWidthMinPixels: 1,
      pickable: true,
      onClick: ({ object }) => {
        if (object) selectRef.current(object.claim_id);
      },
      updateTriggers: {
        getLineColor: [selectedId],
        getLineWidth: [selectedId],
        getRadius: [selectedId],
      },
    });
    overlay.setProps({ layers: [layer] });
    // Auto-fit once, when the first data arrives; manual re-fit via button.
    if (!fittedRef.current && claims.length > 0 && mapRef.current) {
      fittedRef.current = true;
      fit(claims);
    }
  }, [claims, selectedId, fit]);

  return (
    <div className="map-root">
      <div ref={containerRef} className="map-container" />
      <button
        type="button"
        className="fit-btn"
        title="Fit to claims"
        aria-label="Fit map to claims"
        onClick={() => fit(claims)}
      >
        ⌖
      </button>
      <div className="legend">
        {(Object.keys(STATUS_COLOR) as ClaimStatus[]).map((s) => (
          <span key={s} className="legend-item">
            <span className="dot" aria-hidden="true" style={{ background: STATUS_COLOR[s] }} />
            {s}
          </span>
        ))}
      </div>
    </div>
  );
}
