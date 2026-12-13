"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import {
  setWorkerUrl,
  type FilterSpecification,
  type StyleSpecification,
} from "maplibre-gl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Map, {
  Layer,
  NavigationControl,
  Popup,
  ScaleControl,
  Source,
  type MapLayerMouseEvent,
  type MapRef,
} from "react-map-gl/maplibre";

import type { FeatureCollection, Point } from "geojson";

import type { Aoi, Run } from "@/lib/api";
import { layerUrl } from "@/lib/api";
import { AGREEMENT, WATER_LABEL, type GroundReport } from "@/lib/crowd";
import { RISK_COLORS, RISK_LABEL, approx, nf1, pct } from "@/lib/format";

// Worker served from /public (see scripts/copy-maplibre-worker.mjs).
if (typeof window !== "undefined")
  setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

export type LayerKey =
  | "sar_post"
  | "sar_pre"
  | "change"
  | "probability"
  | "flood"
  | "buildings"
  | "facilities"
  | "risk_cells"
  | "risk_districts"
  | "ground";

export type Basemap = "streets" | "dark" | "satellite";

const BASEMAPS: Record<Basemap, string | StyleSpecification> = {
  streets: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
  dark: "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
  satellite: {
    version: 8,
    glyphs: "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf",
    sources: {
      esri: {
        type: "raster",
        tiles: [
          "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        ],
        tileSize: 256,
        attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
      },
    },
    layers: [{ id: "esri", type: "raster", source: "esri" }],
  },
};

const riskColorExpr = [
  "match",
  ["get", "risk_class"],
  "very_high",
  RISK_COLORS.very_high,
  "high",
  RISK_COLORS.high,
  "medium",
  RISK_COLORS.medium,
  "low",
  RISK_COLORS.low,
  RISK_COLORS.very_low,
] as unknown as string;

type PopupInfo = {
  lng: number;
  lat: number;
  layer: string;
  props: Record<string, unknown>;
};

export type FocusTarget = {
  bbox: [number, number, number, number];
  key: string;
} | null;

export function FloodMap({
  aoi,
  run,
  layers,
  basemap,
  focus,
  reports = [],
}: {
  aoi: Aoi | undefined;
  run: Run | undefined;
  layers: Record<LayerKey, boolean>;
  basemap: Basemap;
  focus: FocusTarget;
  reports?: GroundReport[];
}) {
  const mapRef = useRef<MapRef>(null);
  const [popup, setPopup] = useState<PopupInfo | null>(null);
  // This component is only rendered client-side (next/dynamic, ssr: false).
  const origin = typeof window === "undefined" ? "" : window.location.origin;

  const runId = run?.status === "succeeded" ? run.id : undefined;
  const corners = run?.products?.corners;
  const productLayers = run?.products?.layers;

  // Fit to the AOI whenever it changes, and to a district when one is picked in a table.
  useEffect(() => {
    if (!aoi || !mapRef.current) return;
    const [x0, y0, x1, y1] = aoi.bbox;
    mapRef.current.fitBounds([x0, y0, x1, y1], { padding: 40, duration: 900 });
  }, [aoi]);
  useEffect(() => {
    if (!focus || !mapRef.current) return;
    const [x0, y0, x1, y1] = focus.bbox;
    mapRef.current.fitBounds([x0, y0, x1, y1], {
      padding: 60,
      duration: 900,
      maxZoom: 14,
    });
  }, [focus]);

  // Colour = agreement with the selected pass; hollow = not yet verified; grey = not compared with this pass.
  const reportsGeo = useMemo<FeatureCollection<Point>>(
    () => ({
      type: "FeatureCollection",
      features: reports.map((r) => {
        const m = r.match && r.match.run_id === runId ? r.match : null;
        return {
          type: "Feature",
          geometry: { type: "Point", coordinates: [r.lon, r.lat] },
          properties: {
            id: r.id,
            water: r.water,
            status: r.status,
            observed_at: r.observed_at,
            source: r.source,
            district: r.district,
            media: r.media_count,
            agreement: m?.agreement ?? null,
            hours: m?.hours_from_pass ?? null,
            color: m ? AGREEMENT[m.agreement].color : "#94a3b8",
          },
        };
      }),
    }),
    [reports, runId],
  );

  const interactive = useMemo(
    () =>
      [
        layers.ground && "ground-circle",
        layers.facilities && "facilities-circle",
        layers.buildings && "buildings-fill",
        layers.flood && "flood-fill",
        layers.risk_cells && "risk-cells-fill",
        layers.risk_districts && "risk-districts-fill",
      ].filter(Boolean) as string[],
    [layers],
  );

  const onClick = useCallback((e: MapLayerMouseEvent) => {
    const f = e.features?.[0];
    if (!f) return setPopup(null);
    setPopup({
      lng: e.lngLat.lng,
      lat: e.lngLat.lat,
      layer: f.layer.id,
      props: f.properties ?? {},
    });
  }, []);

  const initial = aoi
    ? {
        bounds: aoi.bbox as [number, number, number, number],
        fitBoundsOptions: { padding: 40 },
      }
    : { longitude: 100.5, latitude: 13.7, zoom: 6 };

  const affectedFilter: FilterSpecification = ["==", ["get", "affected"], true];

  return (
    <Map
      ref={mapRef}
      initialViewState={initial}
      onLoad={(e) => {
        // initialViewState bounds can be applied before the container has its final size.
        e.target.resize();
        if (aoi)
          e.target.fitBounds(aoi.bbox as [number, number, number, number], {
            padding: 40,
            duration: 0,
          });
      }}
      mapStyle={BASEMAPS[basemap]}
      style={{ width: "100%", height: "100%" }}
      interactiveLayerIds={interactive}
      onClick={onClick}
      cursor={popup ? "pointer" : undefined}
      attributionControl={{ compact: true }}
    >
      <NavigationControl position="top-left" />
      <ScaleControl position="bottom-right" />

      {/* --- Satellite-derived rasters (warped to Web Mercator by the pipeline) --- */}
      {runId && corners && productLayers && (
        <>
          {(["sar_pre", "sar_post", "change", "probability"] as const).map(
            (k) =>
              layers[k] ? (
                <Source
                  key={`${runId}-${k}`}
                  id={`img-${k}`}
                  type="image"
                  url={layerUrl.product(productLayers[k])}
                  coordinates={
                    corners as [
                      [number, number],
                      [number, number],
                      [number, number],
                      [number, number],
                    ]
                  }
                >
                  <Layer
                    id={`img-${k}-layer`}
                    type="raster"
                    paint={{
                      "raster-opacity": k.startsWith("sar") ? 0.9 : 0.85,
                      "raster-fade-duration": 0,
                    }}
                  />
                </Source>
              ) : null,
          )}
        </>
      )}

      {/* --- Risk --- */}
      {runId && layers.risk_districts && (
        <Source
          key={`rd-${runId}`}
          id="risk-districts"
          type="geojson"
          data={layerUrl.riskDistricts(runId)}
        >
          <Layer
            id="risk-districts-fill"
            type="fill"
            paint={{ "fill-color": riskColorExpr, "fill-opacity": 0.45 }}
          />
          <Layer
            id="risk-districts-line"
            type="line"
            paint={{ "line-color": "#7c2d12", "line-width": 1.2 }}
          />
        </Source>
      )}
      {runId && layers.risk_cells && (
        <Source
          key={`rc-${runId}`}
          id="risk-cells"
          type="geojson"
          data={layerUrl.riskCells(runId)}
        >
          <Layer
            id="risk-cells-fill"
            type="fill"
            paint={{
              "fill-color": riskColorExpr,
              "fill-opacity": [
                "interpolate",
                ["linear"],
                ["get", "risk"],
                0,
                0.15,
                1,
                0.75,
              ],
            }}
          />
          <Layer
            id="risk-cells-line"
            type="line"
            paint={{
              "line-color": "#ffffff",
              "line-width": 0.3,
              "line-opacity": 0.6,
            }}
          />
        </Source>
      )}

      {/* --- Flood extent --- */}
      {runId && layers.flood && (
        <Source
          key={`fl-${runId}`}
          id="flood"
          type="geojson"
          data={layerUrl.flood(runId)}
        >
          <Layer
            id="flood-fill"
            type="fill"
            paint={{
              "fill-color": [
                "match",
                ["get", "confidence"],
                "high",
                "#1d4ed8",
                "urban",
                "#f97316",
                "#60a5fa",
              ],
              "fill-opacity": [
                "match",
                ["get", "confidence"],
                "urban",
                0.4,
                0.55,
              ],
            }}
          />
          <Layer
            id="flood-line"
            type="line"
            paint={{ "line-color": "#1e3a8a", "line-width": 0.6 }}
            minzoom={11}
          />
        </Source>
      )}

      {/* --- Exposure: building footprints as PostGIS vector tiles --- */}
      {runId && layers.buildings && origin && (
        <Source
          key={`b-${runId}`}
          id="buildings"
          type="vector"
          tiles={[`${origin}/api/tiles/buildings/{z}/{x}/{y}.pbf?run=${runId}`]}
          minzoom={12}
          maxzoom={16}
        >
          <Layer
            id="buildings-fill"
            type="fill"
            source-layer="buildings"
            minzoom={12}
            paint={{
              "fill-color": [
                "case",
                ["get", "affected"],
                "#dc2626",
                ["get", "urban"],
                "#f59e0b",
                "#94a3b8",
              ],
              "fill-opacity": [
                "case",
                ["any", ["get", "affected"], ["get", "urban"]],
                0.9,
                0.35,
              ],
            }}
          />
        </Source>
      )}

      {runId && layers.facilities && (
        <Source
          key={`fa-${runId}`}
          id="facilities"
          type="geojson"
          data={layerUrl.facilities(runId)}
        >
          <Layer
            id="facilities-circle"
            type="circle"
            paint={{
              "circle-radius": [
                "interpolate",
                ["linear"],
                ["zoom"],
                9,
                2.5,
                14,
                6,
              ],
              "circle-color": [
                "match",
                ["get", "category"],
                "health",
                "#e11d48",
                "education",
                "#7c3aed",
                "#0f766e",
              ],
              "circle-stroke-color": "#ffffff",
              "circle-stroke-width": 1,
            }}
          />
          <Layer
            id="facilities-affected"
            type="circle"
            filter={affectedFilter}
            paint={{
              "circle-radius": [
                "interpolate",
                ["linear"],
                ["zoom"],
                9,
                6,
                14,
                11,
              ],
              "circle-color": "rgba(0,0,0,0)",
              "circle-stroke-color": "#111827",
              "circle-stroke-width": 2,
            }}
          />
        </Source>
      )}

      {/* --- AOI outline --- */}
      {layers.ground && reports.length > 0 && (
        <Source id="ground" type="geojson" data={reportsGeo}>
          <Layer
            id="ground-circle"
            type="circle"
            paint={{
              "circle-radius": [
                "interpolate",
                ["linear"],
                ["zoom"],
                8,
                4,
                14,
                8,
              ],
              "circle-color": [
                "case",
                ["==", ["get", "status"], "verified"],
                ["get", "color"],
                "#ffffff",
              ],
              "circle-stroke-color": ["get", "color"],
              "circle-stroke-width": [
                "case",
                ["==", ["get", "status"], "verified"],
                2,
                2.5,
              ],
            }}
          />
        </Source>
      )}
      {aoi && (
        <Source
          key={`aoi-${aoi.slug}`}
          id="aoi"
          type="geojson"
          data={{ type: "Feature", geometry: aoi.geometry, properties: {} }}
        >
          <Layer
            id="aoi-line"
            type="line"
            paint={{
              "line-color": "#0f172a",
              "line-width": 1.5,
              "line-dasharray": [3, 2],
            }}
          />
        </Source>
      )}

      {popup && (
        <Popup
          longitude={popup.lng}
          latitude={popup.lat}
          onClose={() => setPopup(null)}
          maxWidth="280px"
          closeOnClick={false}
        >
          <PopupBody info={popup} />
        </Popup>
      )}
    </Map>
  );
}

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 text-xs">
      <span className="text-muted-foreground">{k}</span>
      <span className="font-medium tabular-nums">{v}</span>
    </div>
  );
}

