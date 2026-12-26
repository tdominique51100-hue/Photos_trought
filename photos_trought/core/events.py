"""Périodes et lieux : réunit les photos de groupe et les photos prises loin du domicile."""
import os
from collections import defaultdict
from datetime import datetime, timedelta

from . import geo
from .library import ACTIVE, THUMB

VACANCES, FAMILLE = "Vacances", "Famille"
AWAY_KM = 60
GAP_AWAY = timedelta(days=3)
GAP_HOME = timedelta(hours=36)
MONTHS = ("janvier février mars avril mai juin juillet août septembre octobre novembre décembre").split()

PEOPLE_COUNT = """(SELECT COUNT(*) FROM faces f WHERE f.photo_id=p.id
                   AND (f.person_id IS NULL OR f.person_id NOT IN (SELECT id FROM people WHERE ignored=1)))"""


def season(day: datetime) -> str:
    return ("hiver", "printemps", "été", "automne")[day.month % 12 // 3]


def home_of(photos):
    """Domicile probable : la zone photographiée le plus de jours différents. None si trop peu d'indices."""
    days = defaultdict(set)
    for p in photos:
        if p["lat"] is not None and p["taken"]:
            days[round(p["lat"] * 4), round(p["lon"] * 4)].add(p["taken"][:10])
    if not days:
        return None
    cell, seen = max(days.items(), key=lambda kv: len(kv[1]))
    span = datetime.fromisoformat(max(seen)) - datetime.fromisoformat(min(seen))
    # Un seul voyage géolocalisé ne doit pas passer pour le domicile.
    return (cell[0] / 4, cell[1] / 4) if len(seen) >= 5 and span > timedelta(days=45) else None


def is_away(photo, home):
    if home is None or photo["lat"] is None:
        return None
    return geo.km(photo["lat"], photo["lon"], *home) > AWAY_KM


def _photos(lib, root):
    return lib.q(f"""SELECT p.id, p.path, p.taken, p.lat, p.lon, p.event_id, {PEOPLE_COUNT} people
                     FROM photos p WHERE p.root=? AND p.status='ok' AND {ACTIVE} ORDER BY p.taken, p.id""", root)


def get_home(lib, root):
    return home_of(_photos(lib, root))


def rebuild(lib, root):
    """Recalcule les événements non validés ; ceux que l'utilisateur a validés ou modifiés restent."""
    photos = _photos(lib, root)
    home = home_of(photos)
    locked = lib.q("SELECT * FROM events WHERE root=? AND locked=1", root)
    locked_ids = {e["id"] for e in locked}
    # Sur des dizaines de milliers de photos, seules les différences sont écrites sur le disque.
    groups, undated, target = [], defaultdict(list), {}
    for p in photos:
        if p["event_id"] in locked_ids:
            continue
        away = is_away(p, home)
        target[p["id"]] = None
        if p["people"] < 2 and not away:
            continue
        if not p["taken"]:
            folder = os.path.dirname(p["path"])
            known = next((e for e in locked if e["folder"] == folder), None)
            if known:
                target[p["id"]] = known["id"]
            else:
                undated[folder].append(p)
            continue
        day = p["taken"][:10]
        # Le retour à la maison le dernier jour ne fait pas partie des vacances.
        known = next((e for e in locked if e["start"] and e["start"][:10] <= day <= e["end"][:10]
                      and not (e["kind"] == VACANCES and away is False)), None)
        if known:
            target[p["id"]] = known["id"]
            continue
        when, g = datetime.fromisoformat(p["taken"]), groups[-1] if groups else None
        if g:
            gap = GAP_AWAY if g["away"] or away else GAP_HOME
            moved = away is not None and g["away"] is not None and away != g["away"]
        if not g or when - g["last"] > gap or moved:
            g = {"away": away, "photos": []}
            groups.append(g)
        g["photos"].append(p)
        g["last"] = when
        if g["away"] is None:
            g["away"] = away
    with lib.db:
        old = {e["id"]: e for e in lib.q("SELECT * FROM events WHERE root=? AND locked=0", root)}

        def put(kind, label, start, end, folder, lat, lon, found):
            """Réutilise l'événement de la première photo s'il n'est pas déjà pris, sinon en crée un."""
            values = (kind, label, start, end, folder, lat, lon)
            e = old.pop(found[0]["event_id"], None)
            if e is None:
                eid = _insert(lib, root, *values)
            else:
                eid = e["id"]
                if tuple(e[k] for k in ("kind", "label", "start", "end", "folder", "lat", "lon")) != values:
                    lib.db.execute("""UPDATE events SET kind=?, label=?, start=?, end=?, folder=?, lat=?, lon=?
                                      WHERE id=?""", (*values, eid))
            target.update((p["id"], eid) for p in found)
        for g in groups:
            located = [p for p in g["photos"] if p["lat"] is not None]
            lat, lon = (located[len(located) // 2][k] for k in ("lat", "lon")) if located else (None, None)
            start, end = g["photos"][0]["taken"], g["photos"][-1]["taken"]
            kind, label = (VACANCES if g["away"] else FAMILLE), ""
            if g["away"]:
                label = (geo.places(lat, lon) or [""])[0]
            elif any(p["taken"][5:10] in ("12-24", "12-25") for p in g["photos"]):
                label = "Noël"
            put(kind, label, start, end, None, lat, lon, g["photos"])
        for folder, members in sorted(undated.items()):
            put(FAMILLE, "", None, None, folder, None, None, members)
        lib.db.executemany("UPDATE photos SET event_id=? WHERE id=?",
                           [(target[p["id"]], p["id"]) for p in photos if p["id"] in target and target[p["id"]] != p["event_id"]])
        lib.db.executemany("DELETE FROM events WHERE id=?", [(i,) for i in old])


def _insert(lib, root, kind, label, start, end, folder, lat, lon):
    return lib.db.execute("INSERT INTO events(root, kind, label, start, end, folder, lat, lon) VALUES(?,?,?,?,?,?,?,?)",
                         (root, kind, label, start, end, folder, lat, lon)).lastrowid


def listing(lib, root):
    return lib.q(f"""SELECT e.*, COUNT(p.id) n FROM events e JOIN photos p ON p.event_id=e.id
                     WHERE e.root=? AND {ACTIVE} GROUP BY e.id ORDER BY e.locked, e.start IS NULL, e.start""", root)


def members(lib, event_id):
    return lib.q(f"""SELECT p.id, p.path, p.taken, {THUMB} thumb FROM photos p WHERE p.event_id=? AND {ACTIVE}
                     ORDER BY p.taken, p.path""", event_id)


def save(lib, event_id, kind, label, start=None, end=None):
    """Valide un événement. start/end ne servent que pour les photos sans date."""
    label = " ".join(label.split())
    if start:
        lib.run("UPDATE events SET kind=?, label=?, start=?, end=?, locked=1 WHERE id=?",
                kind, label, start, end or start, event_id)
    else:
        lib.run("UPDATE events SET kind=?, label=?, locked=1 WHERE id=?", kind, label, event_id)


def merge(lib, event_ids) -> int:
    """Réunit plusieurs périodes dans la première."""
    marks = ",".join("?" * len(event_ids))
    rows = lib.q(f"SELECT * FROM events WHERE id IN ({marks}) ORDER BY start IS NULL, start", *event_ids)
    first = rows[0]
    dated = [r for r in rows if r["start"]]
    label = next((r["label"] for r in rows if r["label"]), "")
    kind = VACANCES if any(r["kind"] == VACANCES for r in rows) else FAMILLE
    with lib.db:
        for r in rows[1:]:
            lib.db.execute("UPDATE photos SET event_id=? WHERE event_id=?", (first["id"], r["id"]))
            lib.db.execute("DELETE FROM events WHERE id=?", (r["id"],))
        lib.db.execute("UPDATE events SET start=?, end=?, label=?, kind=?, locked=1 WHERE id=?",
                       (min((r["start"] for r in dated), default=None), max((r["end"] for r in dated), default=None),
                        label, kind, first["id"]))
    return first["id"]


def split(lib, event_id, photo_ids) -> int:
    """Déplace les photos choisies dans une nouvelle période."""
    event, chosen = lib.one("SELECT * FROM events WHERE id=?", event_id), set(photo_ids)
    all_members = members(lib, event_id)
    moved = [p for p in all_members if p["id"] in chosen]
    left = [p for p in all_members if p["id"] not in chosen]
    if not moved or not left:
        raise ValueError("Il faut choisir une partie des photos, pas toutes.")

    def span(photos):
        dates = [p["taken"] for p in photos if p["taken"]]
        return (min(dates), max(dates)) if dates else (event["start"], event["end"])
    with lib.db:
        new = _insert(lib, event["root"], event["kind"], "", *span(moved), None, event["lat"], event["lon"])
        lib.db.executemany("UPDATE photos SET event_id=? WHERE id=?", [(new, p["id"]) for p in moved])
        lib.db.execute("UPDATE events SET locked=1 WHERE id=?", (new,))
        lib.db.execute("UPDATE events SET start=?, end=?, locked=1 WHERE id=?", (*span(left), event_id))
    return new


def folder_name(event) -> str:
    """Nom lisible : « 2023 - Vacances été Crète », « 2023 - Noël chez Mamie »."""
    label = event["label"]
    if not event["start"]:
        return f"Sans date - {('Vacances ' + label).strip() if event['kind'] == VACANCES else label or 'Famille'}"
    start, end = (datetime.fromisoformat(event[k]) for k in ("start", "end"))
    middle = start + (end - start) / 2
    if event["kind"] == VACANCES:
        return f"{start.year} - " + f"Vacances {season(middle)} {label}".strip()
    return f"{start.year} - {label or 'Famille ' + MONTHS[middle.month - 1]}"
