"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  CircleAlert,
  FlaskConical,
  Loader2,
  Megaphone,
  Radar,
  ShieldAlert,
  Satellite,
  Waves,
} from "lucide-react";
import type { FeatureCollection, Geometry, Polygon } from "geojson";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { AlertsPanel } from "@/components/dashboard/alerts-panel";
import { EvidencePanel } from "@/components/dashboard/evidence-panel";
import { ImpactPanel } from "@/components/dashboard/impact-panel";
import { LayerControl } from "@/components/dashboard/layer-control";
import { RiskPanel } from "@/components/dashboard/risk-panel";
import type { Basemap, FocusTarget, LayerKey } from "@/components/map/flood-map";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { DistrictImpact, Run } from "@/lib/api";
import { api, layerUrl } from "@/lib/api";
import { hoursAgo, ictDate } from "@/lib/format";

const FloodMap = dynamic(() => import("@/components/map/flood-map").then((m) => m.FloodMap), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
      <Loader2 className="mr-2 size-4 animate-spin" /> Loading map…
    </div>
  ),
});

const DEFAULT_LAYERS: Record<LayerKey, boolean> = {
  sar_post: false,
  sar_pre: false,
  change: false,
  probability: false,
  flood: true,
  buildings: true,
  facilities: true,
  risk_cells: false,
  risk_districts: false,
};

function runLabel(r: Run) {
  const when = r.acquired_at ? ictDate(r.acquired_at) : `queued ${ictDate(r.created_at)}`;
  return `${when}${r.platform ? ` · ${r.platform.replace(/sentinel-/i, "S")}` : ""}${r.status !== "succeeded" ? ` · ${r.status}` : ""}`;
}

function bboxOf(geom: Geometry): [number, number, number, number] {
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === "number") {
      const [x, y] = c as number[];
      x0 = Math.min(x0, x);
      y0 = Math.min(y0, y);
      x1 = Math.max(x1, x);
      y1 = Math.max(y1, y);
    } else if (Array.isArray(c)) c.forEach(walk);
  };
  walk((geom as Polygon).coordinates);
  return [x0, y0, x1, y1];
}

