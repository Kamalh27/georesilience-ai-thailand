"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Building2,
  Cross,
  GraduationCap,
  Route,
  TriangleAlert,
  Users,
  Waves,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Skeleton } from "@/components/ui/skeleton";
import type { DistrictImpact, Impact, Run } from "@/lib/api";
import { api } from "@/lib/api";
import { approx, eventTitle, ictDate, nf1 } from "@/lib/format";

function Kpi({
  icon: Icon,
  label,
  value,
  sub,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: string;
  sub?: string;
}) {
  return (
    <div className="rounded-lg border bg-card p-3">
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Icon className="size-3.5" />
        {label}
      </div>
      <div className="mt-1 text-xl font-semibold tabular-nums tracking-tight">
        {value}
      </div>
      {sub && <div className="text-[11px] text-muted-foreground">{sub}</div>}
    </div>
  );
}

export function ImpactPanel({
  run,
  impact,
  onFocusDistrict,
}: {
  run: Run;
  impact: Impact | undefined;
  onFocusDistrict: (d: DistrictImpact) => void;
}) {
  const timeline = useQuery({
    queryKey: ["timeline", run.id],
    queryFn: () => api.timeline(run.id),
  });
  const points = (timeline.data ?? []).map((t) => ({
    ...t,
    day: new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Bangkok",
      day: "numeric",
      month: "short",
    }).format(new Date(t.acquired_at)),
    when: ictDate(t.acquired_at),
  }));
  const byId = new Map(points.map((p) => [p.id, p]));
  const current = byId.get(run.id);
  const s = impact?.summary;
  if (!impact || !s) return <Skeleton className="h-64 w-full" />;
  const affected = impact.districts.filter((d) => d.flooded_km2 > 0.01);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2">
        <Kpi
          icon={Waves}
          label="New flood water"
          value={`${nf1.format(s.flooded_km2 ?? 0)} km²`}
          sub={`${s.districts ?? 0} districts`}
        />
        <Kpi
          icon={Users}
          label="People exposed"
          value={approx(s.population_affected)}
          sub={`of ${approx(s.population_total)} in AOI (WorldPop)`}
        />
        <Kpi
          icon={Building2}
          label="Buildings affected"
          value={approx(s.buildings_affected)}
          sub={`of ${approx(s.buildings_total)} footprints`}
        />
        <Kpi
          icon={Route}
          label="Roads flooded"
          value={`${nf1.format(s.roads_flooded_km ?? 0)} km`}
        />
        <Kpi
          icon={Cross}
          label="Health facilities"
          value={String(s.health_affected ?? 0)}
          sub="in or within 25 m of flood"
        />
        <Kpi
          icon={GraduationCap}
          label="Schools"
          value={String(s.education_affected ?? 0)}
          sub="in or within 25 m of flood"
        />
      </div>

      {s.urban_possible && s.urban_possible.km2 > 0 && (
        <div className="rounded-lg border border-orange-300 bg-orange-50 p-3 text-xs leading-relaxed text-orange-950 dark:bg-orange-950/30 dark:text-orange-100">
          <div className="mb-1 flex items-center gap-1.5 font-medium">
            <TriangleAlert className="size-3.5" /> Possible urban flooding (low
            confidence)
          </div>
          In built-up areas, water between buildings <b>raises</b> radar
          backscatter (double bounce), so open-water mapping misses it. Areas
          with a strong backscatter rise:{" "}
          <b>{nf1.format(s.urban_possible.km2)} km²</b>, about{" "}
          <b>{approx(s.urban_possible.buildings)}</b> buildings and{" "}
          <b>{approx(s.urban_possible.population)}</b> people. Check on the
          ground before acting. These are not included in the totals above.
        </div>
      )}

      {points.length > 1 && (
        <div className="rounded-lg border p-3">
          <div className="mb-2 text-xs text-muted-foreground">
            <div className="font-medium">
              Event evolution · flooded area per Sentinel-1 pass
            </div>
            <div className="text-[11px]">
              {eventTitle(run.event_name) ?? "Monitoring passes"} ·{" "}
              {ictDate(points[0].acquired_at, false)} to{" "}
              {ictDate(points[points.length - 1].acquired_at, false)}
            </div>
          </div>
          <div className="h-32">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={points} margin={{ left: -18, right: 8, top: 6 }}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="var(--border)"
                />
                <XAxis
                  dataKey="id"
                  tickFormatter={(id) => byId.get(id)?.day ?? ""}
                  tick={{ fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                  minTickGap={12}
                />
                <YAxis
                  tick={{ fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 8 }}
                  labelFormatter={(id) => byId.get(Number(id))?.when ?? ""}
                  formatter={(v) => [`${nf1.format(Number(v))} km²`, "Flooded"]}
                />
                <Area
                  type="monotone"
                  dataKey="flooded_km2"
                  stroke="var(--chart-1)"
                  fill="var(--chart-1)"
                  fillOpacity={0.25}
                  strokeWidth={2}
                  dot={{ r: 2.5, strokeWidth: 0, fill: "var(--chart-1)" }}
                  isAnimationActive={false}
                />
                {current && (
                  <ReferenceDot
                    x={current.id}
                    y={current.flooded_km2 ?? 0}
                    r={5}
                    fill="var(--chart-1)"
                    stroke="var(--background)"
                    strokeWidth={2}
                  />
                )}
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div>
        <div className="mb-1.5 text-xs font-medium text-muted-foreground">
          Districts (amphoe) with flooding · click to zoom
        </div>
        <div className="overflow-hidden rounded-lg border">
          <table className="w-full text-xs">
            <thead className="bg-muted/60 text-muted-foreground">
              <tr>
                <th className="px-2 py-1.5 text-left font-medium">District</th>
                <th className="px-2 py-1.5 text-right font-medium">km²</th>
                <th className="px-2 py-1.5 text-right font-medium">People</th>
                <th className="px-2 py-1.5 text-right font-medium">Bldgs</th>
              </tr>
            </thead>
            <tbody>
              {affected.length === 0 && (
                <tr>
                  <td
                    colSpan={4}
                    className="px-2 py-3 text-center text-muted-foreground"
                  >
                    No district with new flood water in this pass.
                  </td>
                </tr>
              )}
              {affected.map((d) => (
                <tr
                  key={d.admin_id}
                  className="cursor-pointer border-t hover:bg-muted/40"
                  onClick={() => onFocusDistrict(d)}
                >
                  <td className="px-2 py-1.5">
                    <div className="font-medium">{d.name}</div>
                    {d.name_th && (
                      <div className="font-thai text-[11px] text-muted-foreground">
                        {d.name_th}
                      </div>
                    )}
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">
                    {nf1.format(d.flooded_km2)}
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">
                    {approx(d.population_affected)}
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">
                    {approx(d.buildings_affected)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] leading-snug text-muted-foreground">
          Estimates from a 10 m Sentinel-1 flood map intersected in PostGIS with
          Overture building footprints, WorldPop 2025 (100 m, area-weighted) and
          Overture roads/places. People counts are rounded; they show exposure,
          not casualties.
        </p>
      </div>
    </div>
  );
}
