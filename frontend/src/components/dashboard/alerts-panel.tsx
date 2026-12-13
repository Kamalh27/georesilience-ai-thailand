"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Copy,
  Megaphone,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { Alert, Run } from "@/lib/api";
import { api } from "@/lib/api";
import { LEVEL_STYLE, ictDate } from "@/lib/format";
import { cn } from "@/lib/utils";

export function AlertsPanel({ run }: { run: Run }) {
  const qc = useQueryClient();
  const [lang, setLang] = useState<"th" | "en">("th");
  const [reviewer, setReviewer] = useState("");
  const alerts = useQuery({
    queryKey: ["alerts", run.id],
    queryFn: () => api.alerts(run.id),
  });

  const generate = useMutation({
    mutationFn: () => api.generateAlerts(run.id),
    onSuccess: (r) => {
      toast.success(`${r.created} draft messages generated`);
      qc.invalidateQueries({ queryKey: ["alerts", run.id] });
    },
    onError: (e) => toast.error(String(e)),
  });
  const review = useMutation({
    mutationFn: ({ id, status }: { id: number; status: Alert["status"] }) =>
      api.reviewAlert(id, { status, reviewed_by: reviewer || undefined }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts", run.id] }),
    onError: (e) => toast.error(String(e)),
  });

  const list = (alerts.data ?? []).filter((a) => a.lang === lang);
  const counts = { draft: 0, approved: 0, rejected: 0 };
  list.forEach((a) => counts[a.status]++);

  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs leading-relaxed text-amber-950 dark:bg-amber-950/30 dark:text-amber-100">
        <div className="mb-1 flex items-center gap-1.5 font-medium">
          <ShieldCheck className="size-3.5" /> Human-in-the-loop
        </div>
        Messages are generated from fixed templates filled only with PostGIS
        results, so no numbers are invented. Each draft must be approved by a
        duty officer before it is shared. Approval is logged with name and time.
      </div>

      <div className="flex items-center gap-2">
        <Input
          placeholder="Reviewer name (e.g. DDPM duty officer)"
          value={reviewer}
          onChange={(e) => setReviewer(e.target.value)}
          className="h-8 text-xs"
        />
        <Button
          size="sm"
          variant="outline"
          onClick={() => generate.mutate()}
          disabled={generate.isPending}
        >
          <RefreshCw
            className={cn("size-3.5", generate.isPending && "animate-spin")}
          />
          {list.length ? "Regenerate" : "Generate"}
        </Button>
      </div>

      <div className="flex items-center justify-between">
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
            English
          </ToggleGroupItem>
        </ToggleGroup>
        <div className="text-[11px] text-muted-foreground">
          {counts.draft} draft · {counts.approved} approved · {counts.rejected}{" "}
          rejected
        </div>
      </div>

      {list.length === 0 && !alerts.isLoading && (
        <div className="flex flex-col items-center gap-2 rounded-lg border border-dashed p-6 text-center text-xs text-muted-foreground">
          <Megaphone className="size-5" />
          No messages yet. Generate drafts from this run&apos;s impact results.
        </div>
      )}

      {list.map((a) => (
        <div
          key={a.id}
          className={cn(
            "rounded-lg border p-3",
            a.status === "rejected" && "opacity-50",
          )}
        >
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span
              className={cn(
                "rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase",
                LEVEL_STYLE[a.level],
              )}
            >
              {a.level}
            </span>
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
              "mt-1 text-xs leading-relaxed text-muted-foreground",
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
