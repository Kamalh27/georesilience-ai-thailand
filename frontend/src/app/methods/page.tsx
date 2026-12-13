import { ArrowLeft, ArrowRight } from "lucide-react";
import Link from "next/link";

export const metadata = { title: "Methods · GeoResilience-AI Thailand" };

const STEPS = [
  {
    n: "1",
    t: "Detect new passes",
    d: "Users draw a monitoring area and a time window. A worker loads its exposure data, maps every past pass in the window, then polls the Planetary Computer STAC catalogue every hour for new Sentinel-1 passes. It takes GRD scenes within hours of acquisition and terrain-corrected RTC when published.",
  },
  {
    n: "2",
    t: "Prepare radar",
    d: "VV/VH backscatter goes onto one 10 m grid in the area's UTM zone (47N, or 48N east of 102°E). The baseline is the median of up to 6 same-orbit passes from 1–5 months before the event. A Lee filter is applied for the change test only.",
  },
  {
    n: "3",
    t: "OlmoEarth embeddings",
    d: "The frozen OlmoEarth v1.1 encoder (Ai2) turns each 4×4-pixel patch into a 128-d embedding. Tiles of 128 px overlap and are averaged, so there are no seams.",
  },
  {
    n: "4",
    t: "EmbUNet head",
    d: "A U-Net decoder, trained on Sen1Floods11 hand labels, upsamples the 40 m embeddings back to 10 m using full-resolution SAR skip connections. It outputs water probability for the post-event and baseline images.",
  },
  {
    n: "5",
    t: "Physics check",
    d: "Flood = water now AND not water in the baseline AND not permanent water (JRC). The pixel must also show a backscatter drop Δσ⁰ < −3 dB on terrain with slope < 5°. Every rejection is counted and shown.",
  },
  {
    n: "6",
    t: "Impact and risk in PostGIS",
    d: "Flood polygons are intersected with buildings, WorldPop population (area-weighted), roads and facilities, per district. A risk index R = H^0.4·E^0.4·V^0.2 on a 500 m hexagon grid ranks where to act first.",
  },
  {
    n: "7",
    t: "Reviewed alerts",
    d: "Template-based Thai and English drafts per district, holding only database numbers. An officer approves each one before it is shared.",
  },
  {
    n: "8",
    t: "Flood outlook",
    d: "Every 3 hours the ECMWF rain forecast (51-member ensemble) and GloFAS river discharge are compared with the worst flood already mapped in the area, using the same model's rain at that time. Watch, Warning and Severe levels draft reviewed forecast alerts. At Warning or above, new radar passes are checked every 15 minutes.",
  },
  {
    n: "9",
    t: "Ground reports",
    d: "People report flooding (or none) with a location, time, water level and optional photos or video; open flood photos from Wikimedia Commons can be added. An officer verifies each report. The worker then compares it with the map of every pass within ±36 h, within about 30 m. The result checks each map, and consented reports become point labels for future fine-tuning.",
  },
];

const DATA = [
  ["Copernicus Sentinel-1 (RTC / GRD)", "ESA, via Microsoft Planetary Computer", "C-band SAR, sees through cloud, 10 m"],
  ["OlmoEarth v1.1 Nano", "Allen Institute for AI (Ai2)", "Pretrained Earth-observation foundation model"],
  ["Sen1Floods11 (hand-labelled)", "Bonafilia et al. 2020, CC-BY-4.0", "446 labelled S1 chips, 11 countries"],
  ["Copernicus DEM GLO-30", "ESA / Airbus", "Slope mask (radar shadow, hills)"],
  ["JRC Global Surface Water", "EC JRC / Google", "Permanent water (occurrence ≥ 80%)"],
  ["Overture Maps 2026-11-18", "Overture Maps Foundation (incl. Google Open Buildings, OSM)", "Buildings, roads, health facilities, schools"],
  ["WorldPop 2025 constrained", "WorldPop, Univ. of Southampton, CC-BY-4.0", "100 m population counts"],
  ["geoBoundaries THA ADM1/ADM2", "geoBoundaries, CC-BY-4.0", "Province and district (amphoe) boundaries"],
  ["ECMWF IFS 0.25° + ensemble (51)", "ECMWF open data, CC-BY-4.0, via Open-Meteo", "Rain forecast, 7 days; past-event rain"],
  ["GloFAS v4", "Copernicus Emergency Management Service, via Open-Meteo", "River discharge forecast (15 days) and history"],
  ["Ground reports", "Public (CC-BY-4.0) and Wikimedia Commons (free licences)", "Validation of each map; future training labels"],
];

