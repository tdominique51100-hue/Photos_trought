import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from photos_trought.core.library import Library  # noqa: E402

ASTRO = Path(__file__).parent / "data" / "astronaute.jpg"
ROOT = os.path.abspath("/photos")
PARIS, CRETE = (48.85, 2.35), (35.34, 25.13)


@pytest.fixture
def lib(tmp_path):
    library = Library(tmp_path / "base" / "bibliothèque.db")
    yield library
    library.close()


def vec(seed, noise=0.0, noise_seed=0):
    v = np.random.default_rng(seed).normal(size=128)
    v /= np.linalg.norm(v)
    n = np.random.default_rng(1000 + noise_seed).normal(size=128)
    v = v + noise * n / np.linalg.norm(n)
    return (v / np.linalg.norm(v)).astype(np.float32)


def add(lib, name, taken=None, gps=None, faces=(), root=ROOT, status="ok", **cols):
    """Ajoute une photo fictive ; faces = empreintes."""
    lat, lon = gps or (None, None)
    values = dict(root=root, path=os.path.join(root, name), size=10, mtime=1.0, sha=name, status=status, taken=taken,
                  date_src="exif" if taken else None, lat=lat, lon=lon, w=400, h=300) | cols
    pid = lib.run(f"INSERT INTO photos({','.join(values)}) VALUES({','.join('?' * len(values))})", *values.values()).lastrowid
    for e in faces:
        lib.run("INSERT INTO faces(photo_id, emb, score) VALUES(?,?,0.9)", pid, e.tobytes())
    return pid


def add_home(lib):
    for i in range(6):
        add(lib, f"maison{i}.jpg", (datetime(2023, 1, 1) + timedelta(days=30 * i)).isoformat(), PARIS)
