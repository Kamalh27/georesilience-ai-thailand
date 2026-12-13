import datetime as dt
import io

from PIL import Image

from app.services import commons
from app.services.crowd_media import ICT, checks, dhash, exif_gps_time, haversine_m, process_image

T0 = dt.datetime(2026, 12, 8, 9, 30, tzinfo=ICT)


def _jpeg_with_gps(lat=(6, 52, 22.6), lon=(100, 19, 6.4), when="2026:12:08 09:30:00", size=(800, 600)) -> bytes:
    img = Image.new("RGB", size)
    for x in range(0, size[0], 40):  # some structure so the hash is not flat
        img.paste((x % 255, 80, 160), (x, 0, x + 20, size[1]))
    ex = Image.Exif()
    ex[0x8825] = {1: "N", 2: lat, 3: "E", 4: lon}
    ex[0x0132] = when
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=ex.tobytes())
    return buf.getvalue()


def test_exif_gps_and_time_are_read():
    gps, taken = exif_gps_time(Image.open(io.BytesIO(_jpeg_with_gps())))
    assert gps == (round(6 + 52 / 60 + 22.6 / 3600, 6), round(100 + 19 / 60 + 6.4 / 3600, 6))
    assert taken == T0


def test_stored_photo_has_no_metadata(tmp_path):
    m = process_image(_jpeg_with_gps(size=(3000, 2000)), tmp_path, "m0")
    out = Image.open(m.path)
    assert dict(out.getexif()) == {}          # EXIF and GPS removed
    assert max(out.size) == 2048              # downscaled
    assert m.gps is not None and m.taken_at == T0  # read once for the checks, not stored in the file
    assert Image.open(m.thumb_path).size[0] <= 480


def test_dhash_survives_resize_but_ignores_flat_images():
    data = _jpeg_with_gps()
    a = Image.open(io.BytesIO(data))
    b = a.resize((400, 300))
    ha, hb = dhash(a), dhash(b)
    assert ha is not None and bin((ha ^ hb) & (2**64 - 1)).count("1") <= 6
    assert dhash(Image.new("RGB", (100, 100), (50, 50, 50))) is None


def test_checks_compare_file_with_report():
    class M:  # minimal stand-in for Media
        gps = (6.873, 100.3185)
        taken_at = T0 + dt.timedelta(hours=2)

    c = checks(6.8730, 100.3185, T0, [M()])
    assert c["file_gps_distance_m"] == 0 and c["file_time_diff_h"] == 2.0 and c["media"] == 1
    assert 1100 < haversine_m((7.0, 100.0), (7.01, 100.0)) < 1120


def test_commons_tiles_have_no_slivers():
    t = commons.tiles([100.4, 13.95, 100.7, 14.45])
    assert len(t) == 15
    assert all(x1 - x0 > 0.09 and y1 - y0 > 0.09 for x0, y0, x1, y1 in t)
    assert t[-1][2:] == (100.7, 14.45)


def _page(title="File:Hat Yai flood 2025.jpg", cats=(), licence="CC BY-SA 4.0", date="2025-11-24 10:15"):
    return {
        "pageid": 1,
        "title": title,
        "categories": [{"title": c} for c in cats],
        "imageinfo": [{"url": "u", "thumburl": "t", "descriptionurl": "d", "mime": "image/jpeg",
                       "extmetadata": {"LicenseShortName": {"value": licence},
                                       "DateTimeOriginal": {"value": date},
                                       "Artist": {"value": "<a href='x'>Somchai</a>"}}}],
    }


def test_commons_candidate_filters():
    s, e = dt.datetime(2025, 11, 20, tzinfo=ICT), dt.datetime(2025, 12, 1, tzinfo=ICT)
    geo = {"lat": 7.0, "lon": 100.47}
    c = commons.candidate(_page(), geo, s, e)
    assert c and c["author"] == "Somchai" and c["observed_at"].day == 24 and c["licence"] == "CC BY-SA 4.0"
    assert commons.candidate(_page(title="File:Market.jpg", cats=["Category:Floods in Thailand"]), geo, s, e)
    assert commons.candidate(_page(title="File:น้ำท่วมหาดใหญ่.jpg"), geo, s, e)
    assert commons.candidate(_page(title="File:Market.jpg"), geo, s, e) is None             # not about a flood
    assert commons.candidate(_page(licence="Fair use"), geo, s, e) is None                  # not free
    assert commons.candidate(_page(date="2011-10-23"), geo, s, e) is None                   # outside the window
    assert commons.candidate(_page(date="unknown"), geo, s, e) is None                      # undated
    assert commons.candidate(_page(title="File:Flood in Songkhla, Landsat 9.jpg"), geo, s, e) is None  # not ground