const LIMITS = [
  "Urban flooding is under-detected: water between buildings often raises radar backscatter (double bounce), so dense city cores such as central Hat Yai can be missed. Building counts are therefore a lower bound.",
  "The head is trained on Sen1Floods11, which is sigma0 GRD from 11 countries. It is not yet validated against Thai ground truth (e.g. GISTDA flood maps). Collecting this is the first step on the roadmap.",
  "Rice paddies that are already flooded in the baseline are not counted as new flood. Paddies flooded between baseline and event are counted.",
  "The vulnerability score is an access proxy (road cuts, distance to a dry health facility). Socio-economic vulnerability data (poverty, age, disability) is not yet included.",
  "Sentinel-1 revisits every ~6 days per orbit (S1C + S1D), so a flood peak between passes can be missed.",
  "Population is a modelled distribution (WorldPop), not a census of who is actually present during the flood.",
  "The flood outlook is a forecast, not a flood map. Global weather models under-estimate extreme rain: before the Nov 2025 Hat Yai flood, the 1-day-ahead forecast for 20 Nov was 28 mm against 174 mm estimated afterwards. In the back-test, most of the 3–5 days of notice came from rain that had already fallen. A low percentage is not an all-clear.",
  "Ground reports cluster near roads, towns and people with phones, so their agreement with the map is a check, not an unbiased accuracy measure. Open photo archives are sparse for recent events; most reports must come from people in the field.",
  "Rain is compared with the area's own past flood, so an area with no mapped flood only gets the fixed very-heavy-rain and river 5-year-high checks. GloFAS is a global model at about 5 km. Small rivers and urban drainage are not resolved, and its absolute flows can differ from gauges, so only its ratio to its own past is used.",
];

export default function MethodsPage() {
  return (
    <div className="mx-auto max-w-4xl px-6 py-10">
      <Link href="/" className="mb-6 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" /> Back to dashboard
      </Link>
      <h1 className="text-2xl font-semibold tracking-tight">How GeoResilience-AI maps floods</h1>
      <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-foreground">
        Radar sees through the monsoon clouds that hide floods from optical satellites. A foundation model turns the radar into a
        water map, a physics check confirms it, and PostGIS works out who and what is affected, ranked by risk. Officers review every
        alert before it goes out.
      </p>

      <h2 className="mt-10 mb-3 text-sm font-semibold tracking-wide text-muted-foreground uppercase">Pipeline</h2>
      <ol className="grid gap-3 sm:grid-cols-2">
        {STEPS.map((s) => (
          <li key={s.n} className="rounded-xl border p-4">
            <div className="flex items-center gap-2">
              <span className="flex size-6 items-center justify-center rounded-full bg-primary text-xs font-semibold text-primary-foreground">
                {s.n}
              </span>
              <span className="text-sm font-semibold">{s.t}</span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{s.d}</p>
          </li>
        ))}
      </ol>

      <h2 className="mt-10 mb-3 text-sm font-semibold tracking-wide text-muted-foreground uppercase">Responsible AI</h2>
      <div className="grid gap-3 text-xs leading-relaxed sm:grid-cols-3">
        <div className="rounded-xl border p-4">
          <div className="mb-1 text-sm font-semibold">Human oversight</div>
          The system supports decisions; it does not issue warnings by itself. Alerts stay drafts until a named officer approves
          them, and every result shows its satellite pass, baseline dates and model version.
        </div>
        <div className="rounded-xl border p-4">
          <div className="mb-1 text-sm font-semibold">Explainable &amp; physics-checked</div>
          Each flood pixel must agree with radar physics and terrain. The Evidence tab shows how much area the model proposed and how
          much the physics check rejected.
        </div>
        <div className="rounded-xl border p-4">
          <div className="mb-1 text-sm font-semibold">Privacy &amp; inclusion</div>
          Open, aggregate data, with no phone tracking or individual addresses. Ground reports are anonymous, files are stripped of
          location and device data, and nothing is public until an officer verifies it. Alerts are in Thai first, in plain
          language, and name older people, children, patients and people with disabilities as priorities.
        </div>
      </div>

      <h2 className="mt-10 mb-3 text-sm font-semibold tracking-wide text-muted-foreground uppercase">Known limitations</h2>
      <ul className="space-y-2 text-sm leading-relaxed text-muted-foreground">
        {LIMITS.map((l) => (
          <li key={l} className="flex gap-2">
            <ArrowRight className="mt-1 size-3.5 shrink-0 text-primary" />
            {l}
          </li>
        ))}
      </ul>

      <h2 className="mt-10 mb-3 text-sm font-semibold tracking-wide text-muted-foreground uppercase">Data &amp; models</h2>
      <div className="overflow-hidden rounded-xl border">
        <table className="w-full text-xs">
          <thead className="bg-muted/60 text-left text-muted-foreground">
            <tr>
              <th className="px-3 py-2 font-medium">Dataset / model</th>
              <th className="px-3 py-2 font-medium">Source</th>
              <th className="px-3 py-2 font-medium">Role</th>
            </tr>
          </thead>
          <tbody>
            {DATA.map(([a, b, c]) => (
              <tr key={a} className="border-t">
                <td className="px-3 py-2 font-medium">{a}</td>
                <td className="px-3 py-2 text-muted-foreground">{b}</td>
                <td className="px-3 py-2 text-muted-foreground">{c}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
