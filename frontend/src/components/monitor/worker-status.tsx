"use client";

import { useQuery } from "@tanstack/react-query";
import { Cpu } from "lucide-react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { api } from "@/lib/api";
import { hoursAgo } from "@/lib/format";

const STATE_LABEL: Record<string, string> = {
  starting: "starting",
  idle: "idle",
  polling: "checking for passes",
  setup: "setting up an area",
  running: "mapping",
};

export function useWorkerStatus() {
  return useQuery({ queryKey: ["worker-status"], queryFn: api.workerStatus, refetchInterval: 10_000 });
}

/** Online / offline pill for the monitoring worker, with the queue length. */
export function WorkerStatusPill() {
  const { data } = useWorkerStatus();
  if (!data) return null;
  const w = data.workers.find((x) => x.alive);
  const queue = data.queue.queued + data.queue.running;
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <div className="hidden items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] text-muted-foreground md:flex" />
        }
      >
        <span className={`size-2 rounded-full ${data.online ? "bg-green-500" : "bg-red-500"}`} />
        <Cpu className="size-3.5" />
        {data.online ? `Worker ${STATE_LABEL[w?.state ?? ""] ?? w?.state}` : "Worker offline"}
        {queue > 0 && <span className="text-foreground">· {queue} in queue</span>}
      </TooltipTrigger>
      <TooltipContent className="max-w-72 text-xs">
        {data.online ? (
          <>
            {w?.detail ?? "Waiting for work"}. Checks every monitored area for new Sentinel-1 passes every{" "}
            {data.poll_minutes} min; new areas are picked up within seconds.
          </>
        ) : (
          <>
            No worker has reported in{data.workers[0] ? ` since ${hoursAgo(data.workers[0].heartbeat)}` : ""}. Areas and
            runs wait in the queue until one starts: run <code>just dev</code> or <code>just worker</code>.
          </>
        )}
        {data.queue.failed_24h > 0 && <div className="mt-1">{data.queue.failed_24h} run(s) failed in the last 24 h.</div>}
      </TooltipContent>
    </Tooltip>
  );
}
