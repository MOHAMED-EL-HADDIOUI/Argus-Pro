import { useCallback, useEffect, useRef } from "react";
import maplibregl, { Map as MlMap } from "maplibre-gl";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { ScatterplotLayer } from "@deck.gl/layers";
import { STATUS_COLOR, type Claim, type ClaimStatus } from "../types";

const RGB: Record<ClaimStatus, [number, number, number]> = {
  verified: [34, 197, 94],
  pending: [234, 179, 8],
  escalated: [249, 115, 22],
  rejected: [100, 116, 139],
};

interface Props {
  claims: Claim[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

/** deck.gl scatterplot over a free CARTO dark basemap (no API key). */
export default function MapView({ claims, selectedId, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const fittedRef = useRef(false);
  const selectRef = useRef(onSelect);
  selectRef.current = onSelect;

  const fit = useCallback((cs: Claim[]) => {
    const map = mapRef.current;
    if (!map || cs.length === 0) return;
    let latMin = Infinity;
    let latMax = -Infinity;
    let lonMin = Infinity;
    let lonMax = -Infinity;
    for (const c of cs) {
      latMin = Math.min(latMin, c.lat);
      latMax = Math.max(latMax, c.lat);
      lonMin = Math.min(lonMin, c.lon);
      lonMax = Math.max(lonMax, c.lon);
    }
    map.fitBounds(
      [
        [lonMin, latMin],
        [lonMax, latMax],
      ],
      { padding: 80, maxZoom: 9, duration: 600 },
    );
  }, []);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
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
  }, []);

  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay) return;
    const layer = new ScatterplotLayer<Claim>({
      id: "claims",
      data: claims,
      getPosition: (d) => [d.lon, d.lat],
      getRadius: (d) => 6 + d.severity * 14,
      radiusUnits: "pixels",
      radiusMinPixels: 4,
      radiusMaxPixels: 26,
      getFillColor: (d) => [...(RGB[d.status] ?? [128, 128, 128]), 210],
      stroked: true,
      getLineColor: (d) =>
        d.claim_id === selectedId ? [255, 255, 255, 255] : [0, 0, 0, 60],
      lineWidthMinPixels: 1,
      pickable: true,
      onClick: ({ object }) => {
        if (object) selectRef.current(object.claim_id);
      },
      updateTriggers: { getLineColor: [selectedId] },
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
        onClick={() => fit(claims)}
      >
        ⌖
      </button>
      <div className="legend">
        {(Object.keys(RGB) as ClaimStatus[]).map((s) => (
          <span key={s} className="legend-item">
            <span className="dot" style={{ background: STATUS_COLOR[s] }} />
            {s}
          </span>
        ))}
      </div>
    </div>
  );
}
