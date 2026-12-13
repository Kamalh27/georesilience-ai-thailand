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

## Population data without PostGIS raster

WorldPop is stored as vector pixels (`worldpop_px`: one 100 m square and its population per row),
written by `floodml/context.py` with rasterio. Impact and risk only need pixel squares with a value, so
PostgreSQL needs plain PostGIS, not `postgis_raster`. That extension loads GDAL inside the database and can
break after a Homebrew upgrade. Databases created before this change keep an unused `worldpop` raster
table, which you can remove with `DROP TABLE worldpop;`.

Docker: `docker compose up -d` brings up PostGIS, the API, the worker and the web app (see `docker-compose.yml`).
After the first start, run `docker compose run --rm worker python scripts/load_context.py all` to load the reference data.

## Repository layout

```
backend/   FastAPI app (app/), PostGIS schema + analytics functions (sql/)
ml/        floodml package: sardata (STAC, RTC, GRD), embed (OlmoEarth), model (EmbUNet), pipeline,
           context (exposure layers per area), worker (set-up, back-fill, polling, queue)
           scripts/: Sen1Floods11 download, embedding, training, reference-data loading
frontend/  Next.js dashboard (map, impact, risk, alerts, evidence), /monitor (areas) and /methods
data/      downloaded data, Sen1Floods11, run products (PNG overlays, COGs)
docs/      updated project plan + pitch evidence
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

## Data licences

Sentinel-1 (Copernicus, free and open) · OlmoEarth (OlmoEarth Artifact License; check it before commercial use) ·
Sen1Floods11 (CC-BY-4.0) · Copernicus DEM GLO-30 · JRC Global Surface Water · Overture Maps (ODbL / CDLA-Permissive-2.0 by theme) ·
WorldPop (CC-BY-4.0) · geoBoundaries (CC-BY-4.0).
