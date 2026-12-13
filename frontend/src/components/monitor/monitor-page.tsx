"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BellRing,
  CalendarRange,
  CircleAlert,
  Loader2,
  MapPinned,
  Pause,
  Play,
  Plus,
  RotateCw,
  Satellite,
  SquareDashed,
  Trash2,
  Waves,
  X,
} from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useDeferredValue, useMemo, useState } from "react";
import { toast } from "sonner";

import { STATE_COLOR } from "@/components/monitor/area-map";
import {
  WorkerStatusPill,
  useWorkerStatus,
} from "@/components/monitor/worker-status";
import { OutlookBadge } from "@/components/dashboard/outlook-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Switch } from "@/components/ui/switch";
import { api, type Aoi, type BBox, type MonitorState } from "@/lib/api";
import { hoursAgo, ictDate, nf } from "@/lib/format";

const AreaMap = dynamic(
  () => import("@/components/monitor/area-map").then((m) => m.AreaMap),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full items-center justify-center text-sm text-muted-foreground">
        Loading map…
      </div>
    ),
  },
);

const STATE_LABEL: Record<MonitorState, string> = {
  pending: "Waiting for worker",
  loading: "Setting up",
  failed: "Setup failed",
  paused: "Paused",
  ended: "Ended",
  scheduled: "Scheduled",
  backfilling: "Back-filling",
  monitoring: "Monitoring",
};

const iso = (d: Date) => d.toISOString().slice(0, 10);
const daysAgo = (n: number) => iso(new Date(Date.now() - n * 864e5));

function StateBadge({ state }: { state: MonitorState }) {
  return (
    <Badge variant="outline" className="gap-1.5 text-[11px]">
      <span
        className="size-2 rounded-full"
        style={{ background: STATE_COLOR[state] }}
      />
      {STATE_LABEL[state]}
    </Badge>
  );
}

function windowLabel(a: Pick<Aoi, "monitor_start" | "monitor_end">) {
  return `${ictDate(a.monitor_start, false)} → ${a.monitor_end ? ictDate(a.monitor_end, false) : "no end date"}`;
}

