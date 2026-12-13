import numpy as np
import rasterio
from rasterio.transform import from_origin

from floodml import crowd


def test_agreement_rules():
    assert crowd.agreement("knee", 2) == "hit"
    assert crowd.agreement("ankle", 1) == "hit"
    assert crowd.agreement("waist", 3) == "urban"
    assert crowd.agreement("chest", 0) == "miss"
    assert crowd.agreement("unknown", 2) == "hit"      # open photos with no stated depth count as wet
    assert crowd.agreement("none", 2) == "false_alarm"
    assert crowd.agreement("none", 3) == "correct_dry"  # urban signal is not counted as a flood claim
    assert crowd.agreement("none", 0) == "correct_dry"
    assert crowd.agreement("knee", None) == "no_data"


def test_window_class_priority():
    b = np.array([[0, 3, 0], [0, 0, 1], [255, 0, 0]], dtype="uint8")
    assert crowd.window_class(b) == 1
    assert crowd.window_class(np.array([[0, 3], [0, 0]], dtype="uint8")) == 3
    assert crowd.window_class(np.full((3, 3), 255, dtype="uint8")) is None


def test_sample_reads_a_30m_window(tmp_path, monkeypatch):
    # 10 m UTM 47N grid; one flooded pixel next to the report position
    run = tmp_path / "run_1"
    run.mkdir()
    cls = np.zeros((20, 20), "uint8")
    cls[10, 11] = 2
    prob = np.full((20, 20), 7, "uint8")
    t = from_origin(660000, 760200, 10, 10)
    for name, arr in (("flood_class", cls), ("flood_probability", prob)):
        with rasterio.open(run / f"{name}.tif", "w", driver="GTiff", width=20, height=20, count=1, dtype="uint8",
                           crs="EPSG:32647", transform=t) as dst:
            dst.write(arr, 1)
    monkeypatch.setattr(crowd.settings, "products_dir", tmp_path)
    from rasterio.warp import transform

    lon, lat = transform("EPSG:32647", "EPSG:4326", [660000 + 10 * 10 + 5], [760200 - 10 * 10 - 5])
    fc, p, d = crowd.sample(1, lon[0], lat[0])
    assert (fc, p, d) == (2, 7, None)               # neighbour within one pixel counts; centre probability
    far = transform("EPSG:32647", "EPSG:4326", [660000 + 2 * 10 + 5], [760200 - 2 * 10 - 5])
    assert crowd.sample(1, far[0][0], far[1][0])[0] == 0
    assert crowd.sample(1, 0.0, 0.0)[0] is None     # off the raster
    assert crowd.sample(2, lon[0], lat[0])[0] is None  # run without products
