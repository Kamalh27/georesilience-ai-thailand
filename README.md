# GeoResilience-AI Thailand

Near-real-time flood mapping, impact and risk for Thailand from Sentinel-1 radar, built for the
**AI4SDGs LaunchPad @ AIT** pitch and the **UNDP–Tencent Youth AI4SDGs Impact Challenge**
(theme: disaster risk reduction / climate adaptation; SDG 11.5, 13.1).

```
Sentinel-1 (STAC) ─► OlmoEarth embeddings ─► EmbUNet head ─► change + physics gate ─► PostGIS impact & risk ─► Next.js dashboard
  GRD fast path      frozen Ai2 encoder      Sen1Floods11     Δσ⁰<-3 dB, slope<5°     buildings, people,       Thai/EN alerts,
  + RTC              (128-d / 40 m)          trained, 10 m    JRC permanent water     roads, clinics, hex      human-approved
```

| Layer | Stack |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4, shadcn/ui (Base UI), lucide-react, MapLibre GL via react-map-gl, TanStack Query, Recharts |
| API | FastAPI, psycopg 3 (async pool), PostGIS SQL, ST_AsMVT vector tiles |
| Database | PostgreSQL + PostGIS 3.6 (vector only), also the job queue |
| ML worker | PyTorch, OlmoEarth (`olmoearth-pretrain`), odc-stac, rasterio, DuckDB (Overture) |

## What changed vs. the original plan (`ait-undp-flood-geoai-plan.pdf`)

| Plan | This build | Why |
|---|---|---|
| ASEAN-5 scope, Pathum Thani demo | **Thailand-first**: Hat Yai (Songkhla), Ayutthaya–Pathum Thani, Mae Sai | Depth over breadth for the pitch; areas cover urban, riverine and flash-flood types |
| Streamlit + Folium | **Next.js + shadcn/ui + MapLibre** front end, **FastAPI + PostGIS** back end | Production-grade, multi-user, vector tiles, API for agencies |
| GEE preprocessing | **STAC (Planetary Computer)**: RTC + own **GRD fast path** (calibration + GCP geocoding) | No GEE account needed; GRD arrives days before RTC, which matters for near-real-time |
| OLMO Earth / Clay / Prithvi | **OlmoEarth v1.1 Nano** (frozen) + **EmbUNet** decoder, linear probe as ablation | Verified Sentinel-1 support; small enough for CPU/laptop GPU |
| Binary flood mask | **Water model + change detection + physics gate** with high/medium confidence | Separates flood from permanent water and already-flooded paddies |
| — | **Possible urban flooding** class (double-bounce backscatter rise in built-up areas), reported separately | Open-water mapping misses flooded city centres such as Hat Yai |
| GeoPandas / DuckDB joins | **Impact and risk computed inside PostGIS** (`compute_impact`, `compute_risk`) | One source of truth, reproducible, fast with subdivided geometries |
| — | **Risk index** H·E·V on a 500 m hex grid + district ranking | The guideline asks for risk, not only extent |
| LLM voice alerts (4 languages) | **Template Thai/English alerts, human approval required** | No hallucinated numbers; LLM rewording and TTS remain on the roadmap |
| Google Open Buildings V3 | **Overture Maps** buildings (includes Google Open Buildings + OSM + Microsoft) | Single GeoParquet source with roads and health facilities |

Measured results, case studies and limitations: [`docs/RESULTS.md`](docs/RESULTS.md). Pitch plan and guideline checklist: [`docs/PLAN.md`](docs/PLAN.md).

## Run it on Google Colab (no install)

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Kamalh27/georesilience-ai-thailand/blob/main/notebooks/GeoResilience_flood_run_colab.ipynb)

One notebook installs everything, maps the Hat Yai Nov 2025 flood and downloads the results (map, district table, metrics).
See [`notebooks/README.md`](notebooks/README.md). For the full dashboard, follow the Quick start below.

## Quick start (local, macOS / Linux)

