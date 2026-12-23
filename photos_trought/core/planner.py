"""Décide du dossier de chaque photo. N'écrit rien sur le disque."""
import re
from collections import defaultdict

from . import events
from .library import ACTIVE

_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def safe_name(text: str) -> str:
    """Nom de dossier accepté par Windows."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
    text = " ".join(text.split())[:80].strip(" .") or "Sans nom"
    return text + "_" if text.split(".")[0].strip().lower() in _RESERVED else text


def build_plan(lib, root) -> dict[int, str]:
    """{identifiant de photo: dossier relatif, séparé par des « / »}"""
    names = defaultdict(list)
    for r in lib.q("""SELECT f.photo_id, pe.name FROM faces f LEFT JOIN people pe ON pe.id=f.person_id
                      JOIN photos p ON p.id=f.photo_id WHERE p.root=? AND COALESCE(pe.ignored,0)=0""", root):
        names[r["photo_id"]].append(r["name"])
    all_events = {e["id"]: e for e in lib.q("SELECT * FROM events WHERE root=?", root)}
    trips = [e for e in all_events.values() if e["kind"] == events.VACANCES and e["start"]]
    home = events.get_home(lib, root)
    plan = {}
    for p in lib.q(f"SELECT p.id, p.status, p.taken, p.lat, p.lon, p.event_id FROM photos p WHERE p.root=? AND {ACTIVE}", root):
        plan[p["id"]] = _folder(p, names[p["id"]], all_events, trips, home)
    return plan


def _folder(p, people, all_events, trips, home):
    if p["status"] != "ok":
        return "À vérifier/Fichiers illisibles"
    year = p["taken"][:4] if p["taken"] else "Sans date"
    event = all_events.get(p["event_id"])
    if not (event and event["kind"] == events.VACANCES) and len(people) < 2 and p["taken"]:
        # Photo seule prise pendant des vacances : elle les rejoint, sauf si le GPS la situe à la maison.
        if events.is_away(p, home) is not False:
            day = p["taken"][:10]
            event = next((e for e in trips if e["start"][:10] <= day <= e["end"][:10]), event)
    if event and event["kind"] == events.VACANCES:
        return "Vacances/" + safe_name(events.folder_name(event))
    if len(people) >= 2:
        return "Famille/" + safe_name(events.folder_name(event) if event else f"{year} - Famille")
    if len(people) == 1:
        return f"Personnes/{safe_name(people[0])}/{year}" if people[0] else "À vérifier/Personnes sans nom"
    return f"Sans visage/{year}"
