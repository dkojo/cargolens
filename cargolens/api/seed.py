"""Local convenience: export a bundle (GPU inference) and load it into the local app database.

    python -m cargolens.api.seed --reset

Equivalent to `python -m cargolens.api.bundle` followed by `python -m cargolens.api.loader data/bundle`.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .bundle import export
from .loader import load


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("data/synthetic/v2"))
    ap.add_argument("--models", type=Path, default=Path("models"))
    ap.add_argument("--bundle", type=Path, default=Path("data/bundle"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_args(argv)
    export(a.data, a.models, a.bundle, a.split, a.limit)
    load(a.bundle, a.reset)


if __name__ == "__main__":
    main()
