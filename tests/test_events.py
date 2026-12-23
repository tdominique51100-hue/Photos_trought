import pytest

from conftest import CRETE, PARIS, ROOT, add, add_home, vec
from photos_trought.core import events, people
from photos_trought.core.planner import build_plan, safe_name

DUO = [vec(1), vec(2)]


def names(lib):
    return [events.folder_name(e) for e in events.listing(lib, ROOT)]


def test_trip_absorbs_solo_photos(lib):
    add_home(lib)
    group = add(lib, "plage.jpg", "2023-08-10T10:00:00", CRETE, DUO)
    end = add(lib, "fin.jpg", "2023-08-12T10:00:00", CRETE, DUO)
    solo = add(lib, "solo.jpg", "2023-08-11T10:00:00", None, [vec(1, .1)])
    home = add(lib, "retour.jpg", "2023-08-12T22:00:00", PARIS, [vec(1, .1, 4)])
    later = add(lib, "apres.jpg", "2023-09-20T10:00:00", None, [vec(1, .1, 5)])
    people.assign(lib)
    for r in people.listing(lib, ROOT):
        people.rename(lib, r["id"], "Marie" if r["n"] > 2 else "Paul")
    events.rebuild(lib, ROOT)
    assert names(lib) == ["2023 - Vacances été Crète"]
    plan = build_plan(lib, ROOT)
    assert {plan[i] for i in (group, end, solo)} == {"Vacances/2023 - Vacances été Crète"}
    assert plan[home] == plan[later] == "Personnes/Marie/2023"


def test_family_and_undated(lib):
    xmas = add(lib, "noel.jpg", "2023-12-25T10:00:00", None, DUO)
    add(lib, "aout.jpg", "2023-08-25T10:00:00", None, DUO)
    old = add(lib, "scan.jpg", None, None, DUO)
    people.assign(lib)
    events.rebuild(lib, ROOT)
    assert names(lib) == ["2023 - Famille août", "2023 - Noël", "Sans date - Famille"]
    by_name = {events.folder_name(e): e["id"] for e in events.listing(lib, ROOT)}
    events.save(lib, by_name["2023 - Noël"], events.FAMILLE, "Noël chez Mamie")
    events.save(lib, by_name["Sans date - Famille"], events.VACANCES, "Corse", "1985-07-01")
    events.rebuild(lib, ROOT)
    plan = build_plan(lib, ROOT)
    assert plan[xmas] == "Famille/2023 - Noël chez Mamie"
    assert plan[old] == "Vacances/1985 - Vacances été Corse"


def test_winter_trip_over_new_year(lib):
    e = dict(kind=events.VACANCES, label="Alpes", start="2023-12-28T00:00:00", end="2024-01-05T00:00:00")
    assert events.folder_name(e) == "2023 - Vacances hiver Alpes"


def test_merge_split(lib):
    ids = [add(lib, f"{d}.jpg", f"2023-08-{d:02}T10:00:00", None, DUO) for d in (1, 2, 10)]
    people.assign(lib)
    events.rebuild(lib, ROOT)
    a, b = (e["id"] for e in events.listing(lib, ROOT))
    one = events.merge(lib, [a, b])
    events.rebuild(lib, ROOT)
    assert [e["n"] for e in events.listing(lib, ROOT)] == [3]
    with pytest.raises(ValueError):
        events.split(lib, one, ids)
    events.split(lib, one, ids[2:])
    events.rebuild(lib, ROOT)
    assert [e["n"] for e in events.listing(lib, ROOT)] == [2, 1]


def test_ignored_stranger_makes_it_solo(lib):
    p = add(lib, "x.jpg", "2023-05-01T10:00:00", None, DUO)
    people.assign(lib)
    a, b = (r["id"] for r in people.listing(lib, ROOT))
    people.rename(lib, a, "Marie")
    people.ignore(lib, b)
    events.rebuild(lib, ROOT)
    assert build_plan(lib, ROOT)[p] == "Personnes/Marie/2023"


def test_single_trip_is_not_home(lib):
    for d in range(1, 9):
        add(lib, f"{d}.jpg", f"2023-08-{d:02}T10:00:00", CRETE)
    assert events.get_home(lib, ROOT) is None


@pytest.mark.parametrize("raw, safe", [("CON", "CON_"), ("a/b:c", "a b c"), ("Zoé. ", "Zoé"), ("..", "Sans nom")])
def test_safe_name(raw, safe):
    assert safe_name(raw) == safe
