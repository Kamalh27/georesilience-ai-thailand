"""Download the Sen1Floods11 hand-labelled Sentinel-1 subset (public GCS bucket, CC-BY-4.0).

Bonafilia et al. 2020, "Sen1Floods11: a georeferenced dataset to train and test deep
learning flood algorithms for Sentinel-1", CVPR Workshops.

Downloads S1Hand (VV, VH in dB, 512x512 @ 10 m), LabelHand (1 water / 0 dry / -1 nodata)
and the official train/valid/test split CSVs into data/sen1floods11/.
"""

from __future__ import annotations

import concurrent.futures as cf
import sys
import urllib.parse
from pathlib import Path

import requests

BUCKET = "sen1floods11"
PREFIXES = {
    "S1Hand": "v1.1/data/flood_events/HandLabeled/S1Hand/",
    "LabelHand": "v1.1/data/flood_events/HandLabeled/LabelHand/",
    "splits": "v1.1/splits/flood_handlabeled/",
}


def list_objects(prefix: str) -> list[str]:
    names, token = [], None
    while True:
        params = {"prefix": prefix, "maxResults": 1000}
        if token:
            params["pageToken"] = token
        r = requests.get(f"https://storage.googleapis.com/storage/v1/b/{BUCKET}/o", params=params, timeout=60)
        r.raise_for_status()
        js = r.json()
        names += [it["name"] for it in js.get("items", [])]
        token = js.get("nextPageToken")
        if not token:
            return names


def fetch(name: str, dest: Path) -> str:
    if dest.exists() and dest.stat().st_size > 0:
        return "skip"
    url = f"https://storage.googleapis.com/{BUCKET}/{urllib.parse.quote(name)}"
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.rename(dest)
    return "ok"


def main(out_dir: str = "../data/sen1floods11") -> None:
    out = Path(out_dir).resolve()
    jobs = []
    for sub, prefix in PREFIXES.items():
        for name in list_objects(prefix):
            if name.endswith("/"):
                continue
            jobs.append((name, out / sub / Path(name).name))
    print(f"{len(jobs)} files -> {out}", flush=True)
    done = 0
    with cf.ThreadPoolExecutor(16) as ex:
        futs = {ex.submit(fetch, n, d): n for n, d in jobs}
        for f in cf.as_completed(futs):
            f.result()
            done += 1
            if done % 100 == 0:
                print(f"  {done}/{len(jobs)}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