Prerequisites: PostgreSQL 15+ with PostGIS (the raster extension is not needed), Python 3.11–3.13, `uv`, Node 20+, `pnpm` and [`just`](https://just.systems).

```bash
just setup          # Python envs, Node packages, database + schema (safe to re-run)
just load-context   # districts, AOIs, WorldPop, Overture (slow, downloads)
just train          # Sen1Floods11 + OlmoEarth embeddings + heads (skip: checkpoints are in ml/checkpoints)
just map hat-yai 2025-11-24 "Hat Yai flood, Nov 2025"
just dev            # API :8000/docs + web :3000 + monitoring worker (Ctrl-C stops all three)
just dev-lite       # API + web only: nothing is fetched or processed
just                # list all recipes (test, lint, poll, drain, rerun, runs, deck, ...)
```

The same steps by hand:

```bash
# 1. Database
createdb floodsight
for f in backend/sql/00*.sql; do psql -d floodsight -f $f; done

# 2. ML worker environment + reference data (admin, AOIs, WorldPop, Overture)
cd ml && uv venv --python 3.13 .venv && uv pip install --python .venv -r requirements.txt
.venv/bin/python scripts/load_context.py all

# 3. Train the head on frozen OlmoEarth embeddings (≈10 min on Apple MPS)
.venv/bin/python scripts/download_sen1floods11.py
.venv/bin/python scripts/embed_sen1floods11.py
.venv/bin/python scripts/train_head.py --head embunet --epochs 40
.venv/bin/python scripts/train_head.py --head linear --epochs 15   # ablation

# 4. Map a real event, or run the near-real-time worker
.venv/bin/python -m floodml.pipeline --aoi hat-yai --date 2025-11-24 --event "Hat Yai flood, Nov 2025"
.venv/bin/python -m floodml.worker            # sets up new areas, back-fills, polls hourly, processes the queue

# 5. API (http://localhost:8000/docs)
cd ../backend && uv venv --python 3.13 .venv && uv pip install --python .venv -r requirements.txt && .venv/bin/uvicorn app.main:app --port 8000

# 6. Web (http://localhost:3000)
cd ../frontend && pnpm install && pnpm dev
```

## Monitoring areas (automation)

Open **http://localhost:3000/monitor**, choose **New area**, drag a rectangle on the map (or type the
bounding box), pick a start date and an optional end date, and press **Start monitoring**. Before you
start, a preview lists the Sentinel-1 passes in the window and estimates the processing time.

The worker started by `just dev` then does everything itself:

1. **Set-up**: loads Overture buildings, roads and facilities and WorldPop population for the area
   (about 1–2 minutes for 150 km²). District boundaries already cover the whole country. DEM, JRC water and
   WorldCover are read per run.
2. **Back-fill**: maps every past pass from the start date to today, oldest first, at low priority.
3. **Monitoring**: checks for new passes every hour (`NRT_POLL_MINUTES`) until the end date and maps
   each one at top priority (GRD fast path within hours, RTC when published).
4. **Impact, risk, alerts**: every run computes impact and risk per district. The API then drafts
   Thai/English alerts for areas with *auto alerts* on. Drafts wait in the Alerts tab until an officer
   approves, edits or rejects them. Nothing is sent automatically.

Areas can be paused, resumed or deleted (user-defined areas only), and a failed set-up can be retried.
The worker reports a heartbeat, which the header shows as online or offline with the queue length.
Limits: within Thailand, 25–2,500 km², back-fill up to 365 days. The 10 m grid uses the area's own UTM
zone (47N, or 48N east of 102°E).

## Flood outlook (forecast rain and river)

Satellite maps show a flood once it has happened. The outlook looks ahead: every 3 hours
(`OUTLOOK_MINUTES`) the API compares the coming days with the worst flood already mapped in the same area.

- **Rain**: the ECMWF IFS 0.25° forecast and its 51-member ensemble, averaged over a 0.1° grid of points
  in the area. The wettest 1, 3 and 7 days in the next week are compared with the wettest 1, 3 and 7 days
  the *same model* gave around the past flood. Comparing a model with itself cancels part of its bias.
- **River**: GloFAS v4 discharge for the area's main river cell (the 0.05° cell with the highest mean flow
  over the past year, used only if it averages at least 5 m³/s). The highest flow in the next 15 days is
  compared with the peak at the past flood, or with the 5-year high if the area has no past flood.
- **Reference flood**: the area's mapped run with the most people affected (at least 100 people or 2 km²,
  demo runs excluded). Areas with no reference use only the TMD "very heavy rain" threshold (90.1 mm in a day)
  and the river's 5-year high.

| Level | Rain (share of past flood) | River (share of reference peak) | Other triggers |
|---|---|---|---|
| Watch | ≥ 50 % | ≥ 75 % | a day with ≥ 90.1 mm forecast |
| Warning | ≥ 75 % | ≥ 90 % | ≥ 20 % of ensemble members reach the past amount |
| Severe | ≥ 100 % | ≥ 100 % | ≥ 50 % of ensemble members reach the past amount |

A raised level is kept for 24 hours so it does not flicker between forecast runs. At Watch or above, the
API drafts a Thai and an English forecast alert. It states the forecast, the past flood it is compared with
(people, buildings, districts), the next expected Sentinel-1 pass, and that it is a model forecast. As with
the flood alerts, an officer must approve each draft. At Warning or Severe, the worker checks for new
Sentinel-1 passes every 15 minutes (`NRT_ALERT_POLL_MINUTES`) instead of every hour.

