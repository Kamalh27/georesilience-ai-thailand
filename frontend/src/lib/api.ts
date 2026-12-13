import type { Polygon } from "geojson";
import { officerFetch } from "./officer";

// Typed client for the FastAPI backend (proxied through Next.js rewrites at /api).

export type Aoi = {
  id: number;
  slug: string;
  name: string;
  name_th: string | null;
  description: string | null;
  active: boolean;
  geometry: Polygon;
  bbox: [number, number, number, number];
  latest_scene: string | null;
  runs: number;
  area_km2: number;
  monitor_start: string | null;
  monitor_end: string | null;
  auto_alerts: boolean;
  user_defined: boolean;
  setup_status: "pending" | "loading" | "ready" | "failed";
  setup_message: string | null;
  setup_progress: number;
  backfilled_at: string | null;
  last_polled_at: string | null;
  created_at: string;
  monitor_state: MonitorState;
  succeeded: number;
  queued: number;
  running: number;
  failed: number;
  backfill_total: number;
  backfill_open: number;
  last_run_id: number | null;
  last_acquired: string | null;
  draft_alerts: number;
  outlook_level: OutlookLevel | null;
  outlook_at: string | null;
};

export type MonitorState =
  | "pending"
  | "loading"
  | "failed"
  | "paused"
  | "ended"
  | "scheduled"
  | "backfilling"
  | "monitoring";

export type BBox = [number, number, number, number];

export type MonitorWindow = {
  bbox: BBox;
  monitor_start: string;
  monitor_end: string | null;
};

export type AreaPreview = {
  area_km2: number;
  provinces: string[];
  overlaps: string[];
  passes: {
    date: string;
    time: string;
    platform: string;
    relative_orbit: number;
    orbit_state: string;
    collections: string[];
    coverage: number;
  }[];
  backfill_passes: number;
  minutes_per_run: number;
  backfill_minutes: number;
  ongoing: boolean;
  stac_error: string | null;
};

export type WorkerStatus = {
  online: boolean;
  workers: {
    id: string;
    state: string;
    detail: string | null;
    started_at: string;
    heartbeat: string;
    alive: boolean;
  }[];
  queue: { queued: number; running: number; failed_24h: number };
  poll_minutes: number;
};

export type ImpactSummary = {
  flooded_km2: number;
  buildings_affected: number;
  buildings_total: number;
  population_affected: number;
  population_total: number;
  roads_flooded_km: number;
  health_affected: number;
  education_affected: number;
  districts: number;
  urban_possible?: { km2: number; buildings: number; population: number };
};

export type Xai = {
  candidate_km2: number;
  flood_km2: number;
  high_km2: number;
  rejected_by_physics_km2: number;
  urban_possible_km2?: number;
  builtup_km2?: number;
  mean_delta_db_urban?: number;
  rejected_by_slope_km2: number;
  rejected_by_delta_km2: number;
  permanent_water_km2: number;
  pre_existing_water_km2: number;
  mean_prob_flood: number;
  mean_delta_db_flood: number;
  physics_agreement: number;
  valid_coverage: number;
  thresholds: {
    prob: number;
    delta_db: number;
    slope_deg: number;
    permanent_water_occurrence: number;
    urban_delta_db?: number;
    urban_increase_share?: number;
  };
};

export type Processing = {
  post: {
    collection: string;
    platform: string;
    acquired: string;
    orbit: string;
    relative_orbit: number;
    coverage: number;
  };
  baseline: { n: number; dates: string[] };
  grid: { crs: string; res_m: number; width: number; height: number };
  coregistration?: {
    shift_px: [number, number];
    bias_db: number[];
    corr_before?: number;
    corr_after?: number;
  } | null;
  head_metrics?: Metric | null;
};

export type Metric = {
  iou: number;
  f1: number;
  precision: number;
  recall: number;
  accuracy: number;
};

