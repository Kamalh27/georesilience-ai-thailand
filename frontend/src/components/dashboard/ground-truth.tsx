"use client";

import { useQuery } from "@tanstack/react-query";
import { Megaphone, Users } from "lucide-react";
import Link from "next/link";

import type { Run } from "@/lib/api";
import { AGREEMENT, crowdApi, type Agreement } from "@/lib/crowd";
import { pct } from "@/lib/format";

const ORDER: Agreement[] = [
  "hit",
  "urban",
  "miss",
  "false_alarm",
  "correct_dry",
  "no_data",
];

/** How the run's flood map agrees with verified ground reports near its pass time. */
export function GroundTruth({ run }: { run: Run }) {
  const q = useQuery({
    queryKey: ["ground-truth", run.id],
    queryFn: () => crowdApi.groundTruth(run.id),
    refetchInterval: 60_000,
  });
  const g = q.data;
  if (!g) return null;
  const v = g.verified;
  const total = ORDER.reduce((s, k) => s + v[k], 0);
  const pending = ORDER.reduce((s, k) => s + g.pending[k], 0);

  return (
    <section className="rounded-lg border p-3">
      <div className="mb-1 flex items-center gap-1.5 text-xs font-medium">
        <Users className="size-3.5 text-primary" /> Ground reports vs this map
      </div>
      <p className="mb-2 text-[11px] text-muted-foreground">
        Verified reports within ±{g.window_hours} h of the pass, compared with
        the map within about 30 m of each report.
      </p>
      {total === 0 ? (
        <p className="rounded-md border border-dashed p-3 text-center text-[11px] text-muted-foreground">
          No verified reports for this pass yet
          {pending ? ` (${pending} awaiting review)` : ""}.{" "}
          <Link href="/reports" className="underline">
            Review reports
          </Link>{" "}
          or share the{" "}
          <Link href="/report" className="underline" target="_blank">
            report form
          </Link>
          .
        </p>
      ) : (
        <>
          <div className="mb-2 grid grid-cols-2 gap-2 text-center">
            <div className="rounded-md bg-muted/60 p-2">
              <div className="text-lg font-semibold tabular-nums">
                {g.detected_share == null ? "–" : pct.format(g.detected_share)}
              </div>
              <div className="text-[10px] text-muted-foreground">
                of flooded reports are on the map
              </div>
            </div>
            <div className="rounded-md bg-muted/60 p-2">
              <div className="text-lg font-semibold tabular-nums">
                {g.false_alarm_share == null
                  ? "–"
                  : pct.format(g.false_alarm_share)}
              </div>
              <div className="text-[10px] text-muted-foreground">
                of dry reports mapped as flood
              </div>
            </div>
          </div>
          <ul className="space-y-1 text-[11px]">
            {ORDER.filter((k) => v[k] > 0).map((k) => (
              <li key={k} className="flex items-center gap-2">
                <span
                  className="size-2.5 shrink-0 rounded-full"
                  style={{ background: AGREEMENT[k].color }}
                />
                <span className="flex-1">{AGREEMENT[k].label}</span>
                <span className="font-medium tabular-nums">{v[k]}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[10px] text-muted-foreground">
            {total} verified{pending ? `, ${pending} awaiting review` : ""}.
            Reports are where people are, often near roads and towns, so this is
            a check, not an unbiased accuracy measure.
          </p>
        </>
      )}
      {pending > 0 && total > 0 && (
        <Link
          href="/reports"
          className="mt-2 flex items-center gap-1 text-[11px] underline"
        >
          <Megaphone className="size-3" /> Review {pending} pending
        </Link>
      )}
    </section>
  );
}
