# GeoResilience-AI Thailand task runner (https://just.systems)
#   just          list recipes
#   just dev      start the API, the web app and the monitoring worker (Ctrl-C stops all)

set dotenv-load
set shell := ["bash", "-cu"]

db       := env("FLOODSIGHT_DB", "floodsight")
api_port := env("API_PORT", "8000")
web_port := env("WEB_PORT", "3000")

# List recipes
default:
    @just --list --unsorted

# ------------------------------------------------------------------ run

# Start the API, the web app and the monitoring worker (Ctrl-C stops all three)
dev: _db-up (_port-free api_port) (_port-free web_port)
    #!/usr/bin/env bash
    set -uo pipefail
    set -m   # each service in its own process group, so cleanup stops everything it started
    cleanup() { trap - EXIT INT TERM; for p in $(jobs -p); do kill -TERM -- "-$p" 2>/dev/null; done; wait 2>/dev/null; }
    trap cleanup EXIT INT TERM
    echo "API      http://localhost:{{api_port}}/docs"
    echo "Web      http://localhost:{{web_port}}"
    echo "Monitor  http://localhost:{{web_port}}/monitor"
    just api    </dev/null 2>&1 | awk '{ print "\033[36m[api]\033[0m " $0; fflush() }' &
    just web    </dev/null 2>&1 | awk '{ print "\033[35m[web]\033[0m " $0; fflush() }' &
    just worker </dev/null 2>&1 | awk '{ print "\033[33m[worker]\033[0m " $0; fflush() }' &
    wait

alias dev-nrt := dev

# API and web app only, no worker (nothing is fetched or processed; areas and runs wait in the queue)
dev-lite: _db-up (_port-free api_port) (_port-free web_port)
    #!/usr/bin/env bash
    set -uo pipefail
    set -m
    cleanup() { trap - EXIT INT TERM; for p in $(jobs -p); do kill -TERM -- "-$p" 2>/dev/null; done; wait 2>/dev/null; }
    trap cleanup EXIT INT TERM
    echo "API  http://localhost:{{api_port}}/docs"
    echo "Web  http://localhost:{{web_port}}"
    just api </dev/null 2>&1 | awk '{ print "\033[36m[api]\033[0m " $0; fflush() }' &
    just web </dev/null 2>&1 | awk '{ print "\033[35m[web]\033[0m " $0; fflush() }' &
    wait

# FastAPI back end with auto-reload
api:
    cd backend && .venv/bin/uvicorn app.main:app --reload --port {{api_port}}

# Next.js front end
web:
    cd frontend && pnpm dev --port {{web_port}}

# Monitoring worker: set up new areas, back-fill their window, poll hourly for new passes, process runs
worker:
    cd ml && .venv/bin/python -u -m floodml.worker forever

# Set up pending areas, back-fill, look for new passes once, queue runs
poll:
    cd ml && .venv/bin/python -u -m floodml.worker poll

# Process every queued run, then exit
drain:
    cd ml && .venv/bin/python -u -m floodml.worker drain

# Map one pass, e.g. just map hat-yai 2025-11-24 "Hat Yai flood, Nov 2025"
map aoi date event="":
    cd ml && .venv/bin/python -u -m floodml.pipeline --aoi {{aoi}} --date {{date}} {{ if event == "" { "" } else { "--event " + quote(event) } }}

# Re-run an existing run by id (uses cached scenes)
rerun id:
    cd ml && .venv/bin/python -u -m floodml.pipeline --run {{id}}

# ------------------------------------------------------------------ setup

# Install everything and create the database (safe to re-run)
setup: setup-backend setup-ml setup-web db-init

# Python environment for the API
setup-backend:
    cd backend && uv venv --allow-existing --python 3.13 .venv && uv pip install --python .venv -r requirements.txt

# Python environment for the ML pipeline and worker
setup-ml:
    cd ml && uv venv --allow-existing --python 3.13 .venv && uv pip install --python .venv -r requirements.txt

# Node packages for the web app
setup-web:
    cd frontend && pnpm install

# Create the database and apply the schema (idempotent: never drops data)
db-init: _db-up
    createdb {{db}} 2>/dev/null && echo "created database {{db}}" || echo "database {{db}} already exists"
    for f in backend/sql/00*.sql; do PGOPTIONS="-c client_min_messages=warning" psql -X -q -d {{db}} -f "$f"; done

# Load reference data: districts, AOIs, WorldPop, Overture buildings/roads/places (slow, downloads)
load-context step="all":
    cd ml && .venv/bin/python -u scripts/load_context.py {{step}}

# Download Sen1Floods11, embed it with OlmoEarth and train both heads (~15 min on Apple MPS)
train:
    cd ml && .venv/bin/python -u scripts/download_sen1floods11.py
    cd ml && .venv/bin/python -u scripts/embed_sen1floods11.py
    cd ml && .venv/bin/python -u scripts/train_head.py --head embunet --epochs 40
    cd ml && .venv/bin/python -u scripts/train_head.py --head linear --epochs 15

# ------------------------------------------------------------------ checks

# Back-end and ML tests
test:
    cd backend && .venv/bin/python -m pytest -q
    cd ml && .venv/bin/python -m pytest -q tests

# Front-end lint and type check
lint:
    cd frontend && pnpm lint && pnpm exec tsc --noEmit

# Rebuild the pitch deck (docs/deck/GeoResilienceAI_Thailand_AI4SDGs.pptx)
deck:
    cd docs/deck && { [ -d node_modules ] || npm install; } && node build.js

# Show runs and their status
runs:
    psql -X -d {{db}} -c "select r.id, a.slug, r.status, round(r.progress::numeric,2) as progress, left(coalesce(r.message,''),50) as message, r.created_at::timestamp(0) from flood_runs r join aois a on a.id = r.aoi_id order by r.id"

# ------------------------------------------------------------------ helpers

[private]
_db-up:
    @pg_isready -q -h localhost || { echo "PostgreSQL is not running. Start it with: brew services start postgresql@18"; exit 1; }

[private]
_port-free port:
    @! lsof -nP -iTCP:{{port}} -sTCP:LISTEN >/dev/null 2>&1 || { echo "Port {{port}} is already in use:"; lsof -nP -iTCP:{{port}} -sTCP:LISTEN | tail -n +2; exit 1; }
