"use client";

import { Layers } from "lucide-react";

import type { Basemap, LayerKey } from "@/components/map/flood-map";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";

const GROUPS: {
  title: string;
  items: { key: LayerKey; label: string; swatch: string }[];
}[] = [
  {
    title: "Flood",
    items: [
      {
        key: "flood",
        label: "Flood: high · medium · urban?",
        swatch:
          "linear-gradient(90deg,#1d4ed8 33%,#60a5fa 33% 66%,#f97316 66%)",
      },
      {
        key: "probability",
        label: "Water probability (model)",
        swatch: "linear-gradient(90deg,#bfdbfe,#1d4ed8)",
      },
      {
        key: "change",
        label: "Backscatter change Δσ⁰",
        swatch: "linear-gradient(90deg,#2563eb,#f8fafc,#ea580c)",
      },
    ],
  },
  {
    title: "Impact & risk",
    items: [
      {
        key: "buildings",
        label: "Buildings (red affected, amber possible)",
        swatch: "linear-gradient(90deg,#dc2626 50%,#f59e0b 50%)",
      },
      {
        key: "facilities",
        label: "Health · schools · emergency",
        swatch: "#e11d48",
      },
      {
        key: "risk_cells",
        label: "Risk grid (500 m hexagons)",
        swatch: "linear-gradient(90deg,#fcd34d,#b91c1c)",
      },
      { key: "risk_districts", label: "District risk", swatch: "#ea580c" },
    ],
  },
  {
    title: "Ground reports",
    items: [
      {
        key: "ground",
        label: "Reports (green agrees, red missed, amber dry)",
        swatch:
          "linear-gradient(90deg,#16a34a 33%,#dc2626 33% 66%,#f59e0b 66%)",
      },
    ],
  },
  {
    title: "Sentinel-1 radar",
    items: [
      {
        key: "sar_post",
        label: "Post-event VV (dB)",
        swatch: "linear-gradient(90deg,#111,#eee)",
      },
      {
        key: "sar_pre",
        label: "Baseline VV (dB)",
        swatch: "linear-gradient(90deg,#111,#eee)",
      },
    ],
  },
];

export function LayerControl({
  layers,
  setLayer,
  basemap,
  setBasemap,
}: {
  layers: Record<LayerKey, boolean>;
  setLayer: (k: LayerKey, v: boolean) => void;
  basemap: Basemap;
  setBasemap: (b: Basemap) => void;
}) {
  return (
    <div className="w-64 rounded-xl border bg-background/95 p-3 shadow-lg backdrop-blur">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
        <Layers className="size-3.5" /> Layers
      </div>
      <ToggleGroup
        value={[basemap]}
        onValueChange={(v) => v[0] && setBasemap(v[0] as Basemap)}
        size="sm"
        variant="outline"
        className="mb-2 w-full"
      >
        <ToggleGroupItem value="streets" className="flex-1 text-[11px]">
          Streets
        </ToggleGroupItem>
        <ToggleGroupItem value="satellite" className="flex-1 text-[11px]">
          Satellite
        </ToggleGroupItem>
        <ToggleGroupItem value="dark" className="flex-1 text-[11px]">
          Dark
        </ToggleGroupItem>
      </ToggleGroup>
      {GROUPS.map((g) => (
        <div key={g.title} className="mt-2">
          <div className="mb-1 text-[10px] font-medium tracking-wide text-muted-foreground uppercase">
            {g.title}
          </div>
          <div className="space-y-1.5">
            {g.items.map((it) => (
              <div
                key={it.key}
                className="flex items-center justify-between gap-2"
              >
                <Label
                  htmlFor={`layer-${it.key}`}
                  className="flex cursor-pointer items-center gap-2 text-xs font-normal"
                >
                  <span
                    className="h-2.5 w-4 shrink-0 rounded-sm border"
                    style={{ background: it.swatch }}
                  />
                  {it.label}
                </Label>
                <Switch
                  id={`layer-${it.key}`}
                  size="sm"
                  checked={layers[it.key]}
                  onCheckedChange={(v) => setLayer(it.key, v)}
                />
              </div>
            ))}
          </div>
        </div>
      ))}
      <p className="mt-2 text-[10px] leading-snug text-muted-foreground">
        Building footprints appear from zoom 12.
      </p>
    </div>
  );
}
