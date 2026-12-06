"""Pre-compute frozen OlmoEarth embeddings for every Sen1Floods11 hand-labelled chip.

Each 512x512 chip is embedded with the same tiled, overlap-averaged procedure used at
inference time (OlmoEarthS1Encoder.encode_raster), so the head trains on exactly the
features it will see operationally. Output: data/sen1floods11/emb_<model>/<chip>.npy,
float16 [D, 128, 128] (one 128-d token per 4x4 px = 40 m).
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from floodml.config import settings  # noqa: E402
from floodml.embed import OlmoEarthS1Encoder  # noqa: E402


def event_dates(root: Path) -> dict[str, dt.date]:
    meta = json.loads((root / "metadata.geojson").read_text())
    out = {}
    for f in meta["features"]:
        p = f["properties"]
        out[p["location"].replace(" ", "")] = dt.datetime.strptime(p["s1_date"], "%Y/%m/%d").date()
    return out


def main(root: str = str(settings.data_dir / "sen1floods11")) -> None:
    root_p = Path(root)
    enc = OlmoEarthS1Encoder()
    out_dir = root_p / f"emb_{enc.model_id.lower()}_p{enc.patch_size}"
    out_dir.mkdir(exist_ok=True)
    dates = event_dates(root_p)
    chips = sorted((root_p / "S1Hand").glob("*.tif"))
    print(f"device={enc.device} dim={enc.dim} chips={len(chips)} -> {out_dir}", flush=True)
    t0 = time.time()
    for i, f in enumerate(chips):
        dest = out_dir / f.name.replace("_S1Hand.tif", ".npy")
        if dest.exists():
            continue
        country = f.name.split("_")[0]
        d = dates.get(country, dt.date(2019, 1, 1))
        with rasterio.open(f) as ds:
            arr = ds.read().astype("float32")  # [2, H, W] (VV, VH) dB
        s1 = arr.transpose(1, 2, 0)[None]      # [T=1, H, W, 2]
        emb = enc.encode_raster(s1, [d])[0]    # [D, H/4, W/4]
        np.save(dest, emb)
        if (i + 1) % 25 == 0:
            el = time.time() - t0
            print(f"  {i + 1}/{len(chips)}  {el / (i + 1):.2f}s/chip", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
