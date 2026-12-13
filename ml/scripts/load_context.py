"""Load reference & exposure layers for Thailand into PostGIS (see floodml/context.py).

    python scripts/load_context.py all                      # everything below
    python scripts/load_context.py admin                    # geoBoundaries ADM1/ADM2 (CC-BY 4.0)
    python scripts/load_context.py aois                     # default monitored AOIs
    python scripts/load_context.py worldpop [slugs]         # WorldPop 2025 constrained 100 m (CC-BY 4.0)
    python scripts/load_context.py overture [parts] [slugs] # Overture buildings, roads, facilities

Areas created from the dashboard (/monitor) are set up automatically by the worker.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from floodml.context import load_admin, load_aois, load_overture, load_worldpop  # noqa: E402


def main(step: str = "all", *args: str) -> None:
    steps = {"admin": load_admin, "aois": load_aois, "worldpop": load_worldpop, "overture": load_overture}
    for name, fn in steps.items():
        if step in ("all", name):
            fn(*args) if step == name else fn()


if __name__ == "__main__":
    main(*sys.argv[1:])
