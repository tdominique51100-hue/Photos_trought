"""Construit data/geo.npz (villes GeoNames, CC BY 4.0) à partir de rg_cities1000.csv.

Usage : python tools/build_geo.py rg_cities1000.csv   (nécessite babel)
"""
import csv
import sys
from pathlib import Path

import numpy as np
from babel import Locale

countries = Locale("fr").territories
with open(sys.argv[1], encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
regions = sorted({(r["admin1"], r["cc"]) for r in rows})
index = {key: i for i, key in enumerate(regions)}
out = Path(__file__).resolve().parent.parent / "photos_trought" / "data" / "geo.npz"
np.savez_compressed(
    out,
    lat=np.array([float(r["lat"]) for r in rows], np.float32),
    lon=np.array([float(r["lon"]) for r in rows], np.float32),
    region=np.array([index[r["admin1"], r["cc"]] for r in rows], np.uint16),
    names=np.frombuffer("\n".join(r["name"] for r in rows).encode(), np.uint8),
    regions=np.frombuffer("\n".join(
        f"{a}\t{countries.get(cc, cc)}" for a, cc in regions).encode(), np.uint8),
)
print(out, out.stat().st_size)