export type Run = {
  id: number;
  event_name: string | null;
  trigger: "manual" | "nrt" | "backfill" | "event";
  post_date: string | null;
  post_scene_id: string | null;
  pre_scene_ids: string[] | null;
  acquired_at: string | null;
  model: string | null;
  status: "queued" | "running" | "succeeded" | "failed";
  progress: number;
  message: string | null;
  metrics: {
    impact?: ImpactSummary;
    risk?: {
      cells: number;
      cells_high_or_above: number;
      population_high_or_above: number;
      hex_edge_m: number;
      weights?: { hazard: number; exposure: number; vulnerability: number };
    };
    xai?: Xai;
    processing?: Processing;
    timing?: { processing_s: number; hours_since_acquisition: number };
  };
  bbox: [number, number, number, number] | null;
  products: {
    corners?: [number, number][];
    layers?: Record<"sar_post" | "sar_pre" | "probability" | "change", string>;
    rasters?: Record<string, string>;
  };
  is_demo: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  aoi_slug: string;
  aoi_name: string;
  aoi_name_th: string | null;
  platform: string | null;
  collection: string | null;
  orbit_state: string | null;
  relative_orbit: number | null;
};

export type RiskClass = "very_low" | "low" | "medium" | "high" | "very_high";

export type DistrictImpact = {
  admin_id: number;
  name: string;
  name_th: string | null;
  province: string | null;
  area_km2: number;
  flooded_km2: number;
  flooded_frac: number;
  buildings_total: number;
  buildings_affected: number;
  population_total: number;
  population_affected: number;
  roads_total_km: number;
  roads_flooded_km: number;
  health_total: number;
  health_affected: number;
  education_affected: number;
  hazard: number | null;
  exposure: number | null;
  vulnerability: number | null;
  risk: number | null;
  risk_class: RiskClass | null;
  rank: number | null;
};

export type Impact = {
  summary: Partial<ImpactSummary>;
  risk: Run["metrics"]["risk"];
  districts: DistrictImpact[];
};

export type Alert = {
  id: number;
  run_id: number;
  admin_id: number | null;
  level: "watch" | "warning" | "emergency";
  lang: "th" | "en";
  title: string;
  body: string;
  status: "draft" | "approved" | "rejected";
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  district: string | null;
  district_th: string | null;
};

export type OutlookLevel = "normal" | "watch" | "warning" | "severe";

export type RainWindow = {
  forecast: number | null;
  forecast_start: string | null;
  forecast_end: string | null;
  reference: number | null;
  reference_end: string | null;
  ratio: number | null;
  p_exceed: number | null;
  members: number;
};

export type FlowSummary = {
  cell: { lat: number; lon: number };
  now: number;
  peak: number;
  peak_date: string;
  peak_max: number | null;
  reference: number | null;
  reference_date: string | null;
  reference_kind: "past flood" | "5-year high";
  ratio: number | null;
};

export type Outlook = {
  id: number;
  issued_at: string;
  level: OutlookLevel;
  summary: {
    model: string;
    issued_at: string;
    today: string;
    points: number;
    rain: {
      windows: Record<"1" | "3" | "7", RainWindow>;
      max_day_mm: number;
      max_day_date: string | null;
      past_7d_mm: number;
    };
    flow: FlowSummary | null;
    level: OutlookLevel;
    computed_level?: OutlookLevel;
    why: string[];
    governing: { kind: "rain" | "flow"; window?: number; ratio: number | null };
    next_pass: string | null;
  };
  daily: {
    date: string;
    mm: number | null;
    forecast: boolean;
    p90: number | null;
  }[];
  discharge:
    | (FlowSummary & {
        daily: {
          date: string;
          q: number | null;
          q_max: number | null;
          forecast: boolean;
        }[];
      })
    | null;
  reference: {
    run_id: number;
    event_name: string | null;
    date: string;
    flooded_km2: number | null;
    population_affected: number | null;
    buildings_affected: number | null;
    districts: string[];
    districts_th: string[];
  } | null;
};

export type ForecastAlert = {
  id: number;
  aoi_id: number;
  outlook_id: number;
  level: Exclude<OutlookLevel, "normal">;
  lang: "th" | "en";
  title: string;
  body: string;
  status: "draft" | "approved" | "rejected";
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
};

export type OutlookResponse = {
  outlook: Outlook | null;
  alerts: ForecastAlert[];
};