// ------------------------------------------------------------------------------------------ area card
function AreaCard({
  a,
  selected,
  onSelect,
}: {
  a: Aoi;
  selected: boolean;
  onSelect: () => void;
}) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["aois"] });
  const update = useMutation({
    mutationFn: (body: Parameters<typeof api.updateArea>[1]) =>
      api.updateArea(a.slug, body),
    onSuccess: refresh,
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => api.deleteArea(a.slug),
    onSuccess: () => {
      toast.success(`${a.name} deleted`);
      setConfirm(false);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  const done = a.backfill_total - a.backfill_open;
  const setup = a.setup_status !== "ready";

  return (
    <div
      className={`cursor-pointer rounded-lg border p-3 text-xs transition-colors ${selected ? "border-primary bg-primary/5" : "hover:bg-muted/50"}`}
      onClick={onSelect}
    >
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium">{a.name}</div>
          {a.name_th && (
            <div className="truncate font-thai text-muted-foreground">
              {a.name_th}
            </div>
          )}
        </div>
        <div className="flex flex-col items-end gap-1">
          <StateBadge state={a.monitor_state} />
          <OutlookBadge level={a.outlook_level} />
        </div>
      </div>

      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-muted-foreground">
        <span className="flex items-center gap-1">
          <CalendarRange className="size-3.5" />
          {windowLabel(a)}
        </span>
        <span>{nf.format(a.area_km2)} km²</span>
        <span className="flex items-center gap-1">
          <BellRing className="size-3.5" />
          Auto alerts {a.auto_alerts ? "on" : "off"}
        </span>
      </div>

      {setup && (
        <div className="mt-2 space-y-1">
          {a.setup_status !== "failed" && (
            <Progress value={Math.round(a.setup_progress * 100)} />
          )}
          <div
            className={
              a.setup_status === "failed"
                ? "text-destructive"
                : "text-muted-foreground"
            }
          >
            {a.setup_status === "pending"
              ? "Waiting for the worker to load population, buildings, roads and facilities"
              : a.setup_message}
          </div>
        </div>
      )}
      {!setup && a.monitor_state === "backfilling" && a.backfill_total > 0 && (
        <div className="mt-2 space-y-1">
          <Progress value={Math.round((done / a.backfill_total) * 100)} />
          <div className="text-muted-foreground">
            Back-fill: {done} of {a.backfill_total} past passes mapped
            {a.running ? " · mapping now" : ""}
          </div>
        </div>
      )}

      {!setup && (
        <div className="mt-2 grid grid-cols-4 gap-1 text-center">
          {[
            ["Maps", a.succeeded],
            ["Queued", a.queued + a.running],
            ["Failed", a.failed],
            ["Drafts", a.draft_alerts],
          ].map(([k, v]) => (
            <div key={k} className="rounded-md bg-muted/60 py-1">
              <div
                className={`text-sm font-semibold ${k === "Failed" && Number(v) > 0 ? "text-destructive" : ""}`}
              >
                {v}
              </div>
              <div className="text-[10px] text-muted-foreground">{k}</div>
            </div>
          ))}
        </div>
      )}

      {!setup && (
        <div className="mt-2 text-muted-foreground">
          Latest map: {a.last_acquired ? ictDate(a.last_acquired) : "none yet"}
          {a.last_polled_at && <> · checked {hoursAgo(a.last_polled_at)}</>}
        </div>
      )}

      <div
        className="mt-2 flex flex-wrap gap-1.5"
        onClick={(e) => e.stopPropagation()}
      >
        {a.last_run_id && (
          <Button
            size="xs"
            nativeButton={false}
            render={<Link href={`/?aoi=${a.slug}`} />}
          >
            Open impact &amp; risk <ArrowRight />
          </Button>
        )}
        {a.setup_status === "failed" ? (
          <Button
            size="xs"
            variant="outline"
            onClick={() => update.mutate({ retry_setup: true })}
            disabled={update.isPending}
          >
            <RotateCw /> Retry setup
          </Button>
        ) : (
          <Button
            size="xs"
            variant="outline"
            onClick={() => update.mutate({ active: !a.active })}
            disabled={update.isPending}
          >
            {a.active ? <Pause /> : <Play />} {a.active ? "Pause" : "Resume"}
          </Button>
        )}
        <Button
          size="xs"
          variant="outline"
          onClick={() => update.mutate({ auto_alerts: !a.auto_alerts })}
          disabled={update.isPending}
        >
          <BellRing />{" "}
          {a.auto_alerts ? "Turn off auto alerts" : "Turn on auto alerts"}
        </Button>
        {a.user_defined && (
          <Button
            size="xs"
            variant="ghost"
            className="text-destructive"
            onClick={() => setConfirm(true)}
          >
            <Trash2 /> Delete
          </Button>
        )}
      </div>

      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent onClick={(e) => e.stopPropagation()}>
          <DialogHeader>
            <DialogTitle>Delete {a.name}?</DialogTitle>
            <DialogDescription>
              This permanently deletes the area and its {a.succeeded} flood
              maps, impact and risk results and {a.draft_alerts} draft alerts.
              It cannot be undone. To stop monitoring but keep the results,
              pause it instead.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>
              Cancel
            </DialogClose>
            <Button
              variant="destructive"
              onClick={() => remove.mutate()}
              disabled={remove.isPending}
            >
              {remove.isPending && <Loader2 className="animate-spin" />} Delete
              permanently
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

// ------------------------------------------------------------------------------------------ new area form
type Draft = {
  name: string;
  name_th: string;
  bbox: BBox | null;
  start: string;
  end: string;
  openEnded: boolean;
  autoAlerts: boolean;
};

const EMPTY: Draft = {
  name: "",
  name_th: "",
  bbox: null,
  start: daysAgo(30),
  end: "",
  openEnded: true,
  autoAlerts: true,
};

function NewAreaForm({
  draft,
  setDraft,
  drawing,
  setDrawing,
  onCancel,
  onCreated,
}: {
  draft: Draft;
  setDraft: (d: Draft) => void;
  drawing: boolean;
  setDrawing: (v: boolean) => void;
  onCancel: () => void;
  onCreated: (slug: string) => void;
}) {
  const worker = useWorkerStatus();
  const window_ = useMemo(
    () =>
      draft.bbox && draft.start
        ? {
            bbox: draft.bbox,
            monitor_start: draft.start,
            monitor_end: draft.openEnded ? null : draft.end || null,
          }
        : null,
    [draft.bbox, draft.start, draft.end, draft.openEnded],
  );
  const deferred = useDeferredValue(window_);
  const preview = useQuery({
    queryKey: ["area-preview", deferred],
    queryFn: () => api.previewArea(deferred!),
    enabled: !!deferred && !drawing,
    retry: false,
    staleTime: 5 * 60_000,
  });
  const create = useMutation({
    mutationFn: () =>
      api.createArea({
        ...window_!,
        name: draft.name.trim(),
        name_th: draft.name_th.trim() || null,
        auto_alerts: draft.autoAlerts,
      }),
    onSuccess: (r) => {
      toast.success(
        worker.data?.online
          ? `Monitoring started. The worker is setting up ${draft.name}.`
          : `${draft.name} saved. It will be set up when a worker starts (just dev).`,
      );
      onCreated(r.slug);
    },
    onError: (e) => toast.error(e.message),
  });

  const setBox = (i: number, v: string) => {
    const b = [...(draft.bbox ?? [0, 0, 0, 0])] as BBox;
    b[i] = Number(v);
    setDraft({ ...draft, bbox: b });
  };
  const p = preview.data;
  const canSubmit =
    !!window_ && draft.name.trim().length >= 3 && !!p && !create.isPending;

  return (
    <div className="space-y-4 p-4 text-xs">
      <div className="flex items-center justify-between">
        <div className="text-sm font-semibold">New monitoring area</div>
        <Button
          size="icon-sm"
          variant="ghost"
          onClick={onCancel}
          aria-label="Cancel"
        >
          <X />
        </Button>
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="name">Name</Label>
        <Input
          id="name"
          value={draft.name}
          onChange={(e) => setDraft({ ...draft, name: e.target.value })}
          placeholder="e.g. Nakhon Si Thammarat city"
        />
        <Input
          value={draft.name_th}
          onChange={(e) => setDraft({ ...draft, name_th: e.target.value })}
          placeholder="Thai name (optional)"
          className="font-thai"
        />
      </div>

      <div className="space-y-1.5">
        <Label>Area</Label>
        <Button
          size="sm"
          variant={drawing ? "default" : "outline"}
          className="w-full"
          onClick={() => setDrawing(!drawing)}
        >
          <SquareDashed />{" "}
          {drawing
            ? "Drag a rectangle on the map…"
            : draft.bbox
              ? "Redraw on the map"
              : "Draw on the map"}
        </Button>
        <div className="grid grid-cols-4 gap-1">
          {["West", "South", "East", "North"].map((k, i) => (
            <div key={k}>
              <div className="mb-0.5 text-[10px] text-muted-foreground">
                {k}
              </div>
              <Input
                type="number"
                step="0.01"
                className="h-7 px-1.5 text-xs"
                value={draft.bbox ? draft.bbox[i] : ""}
                onChange={(e) => setBox(i, e.target.value)}
              />
            </div>
          ))}
        </div>
        <div className="text-[11px] text-muted-foreground">
          Within Thailand, 25–2,500 km². Degrees, WGS 84.
        </div>
      </div>

      <div className="space-y-1.5">
        <Label>Monitoring window</Label>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <div className="mb-0.5 text-[10px] text-muted-foreground">
              Start (past passes are back-filled)
            </div>
            <Input
              type="date"
              className="h-8 text-xs"
              value={draft.start}
              min={daysAgo(365)}
              onChange={(e) => setDraft({ ...draft, start: e.target.value })}
            />
          </div>
          <div>
            <div className="mb-0.5 text-[10px] text-muted-foreground">End</div>
            <Input
              type="date"
              className="h-8 text-xs"
              value={draft.openEnded ? "" : draft.end}
              min={draft.start}
              disabled={draft.openEnded}
              onChange={(e) => setDraft({ ...draft, end: e.target.value })}
            />
          </div>
        </div>
        <label className="flex items-center gap-2">
          <Switch
            size="sm"
            checked={draft.openEnded}
            onCheckedChange={(v) => setDraft({ ...draft, openEnded: v })}
          />
          Keep monitoring (no end date)
        </label>
        <label className="flex items-center gap-2">
          <Switch
            size="sm"
            checked={draft.autoAlerts}
            onCheckedChange={(v) => setDraft({ ...draft, autoAlerts: v })}
          />
          Draft Thai/English alerts automatically (an officer still approves
          each one)
        </label>
      </div>

      {/* --- preview --- */}
      <div className="rounded-lg border bg-muted/30 p-3">
        <div className="mb-2 flex items-center gap-1.5 font-medium">
          <Satellite className="size-3.5 text-primary" /> What will happen
        </div>
        {!window_ && (
          <div className="text-muted-foreground">
            Draw an area to see the Sentinel-1 passes in the window.
          </div>
        )}
        {window_ && preview.isFetching && (
          <div className="flex items-center gap-2 text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" /> Checking the
            Sentinel-1 catalogue…
          </div>
        )}
        {preview.error && (
          <div className="flex items-start gap-1.5 text-destructive">
            <CircleAlert className="mt-0.5 size-3.5 shrink-0" />{" "}
            {preview.error.message}
          </div>
        )}
        {p && !preview.isFetching && (
          <div className="space-y-2">
            <div>
              {nf.format(p.area_km2)} km² in{" "}
              {p.provinces.join(", ").replaceAll(" Province", "") || "Thailand"}
              .
              {p.overlaps.length > 0 && (
                <span className="text-amber-700">
                  {" "}
                  Overlaps {p.overlaps.join(", ")}.
                </span>
              )}
            </div>
            <ol className="list-decimal space-y-1 pl-4">
              <li>
                Load population, buildings, roads and health facilities for the
                area (a few minutes).
              </li>
              <li>
                {p.backfill_passes > 0 ? (
                  <>
                    Map <b>{p.backfill_passes}</b> past pass
                    {p.backfill_passes === 1 ? "" : "es"} since{" "}
                    {ictDate(draft.start, false)}, about {p.minutes_per_run} min
                    each (~{Math.max(1, Math.round(p.backfill_minutes / 60))} h
                    in total), oldest first.
                  </>
                ) : (
                  <>No past passes in the window to back-fill.</>
                )}
              </li>
              {p.ongoing && (
                <li>
                  Then map each new pass automatically (about every 6 days per
                  orbit) until{" "}
                  {window_?.monitor_end
                    ? ictDate(window_.monitor_end, false)
                    : "you pause it"}
                  .
                </li>
              )}
              <li>
                Compute impact and risk per district and{" "}
                {draft.autoAlerts
                  ? "draft alerts for review"
                  : "leave alerts to you"}
                .
              </li>
            </ol>
            {p.stac_error && (
              <div className="text-amber-700">{p.stac_error}</div>
            )}
            {p.passes.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {p.passes.map((x) => (
                  <span
                    key={x.date + x.relative_orbit}
                    title={`${x.platform} orbit ${x.relative_orbit} ${x.orbit_state} · ${x.collections.join("+").toUpperCase()} · covers ${Math.round(x.coverage * 100)}%`}
                    className={`rounded border px-1 py-0.5 text-[10px] ${x.coverage < 0.5 ? "text-muted-foreground line-through" : "bg-background"}`}
                  >
                    {x.date.slice(5)} {x.orbit_state?.[0]?.toUpperCase()}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <Button
        className="w-full"
        disabled={!canSubmit}
        onClick={() => create.mutate()}
      >
        {create.isPending ? <Loader2 className="animate-spin" /> : <Play />}{" "}
        Start monitoring
      </Button>
      {worker.data && !worker.data.online && (
        <div className="flex items-start gap-1.5 text-amber-700">
          <CircleAlert className="mt-0.5 size-3.5 shrink-0" /> The worker is
          offline: the area is saved and starts when you run{" "}
          <code>just dev</code>.
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------ page
export function MonitorPage() {
  const qc = useQueryClient();
  const aois = useQuery({
    queryKey: ["aois"],
    queryFn: api.aois,
    refetchInterval: 5000,
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [draft, setDraft] = useState<Draft>(EMPTY);

  const areas = aois.data ?? [];
  const counts = areas.reduce<Record<string, number>>(
    (m, a) => ({ ...m, [a.monitor_state]: (m[a.monitor_state] ?? 0) + 1 }),
    {},
  );

  return (
    <div className="flex h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-3 border-b px-4 py-2">
        <Link href="/" className="flex items-center gap-2">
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
              Monitoring areas
            </div>
          </div>
        </Link>
        <div className="ml-auto flex items-center gap-2">
          <WorkerStatusPill />
          <Button
            size="sm"
            variant="outline"
            nativeButton={false}
            render={<Link href="/" />}
          >
            <MapPinned /> Dashboard
          </Button>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="flex w-[400px] shrink-0 flex-col border-r">
          {creating ? (
            <ScrollArea className="min-h-0 flex-1">
              <NewAreaForm
                draft={draft}
                setDraft={setDraft}
                drawing={drawing}
                setDrawing={setDrawing}
                onCancel={() => {
                  setCreating(false);
                  setDrawing(false);
                  setDraft(EMPTY);
                }}
                onCreated={(slug) => {
                  setCreating(false);
                  setDraft(EMPTY);
                  setSelected(slug);
                  qc.invalidateQueries({ queryKey: ["aois"] });
                }}
              />
            </ScrollArea>
          ) : (
            <>
              <div className="space-y-2 border-b p-4">
                <div className="flex items-center justify-between">
                  <div>
                    <div className="text-sm font-semibold">
                      Monitoring areas
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {areas.length} areas
                      {Object.entries(counts).map(
                        ([k, v]) =>
                          ` · ${v} ${STATE_LABEL[k as MonitorState].toLowerCase()}`,
                      )}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    onClick={() => {
                      setCreating(true);
                      setDrawing(true);
                      setSelected(null);
                    }}
                  >
                    <Plus /> New area
                  </Button>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Draw an area and choose a time window. The system loads
                  exposure data, maps every past Sentinel-1 pass in the window,
                  then maps each new pass as it arrives, with impact, risk and
                  draft alerts.
                </p>
              </div>
              <ScrollArea className="min-h-0 flex-1">
                <div className="space-y-2 p-3">
                  {aois.isLoading && (
                    <div className="p-2 text-xs text-muted-foreground">
                      Loading…
                    </div>
                  )}
                  {areas.map((a) => (
                    <AreaCard
                      key={a.slug}
                      a={a}
                      selected={a.slug === selected}
                      onSelect={() => setSelected(a.slug)}
                    />
                  ))}
                </div>
              </ScrollArea>
            </>
          )}
        </aside>

        <main className="relative min-w-0 flex-1">
          <AreaMap
            areas={areas}
            draft={creating ? draft.bbox : null}
            drawing={creating && drawing}
            onDraw={(b) => setDraft((d) => ({ ...d, bbox: b }))}
            onDrawEnd={() => setDrawing(false)}
            selected={selected}
            onSelect={(s) => !creating && setSelected(s)}
          />
          {creating && drawing && (
            <div className="pointer-events-none absolute top-3 left-1/2 -translate-x-1/2 rounded-md bg-primary px-3 py-1.5 text-xs text-primary-foreground shadow">
              Click and drag to draw the monitoring area
            </div>
          )}
          <div className="absolute bottom-8 left-3 rounded-md border bg-background/90 p-2 text-[11px] shadow-sm">
            {(
              [
                "monitoring",
                "backfilling",
                "loading",
                "scheduled",
                "paused",
                "ended",
                "failed",
              ] as MonitorState[]
            ).map((s) => (
              <div key={s} className="flex items-center gap-1.5">
                <span
                  className="size-2.5 rounded-sm"
                  style={{ background: STATE_COLOR[s] }}
                />
                {STATE_LABEL[s]}
              </div>
            ))}
          </div>
        </main>
      </div>
    </div>
  );
}
