import shutil

import pytest
from PIL import Image

from conftest import ASTRO
from photos_trought.core import dedupe
from photos_trought.core.planner import build_plan
from photos_trought.core.scanner import scan


@pytest.fixture
def scanned(lib, tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    im = Image.open(ASTRO)
    shutil.copy(ASTRO, root / "grande copie.jpg")
    shutil.copy(ASTRO, root / "IMG_20230815_142530.jpg")
    im.resize((256, 256)).save(root / "petite.jpg", quality=60)
    im.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(root / "miroir.jpg")
    for n, c in (("blanc", "white"), ("gris", "gray")):
        Image.new("RGB", (100, 100), c).save(root / f"{n}.jpg")
    for n, sec in (("a", 0), ("b", 1)):   # rafale
        exif = Image.Exif()
        exif.get_ifd(0x8769)[36867] = f"2022:01:01 10:00:0{sec}"
        im.crop((0, 200, 500, 500)).save(root / f"rafale_{n}.jpg", exif=exif)
    scan(lib, str(root))
    return str(root)


def test_exact_and_near(lib, scanned):
    assert dedupe.mark_exact(lib, scanned) == 1
    dup = lib.one("SELECT a.path p, b.path k FROM photos a JOIN photos b ON a.dup_of=b.id")
    assert dup["k"].endswith("142530.jpg")   # l'exemplaire daté est gardé
    assert dedupe.find_near(lib, scanned) == 1
    m = lib.q("SELECT p.path, m.keep, m.group_id FROM near_members m JOIN photos p ON p.id=m.photo_id ORDER BY m.keep")
    assert [x["keep"] for x in m] == [0, 1] and m[0]["path"].endswith("petite.jpg")
    assert len(build_plan(lib, scanned)) == 7   # rien d'écarté sans validation
    dedupe.resolve_all(lib, scanned)
    assert len(build_plan(lib, scanned)) == 6
    dedupe.find_near(lib, scanned)              # la validation survit à une nouvelle analyse
    assert len(build_plan(lib, scanned)) == 6
    with pytest.raises(ValueError):
        dedupe.resolve(lib, m[0]["group_id"], [])
