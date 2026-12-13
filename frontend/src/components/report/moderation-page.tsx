"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Check,
  Clock,
  Copy,
  ExternalLink,
  Film,
  ImageOff,
  KeyRound,
  Loader2,
  MapPin,
  Megaphone,
  Satellite,
  Search,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { api, ApiError } from "@/lib/api";
import {
  AGREEMENT,
  WATER_LABEL,
  crowdApi,
  moderationKey,
  useMediaSrc,
  type GroundReport,
  type ReportStatus,
} from "@/lib/crowd";
import { ictDate } from "@/lib/format";
import { cn } from "@/lib/utils";

function Thumb({
  m,
  onOpen,
}: {
  m: GroundReport["media"][number];
  onOpen: () => void;
}) {
  const src = useMediaSrc(m.thumb);
  return (
    <button
      onClick={onOpen}
      className="relative size-20 shrink-0 overflow-hidden rounded-md border bg-muted"
      title="Open"
    >
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" className="size-full object-cover" />
      ) : (
        <ImageOff className="m-auto size-5 text-muted-foreground" />
      )}
      {m.kind === "video" && (
        <span className="absolute right-1 bottom-1 flex items-center gap-0.5 rounded bg-black/60 px-1 text-[9px] text-white">
          <Film className="size-2.5" />{" "}
          {m.duration_s ? `${Math.round(m.duration_s)}s` : ""}
        </span>
      )}
    </button>
  );
}

