"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import { setWorkerUrl } from "maplibre-gl";
import { useEffect, useRef } from "react";
import Map, {
  Marker,
  NavigationControl,
  type MapRef,
} from "react-map-gl/maplibre";

if (typeof window !== "undefined")
  setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");

const STYLE = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";

/** Tap to place the report; the marker can be dragged to fine-tune. */
export function PickMap({
  point,
  onPick,
}: {
  point: { lat: number; lon: number } | null;
  onPick: (p: { lat: number; lon: number }) => void;
}) {
  const ref = useRef<MapRef>(null);
  useEffect(() => {
    if (point && ref.current) {
      const z = ref.current.getZoom();
      ref.current.flyTo({
        center: [point.lon, point.lat],
        zoom: Math.max(z, 15),
        duration: 600,
      });
    }
    // zoom in on the first pick and follow the GPS button
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [point?.lat, point?.lon]);

  return (
    <Map
      ref={ref}
      initialViewState={{ longitude: 100.6, latitude: 13.2, zoom: 5 }}
      mapStyle={STYLE}
      style={{ width: "100%", height: "100%" }}
      onClick={(e) =>
        onPick({ lat: +e.lngLat.lat.toFixed(6), lon: +e.lngLat.lng.toFixed(6) })
      }
      cursor="crosshair"
      attributionControl={{ compact: true }}
    >
      <NavigationControl position="top-right" showCompass={false} />
      {point && (
        <Marker
          longitude={point.lon}
          latitude={point.lat}
          color="#dc2626"
          draggable
          onDragEnd={(e) =>
            onPick({
              lat: +e.lngLat.lat.toFixed(6),
              lon: +e.lngLat.lng.toFixed(6),
            })
          }
        />
      )}
    </Map>
  );
}