export function Dashboard() {
  const qc = useQueryClient();
  const [pickedAoi, setAoiSlug] = useState<string | null>(null);
  const [pickedRun, setRunId] = useState<number | null>(null);
  const [layers, setLayers] = useState(DEFAULT_LAYERS);
  const [basemap, setBasemap] = useState<Basemap>("streets");
  const [focus, setFocus] = useState<FocusTarget>(null);
  const [tab, setTab] = useState("impact");

  const aois = useQuery({ queryKey: ["aois"], queryFn: api.aois });
  // Default selection (derived, not stored): first AOI with results, then its newest successful run.
  const aoiSlug = pickedAoi ?? (aois.data?.find((a) => a.runs > 0) ?? aois.data?.[0])?.slug ?? null;
  const runs = useQuery({
    queryKey: ["runs", aoiSlug],
    queryFn: () => api.runs(aoiSlug ?? undefined),
    enabled: !!aoiSlug,
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "queued" || r.status === "running") ? 4000 : false),
  });

  const runId =
    pickedRun && runs.data?.some((r) => r.id === pickedRun)
      ? pickedRun
      : (runs.data?.find((r) => r.status === "succeeded")?.id ?? runs.data?.[0]?.id ?? null);

  const aoi = aois.data?.find((a) => a.slug === aoiSlug);
  const run = runs.data?.find((r) => r.id === runId);
  const active = runs.data?.find((r) => r.status === "queued" || r.status === "running");

  useEffect(() => {
    // Refresh dependent data once a running job finishes.
    if (run?.status === "succeeded") qc.invalidateQueries({ queryKey: ["impact", run.id] });
  }, [run?.status, run?.id, qc]);

  const impact = useQuery({
    queryKey: ["impact", runId],
    queryFn: () => api.impact(runId!),
    enabled: !!runId && run?.status === "succeeded",
  });
  const districtsGeo = useQuery({
    queryKey: ["districts-geo", runId],
    queryFn: async () => (await fetch(layerUrl.riskDistricts(runId!))).json() as Promise<FeatureCollection>,
    enabled: !!runId && run?.status === "succeeded",
  });
  const scenes = useQuery({ queryKey: ["scenes", aoiSlug], queryFn: () => api.scenes(aoiSlug!), enabled: !!aoiSlug });

  const queue = useMutation({
    mutationFn: () => api.queueRun({ aoi: aoiSlug!, event_name: `Manual check ${new Date().toISOString().slice(0, 10)}` }),
    onSuccess: (r) => {
      toast.success(`Run #${r.id} queued. The worker will map the newest Sentinel-1 pass.`);
      qc.invalidateQueries({ queryKey: ["runs", aoiSlug] });
    },
    onError: (e) => toast.error(String(e)),
  });

  const focusDistrict = (d: DistrictImpact) => {
    const f = districtsGeo.data?.features.find((x) => Number(x.id) === d.admin_id);
    if (f) setFocus({ bbox: bboxOf(f.geometry), key: `${d.admin_id}-${Date.now()}` });
  };

  const latestScene = scenes.data?.[0];
  // Passes newer than the newest mapped one = waiting to be processed by the NRT worker.
  const unprocessed = useMemo(() => {
    const lastMapped = Math.max(0, ...(runs.data ?? []).filter((r) => r.acquired_at).map((r) => +new Date(r.acquired_at!)));
    const newer = (scenes.data ?? []).filter((s) => +new Date(s.acquired_at) > lastMapped);
    return new Set(newer.map((s) => s.acquired_at.slice(0, 10) + s.relative_orbit)).size;
  }, [scenes.data, runs.data]);

  return (
    <div className="flex h-dvh flex-col">
      {/* ---------------- Header ---------------- */}
      <header className="flex flex-wrap items-center gap-3 border-b px-4 py-2">
        <div className="flex items-center gap-2">
          <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Waves className="size-4.5" />
          </div>
          <div className="leading-tight">
            <div className="text-sm font-semibold">
              GeoResilience-AI <span className="font-normal text-muted-foreground">Thailand</span>
            </div>
            <div className="text-[11px] text-muted-foreground">Near-real-time SAR flood impact &amp; risk</div>
          </div>
        </div>

        <div className="ml-2 flex items-center gap-2">
          <Select
            value={aoiSlug}
            onValueChange={(v) => {
              setAoiSlug(v as string);
              setRunId(null);
            }}
            items={Object.fromEntries((aois.data ?? []).map((a) => [a.slug, a.name]))}
          >
            <SelectTrigger className="h-8 min-w-56 text-xs">
              <SelectValue placeholder="Area of interest" />
            </SelectTrigger>
            <SelectContent>
              {aois.data?.map((a) => (
                <SelectItem key={a.slug} value={a.slug} className="text-xs">
                  <span>{a.name}</span>
                  {a.name_th && <span className="font-thai text-muted-foreground">{a.name_th}</span>}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={runId}
            onValueChange={(v) => setRunId(v as number)}
            items={Object.fromEntries((runs.data ?? []).map((r) => [r.id, runLabel(r)]))}
          >
            <SelectTrigger className="h-8 min-w-64 text-xs">
              <Satellite className="size-3.5 text-muted-foreground" />
              <SelectValue placeholder="Sentinel-1 pass" />
            </SelectTrigger>
            <SelectContent>
              {runs.data?.map((r) => (
                <SelectItem key={r.id} value={r.id} className="text-xs">
                  {runLabel(r)}
                  {r.event_name && <span className="text-muted-foreground">{r.event_name}</span>}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="ml-auto flex items-center gap-2">
          {latestScene && (
            <div className="hidden items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] text-muted-foreground lg:flex">
              <Radar className="size-3.5 text-primary" />
              Latest pass {latestScene.platform?.replace(/sentinel-/i, "S")} {ictDate(latestScene.acquired_at)} ·{" "}
              {hoursAgo(latestScene.acquired_at)}
              {unprocessed > 0 && (
                <Badge variant="secondary" className="ml-1 h-4 px-1 text-[10px]">
                  {unprocessed} new
                </Badge>
              )}
            </div>
          )}
          <Button size="sm" onClick={() => queue.mutate()} disabled={!aoiSlug || queue.isPending || !!active}>
            {active ? <Loader2 className="animate-spin" /> : <Activity />}
            {active ? `Mapping… ${Math.round((active.progress ?? 0) * 100)}%` : "Map latest pass"}
          </Button>
          <Button size="sm" variant="outline" nativeButton={false} render={<Link href="/methods" />}>
            <BookOpen /> Methods
          </Button>
        </div>
      </header>

      {active && (
        <div className="flex items-center gap-3 border-b bg-muted/40 px-4 py-1.5 text-xs">
          <Loader2 className="size-3.5 animate-spin text-primary" />
          <span className="font-medium">Run #{active.id}</span>
          <span className="text-muted-foreground">{active.message ?? active.status}</span>
          <Progress value={(active.progress ?? 0) * 100} className="ml-auto w-48" />
        </div>
      )}

      {/* ---------------- Body ---------------- */}
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-[400px] shrink-0 flex-col border-r">
          {run?.is_demo && (
            <div className="flex gap-2 border-b bg-amber-50 px-4 py-2 text-[11px] text-amber-900">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
              Demonstration data, not an observed flood. Do not use for operations.
            </div>
          )}
          {run && run.status === "failed" && (
            <div className="flex gap-2 border-b bg-red-50 px-4 py-2 text-[11px] text-red-900">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
              Run failed: {run.message}
            </div>
          )}
          {run?.status === "succeeded" ? (
            <Tabs value={tab} onValueChange={(v) => setTab(v as string)} className="min-h-0 flex-1 gap-0">
              <div className="border-b px-3 py-2">
                <div className="mb-2">
                  <div className="text-sm font-semibold">{run.event_name ?? "Flood map"}</div>
                  <div className="text-[11px] text-muted-foreground">
                    {run.metrics.processing?.post.platform} · {ictDate(run.acquired_at)} ICT ·{" "}
                    {run.metrics.processing?.post.collection === "sentinel-1-grd" ? "GRD fast path" : "RTC"}
                  </div>
                </div>
                <TabsList className="w-full">
                  <TabsTrigger value="impact" className="text-xs">
                    <Waves /> Impact
                  </TabsTrigger>
                  <TabsTrigger value="risk" className="text-xs">
                    <ShieldAlert /> Risk
                  </TabsTrigger>
                  <TabsTrigger value="alerts" className="text-xs">
                    <Megaphone /> Alerts
                  </TabsTrigger>
                  <TabsTrigger value="evidence" className="text-xs">
                    <FlaskConical /> Evidence
                  </TabsTrigger>
                </TabsList>
              </div>
              <ScrollArea className="min-h-0 flex-1">
                <div className="p-3">
                  <TabsContent value="impact">
                    <ImpactPanel run={run} impact={impact.data} onFocusDistrict={focusDistrict} />
                  </TabsContent>
                  <TabsContent value="risk">
                    <RiskPanel impact={impact.data} onFocusDistrict={focusDistrict} />
                  </TabsContent>
                  <TabsContent value="alerts">
                    <AlertsPanel run={run} />
                  </TabsContent>
                  <TabsContent value="evidence">
                    <EvidencePanel run={run} />
                  </TabsContent>
                </div>
              </ScrollArea>
            </Tabs>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center text-sm text-muted-foreground">
              <Satellite className="size-6" />
              {runs.isLoading || aois.isLoading
                ? "Loading…"
                : run
                  ? `Run #${run.id} is ${run.status}.`
                  : "No flood map for this area yet. Use “Map latest pass” to process the newest Sentinel-1 acquisition."}
            </div>
          )}
        </aside>

        <main className="relative min-w-0 flex-1">
          <FloodMap aoi={aoi} run={run} layers={layers} basemap={basemap} focus={focus} />
          <div className="absolute top-3 right-3 max-h-[calc(100%-24px)] overflow-auto">
            <LayerControl
              layers={layers}
              setLayer={(k, v) => setLayers((s) => ({ ...s, [k]: v }))}
              basemap={basemap}
              setBasemap={setBasemap}
            />
          </div>
        </main>
      </div>
    </div>
  );
}