function PopupBody({ info }: { info: PopupInfo }) {
  const p = info.props as Record<string, never>;
  switch (info.layer) {
    case "flood-fill":
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">
            {p.confidence === "urban"
              ? "Possible urban flooding"
              : "Flood polygon"}
          </div>
          <Row
            k="Confidence"
            v={
              p.confidence === "urban"
                ? "low (double-bounce signal)"
                : String(p.confidence)
            }
          />
          <Row k="Mean water probability" v={pct.format(Number(p.mean_prob))} />
          <Row
            k="Mean Δσ⁰ (post − pre)"
            v={`${nf1.format(Number(p.mean_delta_db))} dB`}
          />
          <Row k="Area" v={`${nf1.format(Number(p.area_m2) / 1e4)} ha`} />
        </div>
      );
    case "risk-districts-fill":
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">
            {p.name}{" "}
            {p.name_th ? (
              <span className="font-thai font-normal text-muted-foreground">
                · {p.name_th}
              </span>
            ) : null}
          </div>
          <Row
            k="Risk"
            v={`${RISK_LABEL[p.risk_class as keyof typeof RISK_LABEL] ?? "-"} (${Number(p.risk).toFixed(2)})`}
          />
          <Row k="Rank in AOI" v={`#${p.rank}`} />
          <Row
            k="Hazard / Exposure / Vuln."
            v={`${Number(p.hazard).toFixed(2)} / ${Number(p.exposure).toFixed(2)} / ${Number(p.vulnerability).toFixed(2)}`}
          />
          <Row k="Flooded" v={`${nf1.format(Number(p.flooded_km2))} km²`} />
          <Row k="People exposed" v={approx(Number(p.population_affected))} />
          <Row
            k="Buildings affected"
            v={approx(Number(p.buildings_affected))}
          />
        </div>
      );
    case "risk-cells-fill":
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">Risk cell (hexagon)</div>
          <Row
            k="Risk"
            v={`${RISK_LABEL[p.risk_class as keyof typeof RISK_LABEL] ?? "-"} (${Number(p.risk).toFixed(2)})`}
          />
          <Row k="Hazard" v={Number(p.hazard).toFixed(2)} />
          <Row k="Exposure" v={Number(p.exposure).toFixed(2)} />
          <Row
            k="Vulnerability (access proxy)"
            v={Number(p.vulnerability).toFixed(2)}
          />
          <Row k="Population (WorldPop)" v={approx(Number(p.population))} />
          <Row k="Buildings" v={approx(Number(p.buildings))} />
        </div>
      );
    case "ground-circle": {
      const ag = p.agreement
        ? AGREEMENT[p.agreement as keyof typeof AGREEMENT]
        : null;
      const w = WATER_LABEL[p.water as keyof typeof WATER_LABEL];
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">
            Ground report #{p.id} · {w?.en}
          </div>
          <Row
            k="Observed"
            v={new Date(String(p.observed_at)).toLocaleString("en-GB", {
              timeZone: "Asia/Bangkok",
              dateStyle: "medium",
              timeStyle: "short",
            })}
          />
          <Row
            k="Status"
            v={String(p.status) === "verified" ? "verified" : "awaiting review"}
          />
          <Row
            k="Source"
            v={p.source === "wikimedia" ? "Wikimedia Commons" : "public report"}
          />
          {Number(p.media) > 0 && (
            <Row k="Photos / videos" v={String(p.media)} />
          )}
          <Row
            k="This map"
            v={
              ag
                ? `${ag.label} (${Number(p.hours) > 0 ? "+" : ""}${Math.round(Number(p.hours))} h)`
                : "not compared with this pass"
            }
          />
          <a href="/reports" className="text-xs underline">
            Open in ground reports
          </a>
        </div>
      );
    }
    case "facilities-circle":
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">
            {String(p.name ?? "Unnamed facility")}
          </div>
          <Row
            k="Type"
            v={`${p.category}${p.subtype ? ` · ${String(p.subtype).replaceAll("_", " ")}` : ""}`}
          />
          <Row
            k="Inside flood extent"
            v={String(p.affected) === "true" ? "Yes" : "No"}
          />
        </div>
      );
    case "buildings-fill":
      return (
        <div className="space-y-1">
          <div className="text-sm font-semibold">Building footprint</div>
          <Row
            k="Affected"
            v={
              p.affected
                ? `Yes (${p.confidence} confidence)`
                : p.urban
                  ? "Possibly (urban signal)"
                  : "No"
            }
          />
        </div>
      );
    default:
      return null;
  }
}
