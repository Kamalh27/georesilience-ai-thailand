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
| Database | PostgreSQL + PostGIS 3.6 (vector + raster), also the job queue |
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

Prerequisites: PostgreSQL 15+ with PostGIS, GDAL (`raster2pgsql`), Python 3.11–3.13, `uv`, Node 20+ and `pnpm`.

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
.venv/bin/python -m floodml.worker            # polls every hour and processes the queue

# 5. API (http://localhost:8000/docs)
cd ../backend && uv venv --python 3.13 .venv && uv pip install --python .venv -r requirements.txt && .venv/bin/uvicorn app.main:app --port 8000

# 6. Web (http://localhost:3000)
cd ../frontend && pnpm install && pnpm dev
```

Docker: `docker compose up -d` brings up PostGIS, the API, the worker and the web app (see `docker-compose.yml`).
After the first start, run `docker compose run --rm worker python scripts/load_context.py all` to load the reference data.

## Repository layout

```
backend/   FastAPI app (app/), PostGIS schema + analytics functions (sql/)
ml/        floodml package: sardata (STAC, RTC, GRD), embed (OlmoEarth), model (EmbUNet), pipeline, worker
           scripts/: Sen1Floods11 download, embedding, training, reference-data loading
frontend/  Next.js dashboard (map, impact, risk, alerts, evidence) + /methods page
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