**Back-test** (`backend/scripts/backtest_outlook.py`): this replays forecasts as they were issued, using
Open-Meteo's previous-runs archive. For the Hat Yai flood mapped on 24 Nov 2025, with each outlook issued
the evening before, the result was:
Watch on 19 Nov, held on 20 Nov, Warning from 21 Nov, and Severe on 25 Nov. That is 3–5 days of notice
before the radar map. Two caveats apply:

- The reference used here is that same flood, so this shows how much notice there was, not tested skill.
- Most of the notice came from rain that had already fallen. The forecasts badly under-estimated the
  extreme: the forecast for 20 Nov, made one day ahead, was 28 mm; the model's own estimate after the day
  was 174 mm.

River forecasts cannot be back-tested this way, because the archive does not keep past GloFAS forecasts.
For large rivers such as the Chao Phraya (Oct 2024), local rain was unremarkable, and the river indicator
is the one that matters.

## Ground reports (crowdsourced validation)

People in the area can report flooding, or the absence of it, at **http://localhost:3000/report**. The page
is mobile first and in Thai and English, and needs no account. A report has:

- a location: tap the map or use the phone's GPS;
- a time;
- a water level, shown as pictures (dry, ankle, knee, waist, chest, above head);
- optional text;
- up to 4 photos or videos of at most 60 seconds.

Open, geotagged flood photos from **Wikimedia Commons** can be added per area from the moderation page,
using only free licences (CC0, CC BY, CC BY-SA, public domain). The author, licence and a link are kept,
and the files are linked to rather than copied. Commons is sparse: the Hat Yai and Ayutthaya areas had no
flood photos from the monitoring windows, and Ayutthaya's only ones are from 2011.

Social-media posts are not collected, because platform terms forbid scraping and the posts are personal
data. GISTDA's daily flood extent is open data behind an API key and is the best next source of
authoritative Thai validation.

**Moderation** (**/reports**): an officer verifies or rejects each report before it counts. Automatic
checks help with this:

- the photo's own GPS position and time compared with the report;
- exact and near-identical re-uploads, found with a SHA-256 hash and a perceptual hash;
- the phone's GPS accuracy.

None of these checks rejects a report on its own.

**Comparison with the maps**: the worker compares every report with each successful pass within ±36 hours
(`CROWD_MATCH_HOURS`). It reads the flood map within about 30 m of the report (3 × 3 pixels) and records
one of these outcomes:

| Outcome | Report | Map |
|---|---|---|
| map agrees | flooded | flood |
| urban signal | flooded | possible urban flooding |
| map missed it | flooded | dry |
| map says flooded | dry | flood |
| agrees dry | dry | dry |
| not covered | any | outside the radar image |

The Evidence tab shows the result per pass, and the map's *Ground reports* layer colours each report by
it. Reports cluster where people are, so this is a check of the map, not an unbiased accuracy figure.

**Training labels**: `ml/scripts/export_crowd_labels.py` writes verified reports whose reporter opted in
(or whose open licence allows it) as point labels: 1 for water, 0 for dry. Each label has its run and its
pixel row and column on that run's 10 m grid, so SAR and embeddings can be re-extracted for sparse-label
fine-tuning of the head. That needs a few hundred labels across several events; until then the labels are
for validation.

**Privacy (PDPA)**:

- Reporters are anonymous: no name, phone or account.
- The client address is used only for an in-memory rate limit of 10 reports per hour.
- Every file is re-encoded or re-muxed so that no EXIF, GPS or device metadata survives.
- Text and files stay visible to moderators only until a report is verified.
- Training use is a separate opt-in that is never pre-ticked.
- A moderator can delete a report and its files on request.

Files are stored in `data/crowd/`, which is not in git.

Set `MODERATION_KEY` to turn it into an officer key. Every write then needs it in the
`X-Moderation-Key` header, except the public report form: creating or pausing areas, mapping a
pass, approving alerts, refreshing the outlook and reviewing reports. The web app asks for the
key on the first refused action and keeps it for that browser tab only. This is a stop-gap: a
public deployment needs real accounts for officers.

## Population data without PostGIS raster

WorldPop is stored as vector pixels (`worldpop_px`: one 100 m square and its population per row),
written by `floodml/context.py` with rasterio. Impact and risk only need pixel squares with a value, so
PostgreSQL needs plain PostGIS, not `postgis_raster`. That extension loads GDAL inside the database and can
break after a Homebrew upgrade. Databases created before this change keep an unused `worldpop` raster
table, which you can remove with `DROP TABLE worldpop;`.

## Past flood events

`ml/scripts/precompute_events.py` maps 12 major floods from October 2022 to September 2026. It covers:
- Ubon Ratchathani (2022)
- Chao Phraya (2022, 2024, 2025, 2026)
- the Deep South (2023, 2024)
- Nan, Mae Sai and Chiang Mai (2024)
- Hat Yai (2025)
- Bangkok (2026)

