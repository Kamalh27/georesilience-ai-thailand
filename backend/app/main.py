"""GeoResilience-AI Thailand - FastAPI service over PostGIS.

Run:  uvicorn app.main:app --reload --port 8000     (docs at /docs)
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import fetch_one, pool
from .routers import alerts, layers, monitor, runs
from .services import autoalerts

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await pool.open()
    task = asyncio.create_task(autoalerts.loop())  # drafts alerts for finished monitoring runs
    yield
    task.cancel()
    await pool.close()


app = FastAPI(
    title="GeoResilience-AI Thailand API",
    version="0.1.0",
    description="Near-real-time Sentinel-1 flood mapping (OlmoEarth embeddings + EmbUNet), "
    "impact and risk analytics in PostGIS, and human-reviewed Thai/English alerts.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

for r in (runs.router, monitor.router, layers.router, alerts.router):
    app.include_router(r, prefix="/api")

settings.products_dir.mkdir(parents=True, exist_ok=True)
app.mount("/products", StaticFiles(directory=settings.products_dir), name="products")


@app.get("/api/health")
async def health():
    row = await fetch_one("SELECT postgis_lib_version() AS postgis, now() AS time")
    return {"status": "ok", **row}


@app.get("/api/model")
async def model_card():
    """Evaluation of the classifier heads on Sen1Floods11 (written by ml/scripts/train_head.py)."""
    cards = {}
    for f in sorted(settings.checkpoints_dir.glob("*_metrics.json")):
        cards[f.stem.replace("_metrics", "")] = json.loads(f.read_text())
    return cards
