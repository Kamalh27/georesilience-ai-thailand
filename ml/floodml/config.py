from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env",), env_prefix="", extra="ignore")

    database_url: str = "postgresql://postgres@localhost:5432/floodsight"
    data_dir: Path = ROOT / "data"
    products_dir: Path = ROOT / "data" / "products"  # PNG / COG products served by the API
    stac_url: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    s1_collection: str = "sentinel-1-rtc"  # terrain-corrected gamma0, analysis-ready

    # OlmoEarth encoder
    olmoearth_model: str = "OLMOEARTH_V1_1_NANO"
    patch_size: int = 4          # 4 px @ 10 m -> one 128-d token per 40 m
    embed_tile: int = 128        # encoder context window (pixels)
    embed_stride: int = 96       # overlap between tiles (multiple of patch_size)

    # Classifier head
    head_checkpoint: Path = ROOT / "ml" / "checkpoints" / "embunet_s1.pt"
    water_threshold: float = 0.5

    # Physics / XAI gate (from the GeoResilience-AI plan)
    delta_db_threshold: float = -3.0    # post - pre backscatter drop required for "new water"
    max_slope_deg: float = 5.0          # radar-shadow / terrain mask
    permanent_water_occurrence: int = 80  # JRC GSW occurrence (%) treated as permanent water
    min_polygon_m2: float = 2000.0       # drop speckle-sized blobs (~20 pixels)

    # Possible urban flooding (double bounce): water between buildings RAISES backscatter.
    urban_delta_db: float = 3.0          # post - pre increase that counts as a double-bounce pixel
    urban_increase_share: float = 0.30   # share of such pixels in a ~110 m window (flood 17.9 km² vs dry control 3.1 km², Hat Yai)
    urban_builtup_share: float = 0.5     # ESA WorldCover built-up share in the same window
    urban_min_m2: float = 10000.0        # >= 1 ha

    # Near-real-time worker
    nrt_poll_minutes: int = 60
    nrt_alert_poll_minutes: int = 15     # while an area's flood outlook is warning
    # Ground reports are compared with passes within this many hours (API reads CROWD_MATCH_HOURS too)
    crowd_match_hours: int = 36 or severe
    nrt_lookback_days: int = 12
    baseline_days: int = 120             # dry-reference window length before the event
    baseline_end_offset_days: int = 30   # reference window ends this many days before the post scene


settings = Settings()