export type Scene = {
  id: string;
  collection: string;
  platform: string;
  orbit_state: string;
  relative_orbit: number;
  acquired_at: string;
  discovered_at: string;
  processed: boolean;
};

export type TimelinePoint = {
  id: number;
  acquired_at: string;
  event_name: string | null;
  is_demo: boolean;
  flooded_km2: number | null;
  population_affected: number | null;
  buildings_affected: number | null;
};

export type ModelCard = Record<
  string,
  {
    encoder: string;
    head: string;
    params: number;
    patch_size: number;
    trained_on: string;
    results: Record<
      "valid" | "test" | "bolivia",
      { model: Metric; otsu_vv: Metric }
    >;
  }
>;

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(ApiError.readable(status, detail));
  }

  // FastAPI sends {"detail": "..."} or, for validation errors, {"detail": [{"msg": "..."}]}.
  static readable(status: number, body: string): string {
    try {
      const d = JSON.parse(body).detail;
      if (typeof d === "string") return d;
      if (Array.isArray(d))
        return d
          .map((x) => String(x.msg).replace(/^Value error, /, ""))
          .join("; ");
    } catch {}
    return `${status}: ${body.slice(0, 200)}`;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await officerFetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) {
    const detail = await res.text();
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  aois: () => request<Aoi[]>("/api/aois"),
  scenes: (slug: string) =>
    request<Scene[]>(`/api/aois/${slug}/scenes?limit=12`),
  runs: (aoi?: string) =>
    request<Run[]>(`/api/runs${aoi ? `?aoi=${aoi}` : ""}`),
  run: (id: number) => request<Run>(`/api/runs/${id}`),
  impact: (id: number) => request<Impact>(`/api/runs/${id}/impact`),
  timeline: (id: number) =>
    request<TimelinePoint[]>(`/api/runs/${id}/timeline`),
  alerts: (id: number) => request<Alert[]>(`/api/runs/${id}/alerts`),
  generateAlerts: (id: number) =>
    request<{ created: number }>(`/api/runs/${id}/alerts/generate`, {
      method: "POST",
    }),
  reviewAlert: (
    id: number,
    body: { status: Alert["status"]; reviewed_by?: string; body?: string },
  ) =>
    request(`/api/alerts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  queueRun: (body: { aoi: string; date?: string; event_name?: string }) =>
    request<{ id: number; status: string }>("/api/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  model: () => request<ModelCard>("/api/model"),
  workerStatus: () => request<WorkerStatus>("/api/worker/status"),
  previewArea: (body: MonitorWindow) =>
    request<AreaPreview>("/api/aois/preview", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createArea: (
    body: MonitorWindow & {
      name: string;
      name_th?: string | null;
      auto_alerts: boolean;
    },
  ) =>
    request<{ id: number; slug: string; setup_status: string }>("/api/aois", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateArea: (
    slug: string,
    body: {
      active?: boolean;
      monitor_end?: string | null;
      auto_alerts?: boolean;
      retry_setup?: boolean;
    },
  ) =>
    request(`/api/aois/${slug}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteArea: (slug: string) =>
    request<void>(`/api/aois/${slug}`, { method: "DELETE" }),
  outlook: (slug: string) =>
    request<OutlookResponse>(`/api/aois/${slug}/outlook`),
  refreshOutlook: (slug: string) =>
    request<OutlookResponse>(`/api/aois/${slug}/outlook/refresh`, {
      method: "POST",
    }),
  reviewForecastAlert: (
    id: number,
    body: { status: ForecastAlert["status"]; reviewed_by?: string },
  ) =>
    request<ForecastAlert>(`/api/forecast-alerts/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
};

export const layerUrl = {
  flood: (id: number) => `/api/runs/${id}/flood.geojson`,
  riskDistricts: (id: number) => `/api/runs/${id}/risk/districts.geojson`,
  riskCells: (id: number) => `/api/runs/${id}/risk/cells.geojson`,
  facilities: (id: number) => `/api/runs/${id}/facilities.geojson`,
  product: (rel: string) => `/products/${rel}`,
};
