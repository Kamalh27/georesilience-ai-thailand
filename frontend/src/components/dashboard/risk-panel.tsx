"use client";

import { Skeleton } from "@/components/ui/skeleton";
import type { DistrictImpact, Impact } from "@/lib/api";
import { RISK_COLORS, RISK_LABEL, approx } from "@/lib/format";

function Bar({ v, color }: { v: number | null; color: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
      <div
        className="h-full rounded-full"
        style={{ width: `${Math.round((v ?? 0) * 100)}%`, background: color }}
      />
    </div>
  );
}

export function RiskPanel({
  impact,
  onFocusDistrict,
}: {
  impact: Impact | undefined;
  onFocusDistrict: (d: DistrictImpact) => void;
}) {
  if (!impact) return <Skeleton className="h-64 w-full" />;
  const ranked = impact.districts
    .filter((d) => d.risk !== null)
    .sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99));
  const r = impact.risk;
  const w = r?.weights ?? { hazard: 0.4, exposure: 0.4, vulnerability: 0.2 };

  return (
    <div className="space-y-4">
      <div className="rounded-lg border bg-muted/30 p-3 text-xs leading-relaxed">
        <div className="mb-1 font-medium text-foreground">
          How risk is scored
        </div>
        <p className="text-muted-foreground">
          INFORM-style index on a {r?.hex_edge_m ?? 500} m hexagon grid,
          computed in PostGIS:{" "}
          <span className="font-mono text-foreground">
            R = H^{w.hazard} · E^{w.exposure} · V^{w.vulnerability}
          </span>
          .
          <br />
          <b className="text-foreground">H</b> hazard: share of the cell
          flooded, plus proximity to flood water.{" "}
          <b className="text-foreground">E</b> exposure: WorldPop people and
          building count. <b className="text-foreground">V</b> access proxy:
          share of roads cut and distance to the nearest dry health facility. It
          has a lower weight because it is only a proxy.
        </p>
        {r && (
          <p className="mt-2 text-foreground">
            <b>{r.cells_high_or_above}</b> cells at high or very high risk, home
            to about <b>{approx(r.population_high_or_above)}</b> people.
          </p>
        )}
      </div>

      <div className="flex flex-wrap gap-1.5">
        {(Object.keys(RISK_COLORS) as (keyof typeof RISK_COLORS)[]).map((k) => (
          <span
            key={k}
            className="inline-flex items-center gap-1 text-[11px] text-muted-foreground"
          >
            <span
              className="size-2.5 rounded-sm border"
              style={{ background: RISK_COLORS[k] }}
            />
            {RISK_LABEL[k]}
          </span>
        ))}
      </div>

      <div className="space-y-2">
        <div className="text-xs font-medium text-muted-foreground">
          District priority ranking
        </div>
        {ranked.map((d) => (
          <button
            key={d.admin_id}
            onClick={() => onFocusDistrict(d)}
            className="w-full rounded-lg border p-2.5 text-left transition-colors hover:bg-muted/40"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="w-5 text-xs font-semibold tabular-nums text-muted-foreground">
                  #{d.rank}
                </span>
                <div>
                  <div className="text-sm font-medium leading-tight">
                    {d.name}
                  </div>
                  {d.name_th && (
                    <div className="font-thai text-[11px] text-muted-foreground">
                      {d.name_th}
                    </div>
                  )}
                </div>
              </div>
              <span
                className="rounded px-1.5 py-0.5 text-[11px] font-medium"
                style={{
                  background: RISK_COLORS[d.risk_class ?? "very_low"],
                  color:
                    d.risk_class === "high" || d.risk_class === "very_high"
                      ? "white"
                      : "#111827",
                }}
              >
                {RISK_LABEL[d.risk_class ?? "very_low"]} ·{" "}
                {(d.risk ?? 0).toFixed(2)}
              </span>
            </div>
            <div className="mt-2 grid grid-cols-3 gap-2 text-[10px] text-muted-foreground">
              <div>
                Hazard <Bar v={d.hazard} color="#2563eb" />
              </div>
              <div>
                Exposure <Bar v={d.exposure} color="#7c3aed" />
              </div>
              <div>
                Vulnerability <Bar v={d.vulnerability} color="#ea580c" />
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
