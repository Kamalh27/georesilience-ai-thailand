"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import type { FeatureCollection, Polygon } from "geojson";
import { setWorkerUrl, type MapLayerMouseEvent } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import Map, { Layer, NavigationControl, ScaleControl, Source, type MapRef } from "react-map-gl/maplibre";

import type { Aoi, BBox, MonitorState } from "@/lib/api";

if (typeof window !== "undefined") setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

const STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";
const THAILAND: BBox = [97.3, 5.6, 105.7, 20.5];

export const STATE_COLOR: Record<MonitorState, string> = {
  pending: "#a855f7",
  loading: "#a855f7",
  failed: "#dc2626",
  paused: "#94a3b8",
  ended: "#64748b",
  scheduled: "#0ea5e9",
  backfilling: "#f59e0b",
  monitoring: "#16a34a",
};

function rect([x0, y0, x1, y1]: BBox): Polygon {
  return { type: "Polygon", coordinates: [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]] };
}

export function normalize(a: [number, number], b: [number, number]): BBox {
  const r = (v: number) => Math.round(v * 1000) / 1000;
  return [r(Math.min(a[0], b[0])), r(Math.min(a[1], b[1])), r(Math.max(a[0], b[0])), r(Math.max(a[1], b[1]))];
}

export function AreaMap({
  areas,
  draft,
  drawing,
  onDraw,
  onDrawEnd,
  selected,
  onSelect,
}: {
  areas: Aoi[];
  draft: BBox | null;
  drawing: boolean;
  onDraw: (b: BBox) => void;
  onDrawEnd: () => void;
  selected: string | null;
  onSelect: (slug: string) => void;
}) {
  const mapRef = useRef<MapRef>(null);
  const [anchor, setAnchor] = useState<[number, number] | null>(null);

  const areasGeo = useMemo<FeatureCollection>(
    () => ({
      type: "FeatureCollection",
      features: areas.map((a) => ({
        type: "Feature",
        id: a.id,
        geometry: a.geometry,
        properties: { slug: a.slug, name: a.name, color: STATE_COLOR[a.monitor_state], selected: a.slug === selected },
      })),
    }),
    [areas, selected],
  );

  // Fly to the selected area; when a draft is typed in, fit it.
  const selectedBbox = areas.find((a) => a.slug === selected)?.bbox;
  useEffect(() => {
    if (selectedBbox) mapRef.current?.fitBounds(selectedBbox, { padding: 80, duration: 600, maxZoom: 11 });
  }, [selectedBbox]);
  const draftKey = draft?.join(",");
  useEffect(() => {
    if (draft && !anchor) mapRef.current?.fitBounds(draft, { padding: 120, duration: 400, maxZoom: 11 });
    // only when the draft changes from outside the map (typed coordinates)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftKey]);

  const point = (e: MapLayerMouseEvent): [number, number] => [e.lngLat.lng, e.lngLat.lat];

  return (
    <Map
      ref={mapRef}
      initialViewState={{ bounds: THAILAND, fitBoundsOptions: { padding: 20 } }}
      onLoad={(e) => e.target.resize()}
      mapStyle={STYLE}
      style={{ width: "100%", height: "100%" }}
      dragPan={!drawing}
      boxZoom={!drawing}
      cursor={drawing ? "crosshair" : undefined}
      interactiveLayerIds={drawing ? [] : ["areas-fill"]}
      onClick={(e) => {
        const slug = e.features?.[0]?.properties?.slug;
        if (slug && !drawing) onSelect(String(slug));
      }}
      onMouseDown={(e) => {
        if (!drawing) return;
        e.preventDefault();
        setAnchor(point(e));
      }}
      onMouseMove={(e) => {
        if (drawing && anchor) onDraw(normalize(anchor, point(e)));
      }}
      onMouseUp={(e) => {
        if (!drawing || !anchor) return;
        onDraw(normalize(anchor, point(e)));
        setAnchor(null);
        onDrawEnd();
      }}
      attributionControl={{ compact: true }}
    >
      <NavigationControl position="top-left" />
      <ScaleControl position="bottom-right" />

      <Source id="areas" type="geojson" data={areasGeo}>
        <Layer
          id="areas-fill"
          type="fill"
          paint={{ "fill-color": ["get", "color"], "fill-opacity": ["case", ["get", "selected"], 0.22, 0.1] }}
        />
        <Layer
          id="areas-line"
          type="line"
          paint={{ "line-color": ["get", "color"], "line-width": ["case", ["get", "selected"], 3, 1.5] }}
        />
        <Layer
          id="areas-label"
          type="symbol"
          layout={{ "text-field": ["get", "name"], "text-size": 12, "text-anchor": "top", "text-offset": [0, 0.6] }}
          paint={{ "text-color": "#0f172a", "text-halo-color": "#ffffff", "text-halo-width": 1.5 }}
        />
      </Source>

      {draft && (
        <Source id="draft" type="geojson" data={{ type: "Feature", geometry: rect(draft), properties: {} }}>
          <Layer id="draft-fill" type="fill" paint={{ "fill-color": "#2563eb", "fill-opacity": 0.12 }} />
          <Layer id="draft-line" type="line" paint={{ "line-color": "#2563eb", "line-width": 2, "line-dasharray": [2, 1] }} />
        </Source>
      )}
    </Map>
  );
}
