"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { GroundTruth } from "@/components/dashboard/ground-truth";
import type { Run } from "@/lib/api";
import { api } from "@/lib/api";
import { ictDate, nf1, pct } from "@/lib/format";

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 border-b py-1 text-xs last:border-0">
      <span className="text-muted-foreground">{k}</span>
      <span className="text-right font-medium tabular-nums">{v}</span>
    </div>
  );
}

export function EvidencePanel({ run }: { run: Run }) {
  const model = useQuery({ queryKey: ["model"], queryFn: api.model });
  const x = run.metrics.xai;
  const p = run.metrics.processing;
  const t = run.metrics.timing;

  const gate = x
    ? [
        { name: "Model: new water", v: x.candidate_km2, c: "#93c5fd" },
        { name: "Accepted (high)", v: x.high_km2, c: "#1d4ed8" },
        {
          name: "Accepted (medium)",
          v: Math.max(0, x.flood_km2 - x.high_km2),
          c: "#60a5fa",
        },
        { name: "Rejected: slope", v: x.rejected_by_slope_km2, c: "#f97316" },
        {
          name: "Rejected: no Δσ⁰ drop",
          v: x.rejected_by_delta_km2,
          c: "#fb923c",
        },
      ]
    : [];

  const cards = model.data ? Object.entries(model.data) : [];

  return (
    <div className="space-y-4">
      <GroundTruth run={run} />
      {x && (
        <section className="rounded-lg border p-3">
          <div className="text-sm font-semibold">
            Physics check (explainability)
          </div>
          <p className="mt-0.5 text-xs leading-snug text-muted-foreground">
            A pixel counts as flood only if the model calls it water that was
            dry in the baseline, and the physics agrees: radar backscatter
            dropped (Δσ⁰ &lt; {x.thresholds.delta_db} dB, the specular
            reflection of open water) on flat terrain (slope &lt;{" "}
            {x.thresholds.slope_deg}°). Permanent water (JRC occurrence ≥{" "}
            {x.thresholds.permanent_water_occurrence}%) is excluded.
          </p>
          <div className="mt-2 h-36">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={gate}
                layout="vertical"
                margin={{ left: 0, right: 30 }}
              >
                <XAxis type="number" hide />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={130}
                  tick={{ fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  contentStyle={{ fontSize: 12, borderRadius: 8 }}
                  formatter={(v) => [`${nf1.format(Number(v))} km²`, "Area"]}
                />
                <Bar
                  dataKey="v"
                  radius={[0, 4, 4, 0]}
                  label={{
                    position: "right",
                    fontSize: 10,
                    formatter: (v: unknown) => nf1.format(Number(v)),
                  }}
                >
                  {gate.map((g) => (
                    <Cell key={g.name} fill={g.c} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <Row
            k="Physics agreement (new water with Δσ⁰ drop)"
            v={pct.format(x.physics_agreement)}
          />
          <Row
            k="Mean Δσ⁰ inside flood"
            v={`${nf1.format(x.mean_delta_db_flood)} dB`}
          />
          <Row
            k="Mean water probability inside flood"
            v={pct.format(x.mean_prob_flood)}
          />
          <Row
            k="Water already present in baseline"
            v={`${nf1.format(x.pre_existing_water_km2)} km²`}
          />
          {x.urban_possible_km2 !== undefined && (
            <Row
              k={`Possible urban flooding (Δσ⁰ > +${x.thresholds.urban_delta_db ?? 3} dB in built-up)`}
              v={`${nf1.format(x.urban_possible_km2)} km² · mean ${nf1.format(x.mean_delta_db_urban ?? 0)} dB`}
            />
          )}
          <Row k="Valid SAR coverage of AOI" v={pct.format(x.valid_coverage)} />
        </section>
      )}

      {p && (
        <section className="rounded-lg border p-3">
          <div className="mb-1 text-sm font-semibold">Data lineage</div>
          <Row
            k="Post-event pass"
            v={`${p.post.platform} · ${ictDate(p.post.acquired)}`}
          />
          <Row
            k="Product"
            v={
              p.post.collection === "sentinel-1-rtc"
                ? "RTC γ⁰ (terrain-corrected)"
                : "GRD σ⁰ (fast path)"
            }
          />
          {p.coregistration && (
            <Row
              k="Aligned to RTC baseline"
              v={`${Math.round(Math.hypot(...p.coregistration.shift_px) * p.grid.res_m)} m shift${
                p.coregistration.corr_after !== undefined
                  ? ` · r ${p.coregistration.corr_before?.toFixed(2)} → ${p.coregistration.corr_after.toFixed(2)}`
                  : ""
              }`}
            />
          )}
          <Row
            k="Orbit"
            v={`${p.post.orbit} · relative ${p.post.relative_orbit}`}
          />
          <Row k="AOI coverage" v={pct.format(p.post.coverage)} />
          <Row
            k="Baseline"
            v={`${p.baseline.n} passes · ${p.baseline.dates.at(-1)} → ${p.baseline.dates[0]}`}
          />
          <Row
            k="Grid"
            v={`${p.grid.crs} · ${p.grid.res_m} m · ${p.grid.width}×${p.grid.height}`}
          />
          <Row k="Model" v={run.model ?? "-"} />
          {t && (
            <Row k="Processing time" v={`${Math.round(t.processing_s)} s`} />
          )}
          {t && (
            <Row
              k="Map ready after acquisition"
              v={`${nf1.format(t.hours_since_acquisition)} h`}
            />
          )}
        </section>
      )}

      {cards.length > 0 && (
        <section className="rounded-lg border p-3">
          <div className="text-sm font-semibold">
            Model card · water segmentation
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Frozen OlmoEarth encoder (Ai2) with trained heads. Scored on
            Sen1Floods11 hand-labelled chips, including Bolivia, a country held
            out of training. Baseline: per-chip Otsu threshold on VV.
          </p>
          <table className="mt-2 w-full text-xs">
            <thead className="text-muted-foreground">
              <tr>
                <th className="py-1 text-left font-medium">IoU (water)</th>
                <th className="py-1 text-right font-medium">Test</th>
                <th className="py-1 text-right font-medium">Bolivia</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {cards.map(([k, c]) => (
                <tr key={k} className="border-t">
                  <td className="py-1">
                    {c.head === "embunet"
                      ? "OlmoEarth + EmbUNet"
                      : "OlmoEarth + linear probe"}
                  </td>
                  <td className="py-1 text-right">
                    {c.results.test.model.iou.toFixed(3)}
                  </td>
                  <td className="py-1 text-right">
                    {c.results.bolivia.model.iou.toFixed(3)}
                  </td>
                </tr>
              ))}
              {cards[0] && (
                <tr className="border-t text-muted-foreground">
                  <td className="py-1">Otsu threshold (VV)</td>
                  <td className="py-1 text-right">
                    {cards[0][1].results.test.otsu_vv.iou.toFixed(3)}
                  </td>
                  <td className="py-1 text-right">
                    {cards[0][1].results.bolivia.otsu_vv.iou.toFixed(3)}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
