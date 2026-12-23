import numpy as np

from conftest import ROOT, add, vec
from photos_trought.core import people


def test_cluster_name_and_reuse(lib):
    for i in range(5):
        add(lib, f"m{i}", faces=[vec(1, .6, i)])
        add(lib, f"p{i}", faces=[vec(2, .6, 50 + i)])
    people.assign(lib)
    rows = people.listing(lib, ROOT)
    assert [r["n"] for r in rows] == [5, 5]
    people.rename(lib, rows[0]["id"], " Marie ")
    people.ignore(lib, rows[1]["id"])
    add(lib, "m9", faces=[vec(1, .6, 99)])
    add(lib, "p9", faces=[vec(2, .6, 98)])
    people.assign(lib)   # reconnus sans reposer la question
    assert [(r["name"], r["ignored"], r["n"]) for r in people.listing(lib, ROOT)] == [("Marie", 0, 6), (None, 1, 6)]


def test_same_photo_is_two_people(lib):
    add(lib, "jumeaux", faces=[vec(1), vec(1, .2)])
    people.assign(lib)
    assert len(people.listing(lib, ROOT)) == 2


def test_same_name_merges_and_detach(lib):
    a = add(lib, "a", faces=[vec(1)])
    add(lib, "b", faces=[vec(2)])
    people.assign(lib)
    x, y = (r["id"] for r in people.listing(lib, ROOT))
    people.rename(lib, x, "Zoé")
    assert people.rename(lib, y, "ZOÉ") == x
    assert len(people.listing(lib, ROOT)) == 1
    new = people.detach(lib, [lib.one("SELECT id FROM faces WHERE photo_id=?", a)[0]])
    people.assign(lib)
    assert {r["id"] for r in people.listing(lib, ROOT)} == {x, new}


def test_suggest(lib):
    add(lib, "a", faces=[vec(1)])
    people.assign(lib)
    people.rename(lib, people.listing(lib, ROOT)[0]["id"], "Marie")
    other = vec(3) - (vec(3) @ vec(1)) * vec(1)
    other /= np.linalg.norm(other)
    close = add(lib, "b", faces=[(.4 * vec(1) + .84 ** .5 * other).astype(np.float32)])   # ressemblance 0,40
    far = add(lib, "c", faces=[vec(7)])
    people.assign(lib)
    of = lambda p: lib.one("SELECT person_id FROM faces WHERE photo_id=?", p)[0]
    assert people.suggest(lib, of(close)) == "Marie"
    assert people.suggest(lib, of(far)) is None
