from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env",), extra="ignore")

    database_url: str = "postgresql://postgres@localhost:5432/floodsight"
    products_dir: Path = ROOT / "data" / "products"
    checkpoints_dir: Path = ROOT / "ml" / "checkpoints"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # Simplification tolerance (degrees) for GeoJSON sent to the browser (~5 m).
    simplify_deg: float = 0.00005
    # Sentinel-1 pass preview for new monitoring areas (Planetary Computer STAC /search by default)
    stac_search_url: str | None = None
    nrt_poll_minutes: int = 60   # shown in the UI; the worker reads the same NRT_POLL_MINUTES variable


settings = Settings()
