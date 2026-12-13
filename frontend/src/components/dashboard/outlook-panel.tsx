"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CloudRain,
  Copy,
  Info,
  Radar,
  RefreshCw,
  ShieldCheck,
  Waves,
  X,
} from "lucide-react";
import { useState } from "react";
import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type {
  Aoi,
  ForecastAlert,
  Outlook,
  OutlookLevel,
  RainWindow,
} from "@/lib/api";
import { api } from "@/lib/api";
import {
  OUTLOOK_LABEL,
  OUTLOOK_STYLE,
  approx,
  hoursAgo,
  ictDate,
  nf,
  pct,
} from "@/lib/format";
import { cn } from "@/lib/utils";

// Thresholds mirror backend/app/services/outlook_core.py (RAIN_RATIO / FLOW_RATIO).
const RAIN_TICKS = [0.5, 0.75, 1];
const FLOW_TICKS = [0.75, 0.9, 1];
const WINDOW_LABEL = {
  "1": "Wettest day",
  "3": "Wettest 3 days",
  "7": "Wettest 7 days",
} as const;

const shortDate = (d: string | null | undefined) =>
  d
    ? new Date(`${d}T00:00:00+07:00`).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        timeZone: "Asia/Bangkok",
      })
    : "–";
const longDate = (d: string | null | undefined) =>
  d
    ? new Date(`${d}T00:00:00+07:00`).toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
        timeZone: "Asia/Bangkok",
      })
    : "–";

export function OutlookBadge({
  level,
  className,
}: {
  level: OutlookLevel | null | undefined;
  className?: string;
}) {
  if (!level) return null;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase",
        OUTLOOK_STYLE[level],
        className,
      )}
    >
      <CloudRain className="size-3" />
      {OUTLOOK_LABEL[level]}
    </span>
  );
}

/** Always-visible one-line summary above the run tabs. */
export function OutlookStrip({
  aoi,
  onOpen,
}: {
  aoi: Aoi;
  onOpen: () => void;
}) {
  const q = useQuery({
    queryKey: ["outlook", aoi.slug],
    queryFn: () => api.outlook(aoi.slug),
    refetchInterval: 5 * 60_000,
  });
  const o = q.data?.outlook;
  if (!o) return null;
  const g = o.summary.governing;
  const drafts = new Set(
    (q.data?.alerts ?? [])
      .filter((a) => a.status === "draft")
      .map((a) => a.outlook_id),
  ).size;
  const text =
    g.ratio == null
      ? `${nf.format(o.summary.rain.windows["3"].forecast ?? 0)} mm forecast over the next days`
      : g.kind === "flow"
        ? `River ${pct.format(g.ratio)} of the ${o.summary.flow?.reference_kind ?? "reference"}`
        : `${g.window}-day rain ${pct.format(g.ratio)} of the past flood`;
  return (
    <button
      onClick={onOpen}
      className="flex w-full items-center gap-2 border-b px-4 py-1.5 text-left text-[11px] hover:bg-muted/50"
      title="Open the flood outlook"
    >
      <OutlookBadge level={o.level} />
      <span className="min-w-0 flex-1 truncate text-muted-foreground">
        Outlook · {text}
      </span>
      {drafts > 0 && (
        <Badge variant="secondary" className="h-4 px-1 text-[10px]">
          {drafts} to review
        </Badge>
      )}
    </button>
  );
}

function Meter({ ratio, ticks }: { ratio: number | null; ticks: number[] }) {
  // Scale to 125 % so the 100 % (past event) mark is visible with room beyond it.
  const max = 1.25;
  const w = ratio == null ? 0 : Math.min(ratio, max) / max;
  const level = ratio == null ? 0 : ticks.filter((t) => ratio >= t).length;
  const fill = ["bg-slate-400", "bg-amber-400", "bg-orange-500", "bg-red-700"][
    level
  ];
  return (
    <div
      className="relative h-2 rounded-full bg-muted"
      role="meter"
      aria-valuenow={ratio ?? 0}
      aria-valuemin={0}
      aria-valuemax={max}
    >
      <div
        className={cn("h-2 rounded-full", fill)}
        style={{ width: `${w * 100}%` }}
      />
      {ticks.map((t) => (
        <div
          key={t}
          className={cn(
            "absolute -top-0.5 h-3 w-px",
            t === 1 ? "bg-foreground" : "bg-foreground/40",
          )}
          style={{ left: `${(t / max) * 100}%` }}
          title={t === 1 ? "Past event" : `${pct.format(t)} of past event`}
        />
      ))}
    </div>
  );
}

