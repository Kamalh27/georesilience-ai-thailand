"use client";

import { useEffect, useState } from "react";

import { ApiError } from "@/lib/api";

// Ground reports: flood observations from people and open sources (backend/app/routers/reports.py).

export type Water =
  "none" | "ankle" | "knee" | "waist" | "chest" | "above_head" | "unknown";
export type Agreement =
  "hit" | "urban" | "miss" | "false_alarm" | "correct_dry" | "no_data";
export type ReportStatus = "pending" | "verified" | "rejected";

export type GroundReport = {
  id: number;
  source: "app" | "wikimedia";
  source_url: string | null;
  author: string | null;
  licence: string;
  observed_at: string;
  submitted_at: string;
  lat: number;
  lon: number;
  accuracy_m: number | null;
  location_source: "gps" | "map" | "source";
  water: Water;
  description: string | null;
  lang: "th" | "en" | null;
  district: string | null;
  checks: {
    file_gps_distance_m?: number;
    file_time_diff_h?: number;
    media?: number;
    duplicate_of?: number[];
  };
  training_ok: boolean;
  status: ReportStatus;
  reviewed_by?: string | null;
  reviewed_at: string | null;
  review_note?: string | null;
  media: {
    id: number;
    kind: "image" | "video";
    url: string;
    thumb: string | null;
    duration_s?: number | null;
  }[];
  media_count: number;
  match: {
    run_id: number;
    agreement: Agreement;
    hours_from_pass: number;
    flood_class: number | null;
    probability: number | null;
  } | null;
};

export type GroundTruth = Record<
  "verified" | "pending",
  Record<Agreement, number>
> & {
  detected_share: number | null;
  detected_share_open_water: number | null;
  false_alarm_share: number | null;
  window_hours: number;
};

export const WATER: Water[] = [
  "none",
  "ankle",
  "knee",
  "waist",
  "chest",
  "above_head",
];

export const WATER_LABEL: Record<
  Water,
  { en: string; th: string; hint: string }
> = {
  none: { en: "No flooding here", th: "ไม่มีน้ำท่วม", hint: "dry" },
  ankle: { en: "Ankle", th: "ข้อเท้า", hint: "< 20 cm" },
  knee: { en: "Knee", th: "เข่า", hint: "≈ 50 cm" },
  waist: { en: "Waist", th: "เอว", hint: "≈ 1 m" },
  chest: { en: "Chest", th: "อก", hint: "≈ 1.3 m" },
  above_head: { en: "Above head", th: "เหนือศีรษะ", hint: "> 1.8 m" },
  unknown: { en: "Depth not stated", th: "ไม่ระบุ", hint: "" },
};

// Map/legend colours. Always shown with the label text, never colour alone.
export const AGREEMENT: Record<
  Agreement,
  { label: string; color: string; note: string }
> = {
  hit: {
    label: "Map agrees (flooded)",
    color: "#16a34a",
    note: "reported water, mapped as flood",
  },
  urban: {
    label: "Urban signal only",
    color: "#a855f7",
    note: "reported water, mapped as possible urban flooding",
  },
  miss: {
    label: "Map missed it",
    color: "#dc2626",
    note: "reported water, map shows dry",
  },
  false_alarm: {
    label: "Map says flooded, reported dry",
    color: "#f59e0b",
    note: "reported dry, mapped as flood",
  },
  correct_dry: {
    label: "Map agrees (dry)",
    color: "#64748b",
    note: "reported dry, map shows dry",
  },
  no_data: {
    label: "Not covered by the pass",
    color: "#cbd5e1",
    note: "outside the radar image or masked",
  },
};

const KEY = "moderationKey";
export const moderationKey = {
  get: () =>
    typeof window === "undefined" ? null : sessionStorage.getItem(KEY),
  set: (v: string) =>
    v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY),
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const key = moderationKey.get();
  const res = await fetch(path, {
    ...init,
    headers: { ...(key ? { "X-Moderation-Key": key } : {}), ...init?.headers },
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const crowdApi = {
  reports: (p: {
    aoi?: string;
    status?: ReportStatus | "all";
    run?: number;
    prefer_run?: number;
    days?: number;
  }) => {
    const q = new URLSearchParams();
    Object.entries(p).forEach(([k, v]) => v != null && q.set(k, String(v)));
    return call<GroundReport[]>(`/api/reports?${q}`);
  },
  submit: (form: FormData) =>
    call<{
      id: number;
      status: string;
      district: string;
      checks: GroundReport["checks"];
    }>("/api/reports", { method: "POST", body: form }),
  review: (
    id: number,
    body: {
      status: ReportStatus;
      reviewed_by?: string;
      review_note?: string;
      water?: Water;
    },
  ) =>
    call<GroundReport>(`/api/reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
    }),
  remove: (id: number) =>
    call<void>(`/api/reports/${id}`, { method: "DELETE" }),
  importCommons: (slug: string) =>
    call<{
      area: string;
      from: string;
      geotagged_files: number;
      flood_photos: number;
      added: number;
    }>(`/api/aois/${slug}/reports/import-commons`, { method: "POST" }),
  groundTruth: (runId: number) =>
    call<GroundTruth>(`/api/runs/${runId}/ground-truth`),
};

/** Our own media URLs need the moderation key (as a header) until a report is verified: fetch as a blob. */
export function useMediaSrc(
  url: string | null | undefined,
): string | undefined {
  const own = !!url && url.startsWith("/api/reports/media/");
  const key = moderationKey.get();
  const [blob, setBlob] = useState<string>();
  useEffect(() => {
    if (!own || !key || !url) return;
    let revoked = false;
    let obj: string | undefined;
    fetch(url, { headers: { "X-Moderation-Key": key } })
      .then((r) => (r.ok ? r.blob() : Promise.reject()))
      .then((b) => {
        if (revoked) return;
        obj = URL.createObjectURL(b);
        setBlob(obj);
      })
      .catch(() => {});
    return () => {
      revoked = true;
      if (obj) URL.revokeObjectURL(obj);
    };
  }, [url, own, key]);
  if (!url) return undefined;
  return own && key ? blob : url;
}
