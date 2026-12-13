"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  CircleAlert,
  CloudRain,
  FlaskConical,
  Loader2,
  Megaphone,
  MessageSquareWarning,
  Radar,
  RadioTower,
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
import { WorkerStatusPill } from "@/components/monitor/worker-status";
import { EvidencePanel } from "@/components/dashboard/evidence-panel";
import { ImpactPanel } from "@/components/dashboard/impact-panel";
import { LayerControl } from "@/components/dashboard/layer-control";
import {
  OutlookPanel,
  OutlookStrip,
} from "@/components/dashboard/outlook-panel";
import { RiskPanel } from "@/components/dashboard/risk-panel";
import type {
  Basemap,
  FocusTarget,
  LayerKey,
} from "@/components/map/flood-map";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { DistrictImpact, Run } from "@/lib/api";
import { api, layerUrl } from "@/lib/api";
import { crowdApi } from "@/lib/crowd";
import { eventTitle, hoursAgo, ictDate, satName } from "@/lib/format";

const FloodMap = dynamic(
  () => import("@/components/map/flood-map").then((m) => m.FloodMap),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
        <Loader2 className="mr-2 size-4 animate-spin" /> Loading map…
      </div>
    ),
  },
);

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
  ground: true,
};

/** Selected-pass label: the pass time in ICT (satellite and event are shown under the title). */
function runLabel(r: Run) {
  if (r.acquired_at) return ictDate(r.acquired_at);
  if (r.post_date) return `Pass ${ictDate(r.post_date, false)}`;
  return `Queued ${ictDate(r.created_at)}`;
}

/** Passes grouped by flood event (most recent first), routine monitoring passes in their own group. */
function groupRuns(runs: Run[]) {
  const groups = new Map<string, Run[]>();
  for (const r of runs) {
    const key = eventTitle(r.event_name) ?? "Monitoring passes";
    groups.set(key, [...(groups.get(key) ?? []), r]);
  }
  const t = (r: Run) => new Date(r.acquired_at ?? r.post_date ?? r.created_at).getTime();
  return [...groups.entries()]
    .map(([title, rs]) => ({ title, runs: rs.sort((a, b) => t(b) - t(a)) }))
    .sort((a, b) => t(b.runs[0]) - t(a.runs[0]));
}