function WindowRow({ k, w }: { k: "1" | "3" | "7"; w: RainWindow }) {
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-medium">{WINDOW_LABEL[k]}</span>
        <span className="tabular-nums text-muted-foreground">
          <b className="text-foreground">{nf.format(w.forecast ?? 0)} mm</b>
          {w.reference != null && <> / {nf.format(w.reference)} mm</>}
          {w.ratio != null && (
            <span className="ml-1.5 font-semibold text-foreground">
              {pct.format(w.ratio)}
            </span>
          )}
        </span>
      </div>
      <Meter ratio={w.ratio} ticks={RAIN_TICKS} />
      <div className="flex justify-between text-[10px] text-muted-foreground">
        <span>
          {w.forecast_start === w.forecast_end
            ? shortDate(w.forecast_end)
            : `${shortDate(w.forecast_start)} – ${shortDate(w.forecast_end)}`}
        </span>
        {w.p_exceed != null && (
          <span title="Share of the 51 ECMWF ensemble forecasts that reach the past event's amount">
            {pct.format(w.p_exceed)} of {w.members} ensemble runs reach it
          </span>
        )}
      </div>
    </div>
  );
}

function RainChart({ o }: { o: Outlook }) {
  const data = o.daily.map((d) => ({ ...d, label: shortDate(d.date) }));
  const today = shortDate(o.summary.today);
  return (
    <div>
      <div className="mb-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1">
          <span className="size-2 rounded-sm bg-slate-300" /> Past 14 days
          (model)
        </span>
        <span className="flex items-center gap-1">
          <span className="size-2 rounded-sm bg-[var(--chart-1)]" /> Forecast
        </span>
        <span className="flex items-center gap-1">
          <span className="h-0 w-3 border-t-2 border-dashed border-[var(--chart-3)]" />{" "}
          Ensemble 90th percentile
        </span>
      </div>
      <div className="h-36">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart
            data={data}
            margin={{ left: -22, right: 4, top: 6 }}
            barCategoryGap={2}
          >
            <CartesianGrid
              strokeDasharray="3 3"
              vertical={false}
              stroke="var(--border)"
            />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 9 }}
              tickLine={false}
              axisLine={false}
              interval={3}
            />
            <YAxis
              tick={{ fontSize: 10 }}
              tickLine={false}
              axisLine={false}
              unit=""
            />
            <Tooltip
              contentStyle={{ fontSize: 12, borderRadius: 8 }}
              formatter={(v, name) => [
                `${nf.format(Number(v))} mm`,
                name === "p90" ? "Ensemble 90th pct" : "Rain",
              ]}
              labelFormatter={(l, p) =>
                `${l}${p?.[0]?.payload?.forecast ? " · forecast" : ""}`
              }
            />
            <ReferenceLine
              x={today}
              stroke="var(--muted-foreground)"
              strokeDasharray="2 2"
              label={{
                value: "today",
                fontSize: 9,
                position: "insideTopRight",
              }}
            />
            <Bar dataKey="mm" radius={[3, 3, 0, 0]}>
              {data.map((d) => (
                <Cell
                  key={d.date}
                  fill={d.forecast ? "var(--chart-1)" : "oklch(0.85 0.01 250)"}
                />
              ))}
            </Bar>
            <Line
              dataKey="p90"
              stroke="var(--chart-3)"
              strokeWidth={2}
              strokeDasharray="4 3"
              dot={false}
              connectNulls={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function RiverBlock({ o }: { o: Outlook }) {
  const f = o.discharge;
  if (!f) return null;
  const data = f.daily
    .filter((d) => d.q != null)
    .map((d) => ({ ...d, label: shortDate(d.date) }));
  const top = Math.max(...data.map((d) => d.q ?? 0));
  const showRef = f.reference != null && f.reference <= top * 1.6;
  return (
    <div className="rounded-lg border p-3">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-medium">
        <Waves className="size-3.5 text-primary" /> River discharge (GloFAS)
      </div>
      <div className="space-y-1 text-xs">
        <div className="flex items-baseline justify-between gap-2">
          <span>Highest in 15 days ({shortDate(f.peak_date)})</span>
          <span className="tabular-nums text-muted-foreground">
            <b className="text-foreground">{nf.format(f.peak)} m³/s</b>
            {f.reference != null && <> / {nf.format(f.reference)}</>}
            {f.ratio != null && (
              <span className="ml-1.5 font-semibold text-foreground">
                {pct.format(f.ratio)}
              </span>
            )}
          </span>
        </div>
        <Meter ratio={f.ratio} ticks={FLOW_TICKS} />
        <div className="text-[10px] text-muted-foreground">
          Compared with the {f.reference_kind} peak on{" "}
          {longDate(f.reference_date)}. Today {nf.format(f.now)} m³/s.
          {!showRef &&
            f.reference != null &&
            " The reference peak is far above this chart's scale."}
        </div>
      </div>
      <div className="mt-2 h-28">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ left: -14, right: 4, top: 6 }}>
            <CartesianGrid
              strokeDasharray="3 3"
              vertical={false}
              stroke="var(--border)"
            />
            <XAxis
              dataKey="label"
              tick={{ fontSize: 9 }}
              tickLine={false}
              axisLine={false}
              interval={4}
            />
            <YAxis
              tick={{ fontSize: 10 }}
              tickLine={false}
              axisLine={false}
              domain={[
                0,
                showRef ? Math.max(top, f.reference!) * 1.05 : "auto",
              ]}
            />
            <Tooltip
              contentStyle={{ fontSize: 12, borderRadius: 8 }}
              formatter={(v) => [
                `${nf.format(Number(v))} m³/s`,
                "Discharge (ensemble median)",
              ]}
              labelFormatter={(l, p) =>
                `${l}${p?.[0]?.payload?.forecast ? " · forecast" : ""}`
              }
            />
            <ReferenceLine
              x={shortDate(o.summary.today)}
              stroke="var(--muted-foreground)"
              strokeDasharray="2 2"
            />
            {showRef && (
              <ReferenceLine
                y={f.reference!}
                stroke="var(--destructive)"
                strokeDasharray="4 3"
                label={{
                  value: f.reference_kind,
                  fontSize: 9,
                  position: "insideTopLeft",
                }}
              />
            )}
            <Line
              dataKey="q"
              stroke="var(--chart-1)"
              strokeWidth={2}
              dot={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function ForecastAlerts({
  slug,
  alerts,
}: {
  slug: string;
  alerts: ForecastAlert[];
}) {
  const qc = useQueryClient();
  const [lang, setLang] = useState<"th" | "en">("th");
  const [reviewer, setReviewer] = useState("");
  const review = useMutation({
    mutationFn: ({
      id,
      status,
    }: {
      id: number;
      status: ForecastAlert["status"];
    }) =>
      api.reviewForecastAlert(id, {
        status,
        reviewed_by: reviewer || undefined,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["outlook", slug] }),
    onError: (e) => toast.error(e.message),
  });
  const list = alerts.filter((a) => a.lang === lang);
  if (!alerts.length)
    return (
      <p className="rounded-lg border border-dashed p-3 text-center text-[11px] text-muted-foreground">
        No forecast alerts in the last 14 days. Drafts are written automatically
        when the outlook reaches Watch or above.
      </p>
    );
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <Input
          placeholder="Reviewer name"
          value={reviewer}
          onChange={(e) => setReviewer(e.target.value)}
          className="h-8 text-xs"
        />
        <ToggleGroup
          value={[lang]}
          onValueChange={(v) => v[0] && setLang(v[0] as "th" | "en")}
          size="sm"
          variant="outline"
        >
          <ToggleGroupItem value="th" className="font-thai text-xs">
            ไทย
          </ToggleGroupItem>
          <ToggleGroupItem value="en" className="text-xs">
            EN
          </ToggleGroupItem>
        </ToggleGroup>
      </div>
      {list.map((a) => (
        <div
          key={a.id}
          className={cn(
            "rounded-lg border p-3",
            a.status === "rejected" && "opacity-50",
          )}
        >
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <OutlookBadge level={a.level} />
            <Badge
              variant={a.status === "approved" ? "default" : "outline"}
              className="text-[10px]"
            >
              {a.status}
              {a.reviewed_by ? ` · ${a.reviewed_by}` : ""}
            </Badge>
          </div>
          <div
            className={cn(
              "text-sm font-semibold",
              a.lang === "th" && "font-thai",
            )}
          >
            {a.title}
          </div>
          <p
            className={cn(
              "mt-1 text-xs leading-relaxed whitespace-pre-line text-muted-foreground",
              a.lang === "th" && "font-thai",
            )}
          >
            {a.body}
          </p>
          <div className="mt-2 flex items-center justify-between">
            <span className="text-[10px] text-muted-foreground">
              {a.reviewed_at
                ? `reviewed ${ictDate(a.reviewed_at)}`
                : `drafted ${ictDate(a.created_at)}`}
            </span>
            <div className="flex gap-1">
              <Button
                size="icon-xs"
                variant="ghost"
                title="Copy text (for LINE / SMS / radio)"
                onClick={() => {
                  navigator.clipboard.writeText(`${a.title}\n${a.body}`);
                  toast.success("Copied");
                }}
              >
                <Copy />
              </Button>
              {a.status !== "approved" && (
                <Button
                  size="xs"
                  onClick={() =>
                    review.mutate({ id: a.id, status: "approved" })
                  }
                  disabled={!reviewer}
                >
                  <Check /> Approve
                </Button>
              )}
              {a.status === "draft" && (
                <Button
                  size="xs"
                  variant="outline"
                  onClick={() =>
                    review.mutate({ id: a.id, status: "rejected" })
                  }
                  disabled={!reviewer}
                >
                  <X /> Reject
                </Button>
              )}
            </div>
          </div>
        </div>
      ))}
      {!reviewer && list.some((a) => a.status === "draft") && (
        <p className="text-center text-[11px] text-muted-foreground">
          Enter a reviewer name to approve or reject.
        </p>
      )}
    </div>
  );
}

export function OutlookPanel({ aoi }: { aoi: Aoi }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["outlook", aoi.slug],
    queryFn: () => api.outlook(aoi.slug),
    refetchInterval: 5 * 60_000,
  });
  const refresh = useMutation({
    mutationFn: () => api.refreshOutlook(aoi.slug),
    onSuccess: (d) => qc.setQueryData(["outlook", aoi.slug], d),
    onError: (e) => toast.error(e.message),
  });

  if (q.isLoading) return <Skeleton className="h-64 w-full" />;
  const o = q.data?.outlook;
  const ref = o?.reference;

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold">Flood outlook</span>
            {o && <OutlookBadge level={o.level} />}
          </div>
          <div className="text-[11px] text-muted-foreground">
            {o
              ? `ECMWF forecast · updated ${hoursAgo(o.issued_at)}`
              : "Not computed yet for this area."}
          </div>
        </div>
        <Button
          size="sm"
          variant="outline"
          onClick={() => refresh.mutate()}
          disabled={refresh.isPending}
        >
          <RefreshCw
            className={cn("size-3.5", refresh.isPending && "animate-spin")}
          />{" "}
          Refresh
        </Button>
      </div>

      {o && (
        <>
          {o.summary.why.length > 0 && (
            <ul className="list-disc space-y-0.5 rounded-lg border bg-muted/40 py-2 pr-2 pl-6 text-[11px]">
              {o.summary.why.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          )}

          <div className="rounded-lg border p-3">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-medium">
              <CloudRain className="size-3.5 text-primary" /> Forecast rain vs
              the past flood
            </div>
            <p className="mb-3 text-[11px] leading-relaxed text-muted-foreground">
              {ref ? (
                <>
                  Compared with the rain the same model gave before the flood
                  mapped on <b>{longDate(ref.date)}</b>
                  {ref.population_affected ? (
                    <>
                      {" "}
                      ({approx(ref.population_affected)} people in flooded
                      areas)
                    </>
                  ) : null}
                  . 100 % means as much rain as then.
                </>
              ) : (
                <>
                  No past flood has been mapped in this area yet, so rain is
                  checked only against the TMD &ldquo;very heavy rain&rdquo;
                  threshold (90.1 mm in a day). The comparison appears after the
                  first sizeable flood is mapped.
                </>
              )}
            </p>
            <div className="space-y-3">
              {(["1", "3", "7"] as const).map((k) => (
                <WindowRow key={k} k={k} w={o.summary.rain.windows[k]} />
              ))}
            </div>
            <div className="mt-3 flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
              <span>
                Heaviest day ahead:{" "}
                <b className="text-foreground">
                  {nf.format(o.summary.rain.max_day_mm)} mm
                </b>{" "}
                ({shortDate(o.summary.rain.max_day_date)})
              </span>
              <span>
                Last 7 days: {nf.format(o.summary.rain.past_7d_mm)} mm
              </span>
            </div>
          </div>

          <div className="rounded-lg border p-3">
            <RainChart o={o} />
          </div>

          <RiverBlock o={o} />

          {o.summary.next_pass && (
            <div className="flex items-center gap-2 rounded-lg border p-3">
              <Radar className="size-3.5 shrink-0 text-primary" />
              <span>
                Next expected Sentinel-1 pass:{" "}
                <b>{ictDate(o.summary.next_pass)} ICT</b>
                {(o.level === "warning" || o.level === "severe") &&
                  " · checking for new passes every 15 minutes"}
              </span>
            </div>
          )}
        </>
      )}

      <div>
        <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
          <ShieldCheck className="size-3.5" /> Forecast alerts · officer
          approval required
        </div>
        <ForecastAlerts slug={aoi.slug} alerts={q.data?.alerts ?? []} />
      </div>

      <div className="flex gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-[11px] leading-relaxed text-amber-950 dark:bg-amber-950/30 dark:text-amber-100">
        <Info className="mt-0.5 size-3.5 shrink-0" />
        <span>
          A model forecast, not an observed flood. Weather models often
          under-estimate extreme rain, so a low percentage is not an all-clear;
          follow TMD and DDPM warnings. Rain: ECMWF IFS 0.25° and its 51-member
          ensemble; river: GloFAS v4 (Copernicus Emergency Management Service).
          Both via Open-Meteo, CC BY 4.0.
        </span>
      </div>
    </div>
  );
}
