import shutil

import pytest
from PIL import Image

from conftest import ASTRO
from photos_trought.core.scanner import scan


def test_scan(lib, tmp_path):
    root = tmp_path / "Été à trier"
    (root / "sous").mkdir(parents=True)
    dest = root / "Classées"
    dest.mkdir()
    shutil.copy(ASTRO, root / "IMG_20230815_142530.jpg")
    shutil.copy(ASTRO, dest / "déjà rangée.jpg")
    image = Image.open(ASTRO)
    exif = Image.Exif()
    exif[274] = 6
    exif.get_ifd(0x8769)[36867] = "2020:07:14 10:00:00"
    exif.get_ifd(0x8825).update({1: "N", 2: (35.0, 20.0, 24.0), 3: "E", 4: (25.0, 7.0, 48.0)})
    image.rotate(90, expand=True).resize((400, 500)).save(root / "sous" / "tournée.jpg", exif=exif)
    image.save(root / "iphone.heic")
    (root / "vide.jpg").write_bytes(b"")
    (root / "cassée.jpg").write_bytes(ASTRO.read_bytes()[:500])
    (root / "film.mp4").write_bytes(b"x")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    r = scan(lib, str(root), exclude=str(dest))
    assert (r.total, r.analysed, r.errors, r.unsupported) == (5, 5, 2, 1)
    rows = {x["path"].replace("\\", "/").split("/")[-1]: x for x in lib.q("SELECT * FROM photos")}
    assert "déjà rangée.jpg" not in rows
    turned = rows["tournée.jpg"]
    assert turned["taken"] == "2020-07-14T10:00:00" and turned["date_src"] == "exif"
    assert (turned["w"], turned["h"]) == (500, 400)
    assert turned["lat"] == pytest.approx(35.34) and turned["lon"] == pytest.approx(25.13)
    assert rows["vide.jpg"]["status"] == rows["cassée.jpg"]["status"] == "error"
    for name in ("IMG_20230815_142530.jpg", "tournée.jpg", "iphone.heic"):
        assert len(lib.q("SELECT 1 FROM faces WHERE photo_id=?", rows[name]["id"])) == 1, name

    assert scan(lib, str(root), exclude=str(dest)).analysed == 2   # seules les illisibles sont retentées
    (root / "iphone.heic").unlink()
    scan(lib, str(root), exclude=str(dest))
    assert lib.one("SELECT missing FROM photos WHERE path LIKE '%heic'")[0] == 1
    assert all(p.read_bytes() == b for p, b in before.items() if p.exists())


def test_cancel_then_resume(lib, tmp_path):
    for i in range(30):
        Image.new("RGB", (64, 64), (i, 0, 0)).save(tmp_path / f"{i}.png")
    seen = []
    r = scan(lib, str(tmp_path), progress=lambda d, t, s: seen.append(d), cancelled=lambda: len(seen) >= 3)
    assert r.cancelled and 3 <= r.analysed < 30
    r2 = scan(lib, str(tmp_path))
    assert not r2.cancelled and r.analysed + r2.analysed == 30


def test_missing_root(lib, tmp_path):
    with pytest.raises(FileNotFoundError):
        scan(lib, str(tmp_path / "absent"))
