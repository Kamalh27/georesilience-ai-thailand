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
    # Flood outlook (forecast rain + river discharge vs the area's past flood), via Open-Meteo
    outlook_model: str = "ecmwf_ifs025"   # same model for the past event (archived forecasts) and now
    outlook_minutes: int = 180            # refresh interval per area (ECMWF updates every 6 h)
    # Ground reports (photos / videos / text from people, and open photos from Wikimedia Commons)
    crowd_dir: Path = ROOT / "data" / "crowd"
    moderation_key: str | None = None     # if set, moderation needs header X-Moderation-Key (use real auth in production)
    crowd_reports_per_hour: int = 10      # per client address, kept in memory only
    crowd_max_image_mb: int = 15
    crowd_max_video_mb: int = 60
    crowd_max_video_s: int = 60
    crowd_max_files: int = 4
    crowd_max_age_days: int = 14          # reports must be about the last two weeks
    crowd_match_hours: int = 36           # a report is compared with passes within this many hours (worker reads it too)


settings = Settings()
