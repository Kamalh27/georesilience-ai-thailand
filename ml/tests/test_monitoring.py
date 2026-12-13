import numpy as np

from floodml.context import worldpop_pixels
from floodml.sardata import make_grid, utm_crs


def test_utm_zone_follows_the_aoi():
    assert utm_crs([100.3, 6.85, 100.65, 7.2]) == "EPSG:32647"   # Hat Yai
    assert utm_crs([104.8, 15.1, 105.0, 15.3]) == "EPSG:32648"   # Ubon Ratchathani
    g = make_grid([104.8, 15.1, 105.0, 15.3])
    assert g.crs == "EPSG:32648" and g.width % 4 == 0 and g.height % 4 == 0


def test_worldpop_pixels_are_grid_aligned_squares():
    """Populated pixels only, keyed by national-grid row/col, squares exactly on the pixel grid."""
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    arr = np.array([[-99999, 0, 5], [12.5, -99999, 1]], dtype="float32")
    t = from_origin(100.0, 7.0, 0.001, 0.001)
    with MemoryFile() as mf:
        with mf.open(driver="GTiff", width=3, height=2, count=1, dtype="float32", crs="EPSG:4326",
                     transform=t, nodata=-99999) as ds:
            ds.write(arr, 1)
        with mf.open() as ds:
            px = list(worldpop_pixels(ds, [100.0, 6.998, 100.003, 7.0], pad=0))
    by_cell = {p[0]: p for p in px}
    assert set(by_cell) == {"0_2", "1_0", "1_2"}                      # nodata and zero skipped
    assert by_cell["1_0"][1] == 12.5
    _, _, xmin, ymin, xmax, ymax = by_cell["0_2"]
    assert np.allclose([xmin, ymin, xmax, ymax], [100.002, 6.999, 100.003, 7.0])
