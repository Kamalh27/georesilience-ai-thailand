"""Default monitored areas (AOIs) for Thailand."""

from __future__ import annotations

DEFAULT_AOIS = [
    {
        "slug": "hat-yai",
        "name": "Hat Yai - Songkhla",
        "name_th": "หาดใหญ่ - สงขลา",
        "description": "U-Tapao canal basin and Hat Yai city; NE-monsoon flash/urban flooding (Nov-Dec), "
        "e.g. the November 2025 Hat Yai flood.",
        "bbox": [100.30, 6.85, 100.65, 7.20],
        "active": True,
    },
    {
        "slug": "chao-phraya",
        "name": "Ayutthaya - Pathum Thani (Chao Phraya)",
        "name_th": "พระนครศรีอยุธยา - ปทุมธานี",
        "description": "Lower Chao Phraya flood plain north of Bangkok; slow riverine flooding (Sep-Nov), "
        "e.g. 2011, 2017, 2024.",
        "bbox": [100.40, 13.95, 100.70, 14.45],
        "active": True,
    },
    {
        "slug": "mae-sai",
        "name": "Mae Sai - Chiang Rai",
        "name_th": "แม่สาย - เชียงราย",
        "description": "Sai and Ruak river border town; monsoon flash floods and mudflows (Aug-Sep), "
        "e.g. September 2024.",
        "bbox": [99.80, 20.30, 100.05, 20.48],
        "active": False,
    },
]


def bbox_wkt(b: list[float]) -> str:
    x0, y0, x1, y1 = b
    return f"POLYGON(({x0} {y0},{x1} {y0},{x1} {y1},{x0} {y1},{x0} {y0}))"