function MediaViewer({
  m,
  onClose,
}: {
  m: GroundReport["media"][number] | null;
  onClose: () => void;
}) {
  const src = useMediaSrc(m?.url);
  return (
    <Dialog open={!!m} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{m?.kind === "video" ? "Video" : "Photo"}</DialogTitle>
          <DialogDescription>
            Metadata (EXIF, GPS, device) was removed when the file was received.
          </DialogDescription>
        </DialogHeader>
        {m && src ? (
          m.kind === "video" ? (
            <video
              src={src}
              controls
              className="max-h-[70vh] w-full rounded-md bg-black"
            />
          ) : (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={src}
              alt=""
              className="max-h-[70vh] w-full rounded-md object-contain"
            />
          )
        ) : (
          <div className="flex h-40 items-center justify-center">
            <Loader2 className="animate-spin" />
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Checks({ r }: { r: GroundReport }) {
  const c = r.checks;
  const items: { ok: boolean; text: string }[] = [];
  if (c.file_gps_distance_m != null)
    items.push({
      ok: c.file_gps_distance_m < 500,
      text: `Photo GPS ${c.file_gps_distance_m < 1000 ? `${c.file_gps_distance_m} m` : `${(c.file_gps_distance_m / 1000).toFixed(1)} km`} from the pin`,
    });
  if (c.file_time_diff_h != null)
    items.push({
      ok: c.file_time_diff_h <= 6,
      text: `Photo taken ${c.file_time_diff_h} h from the reported time`,
    });
  if (c.duplicate_of?.length)
    items.push({
      ok: false,
      text: `Same or near-identical file as report #${c.duplicate_of.join(", #")}`,
    });
  if (r.location_source === "gps" && r.accuracy_m != null)
    items.push({
      ok: r.accuracy_m <= 50,
      text: `Phone GPS ±${Math.round(r.accuracy_m)} m`,
    });
  if (!items.length) return null;
  return (
    <ul className="space-y-0.5 text-[11px]">
      {items.map((i) => (
        <li
          key={i.text}
          className={cn(
            "flex items-center gap-1",
            i.ok ? "text-emerald-700" : "text-amber-700",
          )}
        >
          {i.ok ? <Check className="size-3" /> : <X className="size-3" />}{" "}
          {i.text}
        </li>
      ))}
    </ul>
  );
}

function ReportCard({
  r,
  reviewer,
  onOpen,
}: {
  r: GroundReport;
  reviewer: string;
  onOpen: (m: GroundReport["media"][number]) => void;
}) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const done = () => qc.invalidateQueries({ queryKey: ["reports"] });
  const review = useMutation({
    mutationFn: (status: ReportStatus) =>
      crowdApi.review(r.id, { status, reviewed_by: reviewer || undefined }),
    onSuccess: done,
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: () => crowdApi.remove(r.id),
    onSuccess: () => {
      setConfirm(false);
      toast.success(`Report #${r.id} and its files deleted`);
      done();
    },
    onError: (e) => toast.error(e.message),
  });
  const ag = r.match ? AGREEMENT[r.match.agreement] : null;
  const wet = r.water !== "none";

  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-lg border p-3 text-xs",
        r.status === "rejected" && "opacity-60",
      )}
    >
      <div className="flex items-start gap-2">
        <div
          className={cn(
            "flex size-9 shrink-0 items-center justify-center rounded-md text-[10px] font-semibold",
            wet
              ? "bg-blue-100 text-blue-900"
              : "bg-emerald-100 text-emerald-900",
          )}
          title={WATER_LABEL[r.water].hint}
        >
          {wet ? WATER_LABEL[r.water].hint.replace("≈ ", "") || "wet" : "dry"}
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-sm font-semibold">
              #{r.id} · {WATER_LABEL[r.water].en}
            </span>
            <Badge
              variant={r.status === "verified" ? "default" : "outline"}
              className="text-[10px]"
            >
              {r.status}
              {r.reviewed_by ? ` · ${r.reviewed_by}` : ""}
            </Badge>
            {r.source === "wikimedia" && (
              <Badge variant="secondary" className="text-[10px]">
                Wikimedia Commons
              </Badge>
            )}
            {r.training_ok && (
              <Badge
                variant="secondary"
                className="text-[10px]"
                title="May be used as a training label"
              >
                training ok
              </Badge>
            )}
          </div>
          <div className="mt-0.5 flex flex-wrap gap-x-3 text-muted-foreground">
            <span className="flex items-center gap-1">
              <Clock className="size-3" />
              {ictDate(r.observed_at)} ICT
            </span>
            <span className="flex items-center gap-1">
              <MapPin className="size-3" />
              {r.district ?? "–"} · {r.lat.toFixed(4)}, {r.lon.toFixed(4)}
            </span>
          </div>
        </div>
      </div>

      {r.media.length > 0 && (
        <div className="flex gap-1.5 overflow-x-auto">
          {r.media.map((m) => (
            <Thumb key={m.id} m={m} onOpen={() => onOpen(m)} />
          ))}
        </div>
      )}
      {r.description && <p className="leading-relaxed">{r.description}</p>}
      {r.source === "wikimedia" && (
        <p className="text-[11px] text-muted-foreground">
          {r.author ?? "Unknown author"} · {r.licence}{" "}
          {r.source_url && (
            <a
              href={r.source_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 underline"
            >
              source <ExternalLink className="size-3" />
            </a>
          )}
        </p>
      )}
      <Checks r={r} />
      <div className="flex items-center gap-1.5 rounded-md bg-muted/50 px-2 py-1.5 text-[11px]">
        <Satellite className="size-3.5 shrink-0 text-muted-foreground" />
        {ag && r.match ? (
          <>
            <span
              className="size-2.5 shrink-0 rounded-full"
              style={{ background: ag.color }}
            />
            <span>
              <b>{ag.label}</b> · run #{r.match.run_id},{" "}
              {r.match.hours_from_pass > 0 ? "+" : ""}
              {r.match.hours_from_pass.toFixed(0)} h from the pass
              {r.match.probability != null &&
                ` · water probability ${r.match.probability}%`}
            </span>
          </>
        ) : (
          <span className="text-muted-foreground">
            No satellite pass within the comparison window yet.
          </span>
        )}
      </div>
      <div className="mt-auto flex flex-wrap justify-end gap-1">
        <Button
          size="xs"
          variant="ghost"
          title="Copy coordinates"
          onClick={() => {
            navigator.clipboard.writeText(`${r.lat}, ${r.lon}`);
            toast.success("Coordinates copied");
          }}
        >
          <Copy />
        </Button>
        <Button
          size="xs"
          variant="ghost"
          className="text-destructive"
          onClick={() => setConfirm(true)}
          title="Delete report and files"
        >
          <Trash2 />
        </Button>
        {r.status !== "pending" && (
          <Button
            size="xs"
            variant="outline"
            onClick={() => review.mutate("pending")}
          >
            <Undo2 /> Back to pending
          </Button>
        )}
        {r.status !== "rejected" && (
          <Button
            size="xs"
            variant="outline"
            onClick={() => review.mutate("rejected")}
            disabled={!reviewer}
          >
            <X /> Reject
          </Button>
        )}
        {r.status !== "verified" && (
          <Button
            size="xs"
            onClick={() => review.mutate("verified")}
            disabled={!reviewer}
          >
            <Check /> Verify
          </Button>
        )}
      </div>

      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete report #{r.id}?</DialogTitle>
            <DialogDescription>
              The report, its comparison with the flood maps and its{" "}
              {r.media_count} file(s) are removed permanently. Use this for a
              deletion request or unlawful content; to keep a record, reject it
              instead.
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
              Delete permanently
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function ModerationPage() {
  const qc = useQueryClient();
  const [aoi, setAoi] = useState<string | null>(null);
  const [status, setStatus] = useState<ReportStatus | "all">("pending");
  const [reviewer, setReviewer] = useState("");
  const [key, setKey] = useState(() => moderationKey.get() ?? "");
  const [open, setOpen] = useState<GroundReport["media"][number] | null>(null);
  const aois = useQuery({ queryKey: ["aois"], queryFn: api.aois });
  const reports = useQuery({
    queryKey: ["reports", aoi, status, key],
    queryFn: () =>
      crowdApi.reports({ aoi: aoi ?? undefined, status, days: 3650 }),
    refetchInterval: 30_000,
  });
  const imp = useMutation({
    mutationFn: () => crowdApi.importCommons(aoi!),
    onSuccess: (r) => {
      toast.success(
        `Wikimedia Commons: ${r.geotagged_files} geotagged files, ${r.flood_photos} flood photos since ${r.from}, ${r.added} new`,
      );
      qc.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (e) => toast.error(e.message),
  });
  const needKey =
    reports.error instanceof ApiError && reports.error.status === 401;
  const list = reports.data ?? [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-6">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link
          href="/"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" /> Dashboard
        </Link>
        <h1 className="text-lg font-semibold">Ground reports</h1>
        <span className="text-xs text-muted-foreground">
          Verify reports before they count in the map comparison or training
          labels.
        </span>
        <Button
          size="sm"
          variant="outline"
          className="ml-auto"
          nativeButton={false}
          render={<Link href="/report" target="_blank" />}
        >
          <Megaphone /> Public report form
        </Button>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Select
          value={aoi ?? "all"}
          onValueChange={(v) => setAoi(v === "all" ? null : (v as string))}
          items={{
            all: "All areas",
            ...Object.fromEntries(
              (aois.data ?? []).map((a) => [a.slug, a.name]),
            ),
          }}
        >
          <SelectTrigger className="h-8 min-w-56 text-xs">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all" className="text-xs">
              All areas
            </SelectItem>
            {aois.data?.map((a) => (
              <SelectItem key={a.slug} value={a.slug} className="text-xs">
                {a.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <ToggleGroup
          value={[status]}
          onValueChange={(v) => v[0] && setStatus(v[0] as ReportStatus | "all")}
          size="sm"
          variant="outline"
        >
          {(["pending", "verified", "rejected", "all"] as const).map((s) => (
            <ToggleGroupItem key={s} value={s} className="text-xs capitalize">
              {s}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <Input
          placeholder="Reviewer name"
          value={reviewer}
          onChange={(e) => setReviewer(e.target.value)}
          className="h-8 w-48 text-xs"
        />
        <Button
          size="sm"
          variant="outline"
          onClick={() => imp.mutate()}
          disabled={!aoi || imp.isPending}
          title={aoi ? "" : "Pick an area first"}
        >
          {imp.isPending ? <Loader2 className="animate-spin" /> : <Search />}{" "}
          Find open photos (Wikimedia Commons)
        </Button>
      </div>

      {needKey && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
          <KeyRound className="size-4" /> This server requires a moderation key.
          <Input
            type="password"
            className="h-8 w-56"
            value={key}
            onChange={(e) => setKey(e.target.value)}
          />
          <Button
            size="sm"
            onClick={() => {
              moderationKey.set(key);
              reports.refetch();
            }}
          >
            Use key
          </Button>
        </div>
      )}

      {!needKey && !reviewer && list.some((r) => r.status === "pending") && (
        <p className="mb-3 text-xs text-muted-foreground">
          Enter a reviewer name to verify or reject.
        </p>
      )}

      {reports.isLoading ? (
        <div className="flex justify-center py-10">
          <Loader2 className="animate-spin" />
        </div>
      ) : list.length === 0 ? (
        <div className="rounded-lg border border-dashed p-10 text-center text-sm text-muted-foreground">
          No {status === "all" ? "" : status} reports
          {aoi ? " in this area" : ""}. Share the public form (
          <code>/report</code>) with volunteers, village heads or officers in
          the field.
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {list.map((r) => (
            <ReportCard key={r.id} r={r} reviewer={reviewer} onOpen={setOpen} />
          ))}
        </div>
      )}
      <MediaViewer m={open} onClose={() => setOpen(null)} />
    </div>
  );
}