The script creates the five areas that are missing, then queues one run per Sentinel-1 pass in each
event's window. Event runs never draft alerts, and event areas are not polled for new passes. Each
area's worst mapped event becomes the reference for its flood outlook.

```bash
cd ml && .venv/bin/python scripts/precompute_events.py --dry-run   # list the passes (44)
cd ml && .venv/bin/python scripts/precompute_events.py             # queue them; the worker maps them
```

## Deploy (one server, Docker)

`deploy/compose.yaml` runs four containers: PostGIS, the API, the worker (OlmoEarth on CPU, no GPU
needed) and the web app. Only the web app is published, on `WEB_BIND:WEB_PORT`; it proxies `/api` and
`/products` to the API.

`deploy/deploy.sh <ssh-host>` copies the code to `~/apps/georesilience`, builds the images on the server
and starts the stack. On the first deploy it creates `deploy/.env` there, with secrets generated on the
server.

Add `--data` to replace the server's database and map products with this machine's. The usual way is to
map past events where there is a GPU or Apple silicon, then ship the results.

```bash
deploy/deploy.sh myserver --data
```

## Repository layout

```
backend/   FastAPI app (app/), PostGIS schema + analytics functions (sql/)
ml/        floodml package: sardata (STAC, RTC, GRD), embed (OlmoEarth), model (EmbUNet), pipeline,
           context (exposure layers per area), worker (set-up, back-fill, polling, queue)
           scripts/: Sen1Floods11 download, embedding, training, reference-data loading
frontend/  Next.js dashboard (map, impact, risk, alerts, evidence), /monitor (areas) and /methods
data/      downloaded data, Sen1Floods11, run products (PNG overlays, COGs)
docs/      updated project plan + pitch evidence
notebooks/ Google Colab notebook: one-click flood run with downloadable results
```

## Key API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/aois` | Monitored areas + latest Sentinel-1 pass |
| GET | `/api/runs?aoi=` | Flood-mapping runs (one per satellite pass) |
| POST | `/api/runs` | Queue a run (`{aoi, date?}`); the worker picks it up |
| POST | `/api/aois/preview` | Area, provinces and Sentinel-1 passes for a bbox + window |
| POST | `/api/aois` | Start monitoring (`{name, bbox, monitor_start, monitor_end?, auto_alerts}`) |
| PATCH / DELETE | `/api/aois/{slug}` | Pause / resume, end date, auto alerts, retry set-up / delete |
| GET | `/api/worker/status` | Worker heartbeat and queue |
| GET | `/api/runs/{id}/impact` | Totals + per-district impact and risk |
| GET | `/api/runs/{id}/flood.geojson` | Flood polygons with confidence, probability, Δσ⁰ |
| GET | `/api/runs/{id}/risk/cells.geojson` | 500 m hexagon risk grid |
| GET | `/api/tiles/buildings/{z}/{x}/{y}.pbf?run=` | Building footprints as MVT with an `affected` flag |
| POST | `/api/runs/{id}/alerts/generate` | Thai/English draft alerts |
| PATCH | `/api/alerts/{id}` | Approve / reject (human-in-the-loop) |
| GET | `/api/aois/{slug}/outlook` | Latest flood outlook (rain + river vs past flood) and forecast alerts |
| POST | `/api/aois/{slug}/outlook/refresh` | Recompute the outlook now |
| PATCH | `/api/forecast-alerts/{id}` | Approve / reject a forecast alert |
| POST | `/api/reports` | Submit a ground report (multipart: location, time, water level, files) |
| GET | `/api/reports?aoi=&status=&prefer_run=` | Ground reports with their comparison to a pass |
| PATCH / DELETE | `/api/reports/{id}` | Verify / reject / delete (moderation) |
| POST | `/api/aois/{slug}/reports/import-commons` | Add open flood photos from Wikimedia Commons |
| GET | `/api/runs/{id}/ground-truth` | How a pass's map agrees with verified reports |

## Data licences

Sentinel-1 (Copernicus, free and open) · OlmoEarth (OlmoEarth Artifact License; check it before commercial use) ·
Sen1Floods11 (CC-BY-4.0) · Copernicus DEM GLO-30 · JRC Global Surface Water · Overture Maps (ODbL / CDLA-Permissive-2.0 by theme) ·
WorldPop (CC-BY-4.0) · geoBoundaries (CC-BY-4.0) · Weather and river forecasts via [Open-Meteo](https://open-meteo.com)
(CC-BY-4.0; free API for non-commercial use): ECMWF IFS open data (CC-BY-4.0) and GloFAS v4 (Copernicus Emergency
Management Service) · Ground reports: submitted under CC-BY-4.0 by reporters; Wikimedia Commons photos under each
file's own free licence, with attribution.
