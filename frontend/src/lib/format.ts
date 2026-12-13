import type { RiskClass } from "./api";

export const nf = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
export const nf1 = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 1,
  minimumFractionDigits: 1,
});
export const pct = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 0,
});

/** Round people counts so estimates do not look more precise than they are. */
export function approx(n: number | null | undefined): string {
  const v = Number(n ?? 0);
  if (v >= 10000) return nf.format(Math.round(v / 100) * 100);
  if (v >= 1000) return nf.format(Math.round(v / 10) * 10);
  return nf.format(Math.round(v));
}

export function compact(n: number | null | undefined): string {
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(Number(n ?? 0));
}

const ICT = "Asia/Bangkok";
export function ictDate(
  iso: string | null | undefined,
  withTime = true,
): string {
  if (!iso) return "-";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: ICT,
    day: "2-digit",
    month: "short",
    year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}),
  }).format(new Date(iso));
}

export function hoursAgo(iso: string | null | undefined): string {
  if (!iso) return "-";
  const h = (Date.now() - new Date(iso).getTime()) / 3.6e6;
  if (h < 1) return `${Math.round(h * 60)} min ago`;
  if (h < 48) return `${Math.round(h)} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

// Risk ramp: sequential, colour-blind-safe (yellow -> red), used by map + tables.
export const RISK_COLORS: Record<RiskClass, string> = {
  very_low: "#fef3c7",
  low: "#fcd34d",
  medium: "#f59e0b",
  high: "#ea580c",
  very_high: "#b91c1c",
};

export const RISK_LABEL: Record<RiskClass, string> = {
  very_low: "Very low",
  low: "Low",
  medium: "Medium",
  high: "High",
  very_high: "Very high",
};

export const LEVEL_STYLE = {
  emergency: "bg-red-700 text-white",
  warning: "bg-orange-500 text-white",
  watch: "bg-amber-200 text-amber-950",
} as const;

// Flood outlook levels (forecast). Always shown with the level name, never colour alone.
export const OUTLOOK_STYLE = {
  normal:
    "bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200",
  watch: "bg-amber-200 text-amber-950",
  warning: "bg-orange-500 text-white",
  severe: "bg-red-700 text-white",
} as const;

export const OUTLOOK_LABEL = {
  normal: "Normal",
  watch: "Watch",
  warning: "Warning",
  severe: "Severe",
} as const;

// Monitoring runs get generated names ("NRT 2026-11-24 sentinel-1c", "Back-fill ...", "Manual check ...");
// older event runs carried the pass in the name ("<event> · 2022-10-05 SENTINEL-1A").
const GENERATED_NAME = /^(NRT|Back-fill|Manual check)\b/i;

/** The flood event a run belongs to, or null for a routine monitoring pass. */
export function eventTitle(name: string | null | undefined): string | null {
  if (!name || GENERATED_NAME.test(name)) return null;
  return name.replace(/\s*·\s*\d{4}-\d{2}-\d{2}.*$/, "").trim() || null;
}

/** "sentinel-1d" / "SENTINEL-1A" -> "Sentinel-1D". */
export function satName(platform: string | null | undefined): string {
  if (!platform) return "";
  return platform.replace(/^sentinel-(\w+)$/i, (_, s: string) => `Sentinel-${s.toUpperCase()}`);
}
