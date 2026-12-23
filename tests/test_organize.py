import os

import pytest

from conftest import add
from photos_trought.core import organizer


@pytest.fixture
def setup(lib, tmp_path):
    import hashlib
    root, dest = tmp_path / "src", tmp_path / "Classées"
    (root / "b").mkdir(parents=True)
    plan = {}
    for name in ("x.jpg", "b/x.jpg", "y.jpg"):
        (root / name).write_bytes(name.encode())
        pid = add(lib, name, root=str(root), size=len(name), sha=hashlib.sha256(name.encode()).hexdigest())
        plan[pid] = "Personnes/Zoé/2023"
    return str(root), str(dest), plan


def tree(d):
    return sorted(os.path.relpath(os.path.join(f, n), d).replace("\\", "/") for f, _, ns in os.walk(d) for n in ns)


def test_copy_rerun_move_undo(lib, setup):
    root, dest, plan = setup
    r = organizer.execute(lib, root, dest, plan)
    assert (r.copied, r.errors) == (3, [])
    assert tree(dest) == ["Personnes/Zoé/2023/x (2).jpg", "Personnes/Zoé/2023/x.jpg", "Personnes/Zoé/2023/y.jpg"]
    assert organizer.execute(lib, root, dest, plan).unchanged == 3
    ids = list(plan)
    plan[ids[2]] = "Famille/2023 - Noël"
    del plan[ids[1]]
    r = organizer.execute(lib, root, dest, plan)
    assert (r.moved, r.removed, r.copied) == (1, 1, 0)
    assert len(tree(dest)) == 2 and "Famille/2023 - Noël/y.jpg" in tree(dest)
    assert organizer.undo(lib, root, dest).removed == 2
    assert os.listdir(dest) == [] and len(tree(root)) == 3


def test_undo_never_loses_a_photo(lib, setup):
    root, dest, plan = setup
    organizer.execute(lib, root, dest, plan)
    os.remove(os.path.join(root, "y.jpg"))                      # original disparu
    with open(os.path.join(dest, "Personnes/Zoé/2023/x.jpg"), "ab") as f:
        f.write(b"retouche")
    r = organizer.undo(lib, root, dest)
    assert (r.removed, r.kept_no_original, r.kept_modified) == (1, 1, 1)
    assert tree(dest) == ["Personnes/Zoé/2023/x.jpg", "Personnes/Zoé/2023/y.jpg"]


def test_modified_copy_is_not_moved(lib, setup):
    root, dest, plan = setup
    organizer.execute(lib, root, dest, plan)
    with open(os.path.join(dest, "Personnes/Zoé/2023/y.jpg"), "ab") as f:
        f.write(b"retouche")
    r = organizer.execute(lib, root, dest, {p: "Sans visage/2023" for p in plan})
    assert (r.moved, r.kept_modified) == (2, 1)


def test_existing_files_survive(lib, setup):
    root, dest, plan = setup
    folder = os.path.join(dest, "Personnes/Zoé/2023")
    os.makedirs(folder)
    with open(os.path.join(folder, "y.jpg"), "w") as f:
        f.write("à moi")
    organizer.execute(lib, root, dest, plan)
    organizer.undo(lib, root, dest)
    assert tree(dest) == ["Personnes/Zoé/2023/y.jpg"]
    assert open(os.path.join(folder, "y.jpg"), encoding=None).read()


def test_missing_source_is_reported(lib, setup):
    root, dest, plan = setup
    os.remove(os.path.join(root, "y.jpg"))
    r = organizer.execute(lib, root, dest, plan)
    assert r.copied == 2 and len(r.errors) == 1


def test_bad_destination(lib, setup):
    root, _, plan = setup
    for bad in ("", root, os.path.dirname(root)):
        with pytest.raises(ValueError):
            organizer.execute(lib, root, bad, plan)