function runHint(r: Run) {
  if (r.status !== "succeeded") return r.status;
  const km2 = r.metrics.impact?.flooded_km2;
  return km2 == null ? "" : `${km2 >= 10 ? Math.round(km2) : km2.toFixed(1)} km²`;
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

export function Dashboard({
  initialAoi = null,
}: {
  initialAoi?: string | null;
}) {
  const qc = useQueryClient();
  const [pickedAoi, setAoiSlug] = useState<string | null>(initialAoi);
  const [pickedRun, setRunId] = useState<number | null>(null);
  const [layers, setLayers] = useState(DEFAULT_LAYERS);
  const [basemap, setBasemap] = useState<Basemap>("streets");
  const [focus, setFocus] = useState<FocusTarget>(null);
  const [tab, setTab] = useState("impact");

  // Monitoring areas update in the background (worker), so poll gently.
  const aois = useQuery({
    queryKey: ["aois"],
    queryFn: api.aois,
    refetchInterval: 30_000,
  });
  // Default selection (derived, not stored): first AOI with results, then its newest successful run.
  const aoiSlug =
    (aois.data?.some((a) => a.slug === pickedAoi) ? pickedAoi : null) ??
    (aois.data?.find((a) => a.runs > 0) ?? aois.data?.[0])?.slug ??
    null;
  const runs = useQuery({
    queryKey: ["runs", aoiSlug],
    queryFn: () => api.runs(aoiSlug ?? undefined),
    enabled: !!aoiSlug,
    // fast while a run is in progress; otherwise still pick up runs the worker queues automatically
    refetchInterval: (q) =>
      q.state.data?.some((r) => r.status === "queued" || r.status === "running")
        ? 4000
        : 30_000,
  });

  const runId =
    pickedRun && runs.data?.some((r) => r.id === pickedRun)
      ? pickedRun
      : (runs.data?.find((r) => r.status === "succeeded")?.id ??
        runs.data?.[0]?.id ??
        null);

  const aoi = aois.data?.find((a) => a.slug === aoiSlug);
  const run = runs.data?.find((r) => r.id === runId);
  const running = runs.data?.find((r) => r.status === "running");
  const active = running ?? runs.data?.find((r) => r.status === "queued");
  const waiting =
    (runs.data ?? []).filter((r) => r.status === "queued").length -
    (running ? 0 : 1);
  const alerts = useQuery({
    queryKey: ["alerts", runId],
    queryFn: () => api.alerts(runId!),
    enabled: !!runId && run?.status === "succeeded",
    refetchInterval: 30_000, // drafts are written automatically after each run
  });
  const draftDistricts = new Set(
    (alerts.data ?? [])
      .filter((a) => a.status === "draft")
      .map((a) => a.admin_id),
  ).size;

  useEffect(() => {
    // Refresh dependent data once a running job finishes.
    if (run?.status === "succeeded")
      qc.invalidateQueries({ queryKey: ["impact", run.id] });
  }, [run?.status, run?.id, qc]);

  const impact = useQuery({
    queryKey: ["impact", runId],
    queryFn: () => api.impact(runId!),
    enabled: !!runId && run?.status === "succeeded",
  });
  const districtsGeo = useQuery({
    queryKey: ["districts-geo", runId],
    queryFn: async () =>
      (
        await fetch(layerUrl.riskDistricts(runId!))
      ).json() as Promise<FeatureCollection>,
    enabled: !!runId && run?.status === "succeeded",
  });
  const groundReports = useQuery({
    queryKey: ["reports", "map", aoiSlug, runId],
    queryFn: () =>
      crowdApi.reports({
        aoi: aoiSlug!,
        prefer_run: runId ?? undefined,
        days: 60,
      }),
    enabled: !!aoiSlug,
    refetchInterval: 60_000,
  });
  const pendingReports = (groundReports.data ?? []).filter(
    (r) => r.status === "pending",
  ).length;
  const scenes = useQuery({
    queryKey: ["scenes", aoiSlug],
    queryFn: () => api.scenes(aoiSlug!),
    enabled: !!aoiSlug,
  });

  const queue = useMutation({
    mutationFn: () =>
      api.queueRun({
        aoi: aoiSlug!,
        event_name: `Manual check ${new Date().toISOString().slice(0, 10)}`,
      }),
    onSuccess: (r) => {
      toast.success(
        `Run #${r.id} queued. The worker will map the newest Sentinel-1 pass.`,
      );
      qc.invalidateQueries({ queryKey: ["runs", aoiSlug] });
    },
    onError: (e) => toast.error(String(e)),
  });

  const focusDistrict = (d: DistrictImpact) => {
    const f = districtsGeo.data?.features.find(
      (x) => Number(x.id) === d.admin_id,
    );
    if (f)
      setFocus({
        bbox: bboxOf(f.geometry),
        key: `${d.admin_id}-${Date.now()}`,
      });
  };

  const latestScene = scenes.data?.[0];
  // Passes newer than the newest mapped one = waiting to be processed by the NRT worker.
  const unprocessed = useMemo(() => {
    const lastMapped = Math.max(
      0,
      ...(runs.data ?? [])
        .filter((r) => r.acquired_at)
        .map((r) => +new Date(r.acquired_at!)),
    );
    const newer = (scenes.data ?? []).filter(
      (s) => +new Date(s.acquired_at) > lastMapped,
    );
    return new Set(
      newer.map((s) => s.acquired_at.slice(0, 10) + s.relative_orbit),
    ).size;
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
              GeoResilience-AI{" "}
              <span className="font-normal text-muted-foreground">
                Thailand
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground">
              Near-real-time SAR flood impact &amp; risk
            </div>
          </div>
        </div>

        <div className="ml-2 flex items-center gap-2">
          <Select
            value={aoiSlug}
            onValueChange={(v) => {
              setAoiSlug(v as string);
              setRunId(null);
            }}
            items={Object.fromEntries(
              (aois.data ?? []).map((a) => [a.slug, a.name]),
            )}
          >
            <SelectTrigger className="h-8 min-w-56 text-xs">
              <SelectValue placeholder="Area of interest" />
            </SelectTrigger>
            <SelectContent>
              {aois.data?.map((a) => (
                <SelectItem key={a.slug} value={a.slug} className="text-xs">
                  {a.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select
            value={runId}
            onValueChange={(v) => setRunId(v as number)}
            items={Object.fromEntries(
              (runs.data ?? []).map((r) => [r.id, runLabel(r)]),
            )}
          >
            <SelectTrigger className="h-8 min-w-64 text-xs">
              <Satellite className="size-3.5 text-muted-foreground" />
              <SelectValue placeholder="Sentinel-1 pass" />
            </SelectTrigger>
            <SelectContent
              className="max-h-96 w-max min-w-(--anchor-width) max-w-[min(26rem,90vw)]"
              alignItemWithTrigger={false}
              align="start"
            >
              {groupRuns(runs.data ?? []).map((g, i) => (
                <SelectGroup key={g.title}>
                  {i > 0 && <SelectSeparator />}
                  <SelectLabel className="whitespace-nowrap font-medium text-foreground">
                    {g.title}
                  </SelectLabel>
                  {g.runs.map((r) => (
                    <SelectItem key={r.id} value={r.id} className="text-xs">
                      <span className="tabular-nums">{runLabel(r)}</span>
                      <span className="ml-auto pl-4 text-muted-foreground tabular-nums">
                        {runHint(r)}
                      </span>
                    </SelectItem>
                  ))}
                </SelectGroup>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="ml-auto flex items-center gap-2">
          {latestScene && (
            <div className="hidden items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] text-muted-foreground lg:flex">
              <Radar className="size-3.5 text-primary" />
              Latest pass {satName(latestScene.platform)}{" "}
              {ictDate(latestScene.acquired_at)} ·{" "}
              {hoursAgo(latestScene.acquired_at)}
              {unprocessed > 0 && (
                <Badge
                  variant="secondary"
                  className="ml-1 h-4 px-1 text-[10px]"
                >
                  {unprocessed} new
                </Badge>
              )}
            </div>
          )}
          <Button
            size="sm"
            onClick={() => queue.mutate()}
            disabled={!aoiSlug || queue.isPending || !!active}
          >
            {active ? <Loader2 className="animate-spin" /> : <Activity />}
            {!active
              ? "Map latest pass"
              : active.status === "queued"
                ? "Queued"
                : `Mapping… ${Math.round((active.progress ?? 0) * 100)}%`}
          </Button>
          <WorkerStatusPill />
          <Button
            size="sm"
            variant="outline"
            nativeButton={false}
            render={<Link href="/reports" />}
            title="Ground reports from people and open photos"
          >
            <MessageSquareWarning /> Reports
            {pendingReports > 0 && (
              <Badge variant="secondary" className="h-4 px-1 text-[10px]">
                {pendingReports}
              </Badge>
            )}
          </Button>
          <Button
            size="sm"
            variant="outline"
            nativeButton={false}
            render={<Link href="/monitor" />}
          >
            <RadioTower /> Monitor
          </Button>
          <Button
            size="sm"
            variant="outline"
            nativeButton={false}
            render={<Link href="/methods" />}
          >
            <BookOpen /> Methods
          </Button>
        </div>
      </header>

      {active && (
        <div className="flex items-center gap-3 border-b bg-muted/40 px-4 py-1.5 text-xs">
          <Loader2 className="size-3.5 animate-spin text-primary" />
          <span className="font-medium">Run #{active.id}</span>
          <span className="text-muted-foreground">
            {active.status === "queued"
              ? "waiting for the worker"
              : (active.message ?? active.status)}
            {waiting > 0 &&
              ` · ${waiting} more pass${waiting === 1 ? "" : "es"} queued`}
          </span>
          <Progress
            value={(active.progress ?? 0) * 100}
            className="ml-auto w-48"
          />
        </div>
      )}

      {/* ---------------- Body ---------------- */}
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-[400px] shrink-0 flex-col border-r">
          {aoi && aoi.monitor_state !== "monitoring" && (
            <div className="flex gap-2 border-b bg-sky-50 px-4 py-2 text-[11px] text-sky-950">
              <RadioTower className="mt-0.5 size-3.5 shrink-0" />
              <span>
                {
                  {
                    pending:
                      "New monitoring area: waiting for the worker to load exposure data.",
                    loading: `Setting up this area: ${aoi.setup_message ?? ""}`,
                    failed: `Setup failed: ${aoi.setup_message ?? ""}`,
                    paused:
                      "Monitoring is paused for this area. Results below are from earlier passes.",
                    ended: `Monitoring window ended on ${ictDate(aoi.monitor_end, false)}.`,
                    scheduled: `Monitoring starts on ${ictDate(aoi.monitor_start, false)}.`,
                    backfilling: `Back-filling past passes: ${aoi.backfill_total - aoi.backfill_open} of ${aoi.backfill_total} mapped. New maps appear here as they finish.`,
                  }[aoi.monitor_state]
                }{" "}
                <Link href="/monitor" className="underline">
                  Manage areas
                </Link>
              </span>
            </div>
          )}
          {aoi && <OutlookStrip aoi={aoi} onOpen={() => setTab("outlook")} />}
          {run?.is_demo && (
            <div className="flex gap-2 border-b bg-amber-50 px-4 py-2 text-[11px] text-amber-900">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
              Demonstration data, not an observed flood. Do not use for
              operations.
            </div>
          )}
          {run && run.status === "failed" && (
            <div className="flex gap-2 border-b bg-red-50 px-4 py-2 text-[11px] text-red-900">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0" />
              Run failed: {run.message}
            </div>
          )}
          {run?.status === "succeeded" ? (
            <Tabs
              value={tab}
              onValueChange={(v) => setTab(v as string)}
              className="min-h-0 flex-1 gap-0"
            >
              <div className="border-b px-3 py-2">
                <div className="mb-2">
                  <div className="text-sm font-semibold">
                    {eventTitle(run.event_name) ?? "Flood map, monitoring pass"}
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    {satName(run.metrics.processing?.post.platform)} ·{" "}
                    {ictDate(run.acquired_at)} ICT ·{" "}
                    {run.metrics.processing?.post.collection ===
                    "sentinel-1-grd"
                      ? "GRD fast path"
                      : "RTC"}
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
                    {draftDistricts > 0 && (
                      <Badge
                        variant="secondary"
                        className="h-4 px-1 text-[10px]"
                        title="Districts with draft alerts awaiting review"
                      >
                        {draftDistricts}
                      </Badge>
                    )}
                  </TabsTrigger>
                  <TabsTrigger value="outlook" className="text-xs">
                    <CloudRain /> Outlook
                  </TabsTrigger>
                  <TabsTrigger value="evidence" className="text-xs">
                    <FlaskConical /> Evidence
                  </TabsTrigger>
                </TabsList>
              </div>
              <ScrollArea className="min-h-0 flex-1">
                <div className="p-3">
                  <TabsContent value="impact">
                    <ImpactPanel
                      run={run}
                      impact={impact.data}
                      onFocusDistrict={focusDistrict}
                    />
                  </TabsContent>
                  <TabsContent value="risk">
                    <RiskPanel
                      impact={impact.data}
                      onFocusDistrict={focusDistrict}
                    />
                  </TabsContent>
                  <TabsContent value="alerts">
                    <AlertsPanel run={run} />
                  </TabsContent>
                  <TabsContent value="outlook">
                    {aoi && <OutlookPanel aoi={aoi} />}
                  </TabsContent>
                  <TabsContent value="evidence">
                    <EvidencePanel run={run} />
                  </TabsContent>
                </div>
              </ScrollArea>
            </Tabs>
          ) : (
            <ScrollArea className="min-h-0 flex-1">
              <div className="flex flex-col items-center gap-2 p-6 text-center text-sm text-muted-foreground">
                <Satellite className="size-6" />
                {runs.isLoading || aois.isLoading
                  ? "Loading…"
                  : run
                    ? `Run #${run.id} is ${run.status}.`
                    : aoi && aoi.setup_status !== "ready"
                      ? "This area is being set up. Its first flood maps appear here automatically."
                      : "No flood map for this area yet. New Sentinel-1 passes are mapped automatically, or use “Map latest pass” now."}
              </div>
              {aoi && aoi.setup_status === "ready" && (
                <div className="border-t p-3">
                  <OutlookPanel aoi={aoi} />
                </div>
              )}
            </ScrollArea>
          )}
        </aside>

        <main className="relative min-w-0 flex-1">
          <FloodMap
            aoi={aoi}
            run={run}
            layers={layers}
            basemap={basemap}
            focus={focus}
            reports={groundReports.data}
          />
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
