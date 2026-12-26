"""Une bibliothèque de la version 1.0 doit être reprise telle quelle, et les clics doivent rester légers."""
import os
import sqlite3
from pathlib import Path

import pytest

from conftest import ASTRO, ROOT, add, vec
from photos_trought.core import events, people, scanner
from photos_trought.core.library import Library

SCHEMA_V1 = (Path(__file__).parent / "data" / "schema_v1.sql").read_text(encoding="utf-8")


@pytest.fixture
def old_db(tmp_path):
    """Base 1.0 : 700 photos déjà analysées et une personne déjà nommée."""
    path = tmp_path / "bibliotheque.db"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA_V1)
    root = tmp_path / "photos"
    root.mkdir()
    db.execute("INSERT INTO people(id, name) VALUES(1, 'Marie')")
    db.execute("INSERT INTO events(id, root, kind, label, start, end, locked) VALUES(1,?,'Vacances','Crète','2023-08-01T10:00:00','2023-08-05T10:00:00',1)", (str(root),))
    for i in range(700):
        f = root / f"{i}.jpg"
        f.write_bytes(b"photo %d" % i)
        st = os.stat(f)
        db.execute("INSERT INTO photos(id,root,path,size,mtime,sha,status,taken,w,h,thumb,event_id) VALUES(?,?,?,?,?,?,'ok','2023-08-02T10:00:00',4,3,?,1)",
                   (i + 1, str(root), str(f), st.st_size, st.st_mtime, str(i), b"vignette %d" % i))
        db.execute("INSERT INTO faces(photo_id, emb, crop, score, person_id) VALUES(?,?,?,.9,1)", (i + 1, vec(1).tobytes(), b"c"))
    db.execute("INSERT INTO settings VALUES('source', ?)", (str(root),))
    db.commit()
    db.close()
    return path, str(root)


def check_work_kept(lib, root):
    assert [(r["name"], r["n"]) for r in people.listing(lib, root)] == [("Marie", 700)]
    assert [(e["label"], e["n"], e["locked"]) for e in events.listing(lib, root)] == [("Crète", 700, 1)]
    assert events.members(lib, 1)[0]["thumb"].startswith(b"vignette")


def test_upgrade_keeps_all_work(old_db):
    path, root = old_db
    lib = Library(path)
    assert lib.needs_upgrade()
    calls = []
    lib.upgrade(cancelled=lambda: calls.append(1) or len(calls) > 1)    # fermeture en plein milieu
    assert lib.needs_upgrade()
    check_work_kept(lib, root)
    lib.close()
    lib = Library(path)
    lib.upgrade()
    assert not lib.needs_upgrade()
    check_work_kept(lib, root)
    assert lib.one("SELECT COUNT(*) FROM photos WHERE thumb IS NOT NULL")[0] == 0
    assert scanner.scan(lib, root).analysed == 0      # rien n'est rescanné
    assert lib.analysis_done(root)
    lib.close()


def test_new_library_needs_no_upgrade(tmp_path):
    lib = Library(tmp_path / "n.db")
    assert not lib.needs_upgrade()
    lib.close()


def test_opening_events_twice_writes_nothing(lib):
    for d in range(1, 9):
        add(lib, f"{d}.jpg", f"2023-0{d}-02T10:00:00", None, [vec(1), vec(2)])
    people.assign(lib)
    events.rebuild(lib, ROOT)
    ids, before = [e["id"] for e in events.listing(lib, ROOT)], lib.db.total_changes
    events.rebuild(lib, ROOT)
    assert lib.db.total_changes == before
    assert [e["id"] for e in events.listing(lib, ROOT)] == ids


def fragile(path):
    if "tueuse" in path:
        os._exit(1)      # comme un décodeur qui plante
    return scanner.analyse(path)


def test_a_crashing_photo_does_not_stop_the_scan(lib, tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    for i in range(12):
        (root / f"{i}.jpg").write_bytes(ASTRO.read_bytes() + bytes([i]))
    (root / "tueuse.jpg").write_bytes(b"x")
    r = scanner.scan(lib, str(root), analyse=fragile)
    assert (r.analysed, r.errors) == (13, 1)
    assert lib.one("SELECT COUNT(*) FROM faces")[0] == 12
    assert scanner.scan(lib, str(root)).analysed == 0


def test_unreadable_photo_is_not_retried_unless_changed(lib, tmp_path):
    bad = tmp_path / "p" / "a.jpg"
    bad.parent.mkdir()
    bad.write_bytes(b"abc")
    assert scanner.scan(lib, str(bad.parent)).errors == 1
    r = scanner.scan(lib, str(bad.parent))
    assert (r.analysed, r.errors) == (0, 1)
    bad.write_bytes(ASTRO.read_bytes())
    r = scanner.scan(lib, str(bad.parent))
    assert (r.analysed, r.errors) == (1, 0)


def test_analysis_state(lib):
    add(lib, "a.jpg", faces=[vec(1)])
    assert not lib.analysis_done(ROOT)     # interrompue avant le regroupement des visages
    people.assign(lib)
    assert lib.analysis_done(ROOT)
    lib.set("analyse:" + ROOT, "0")
    assert not lib.analysis_done(ROOT)
