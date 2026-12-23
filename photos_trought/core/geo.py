"""Du GPS au nom de lieu, sans Internet (données GeoNames, CC BY 4.0)."""
from functools import lru_cache
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
FRENCH = {
    "Crete": "Crète", "South Aegean": "Cyclades et Rhodes", "Ionian Islands": "Îles Ioniennes", "Attica": "Attique",
    "Peloponnese": "Péloponnèse", "Corsica": "Corse", "Brittany": "Bretagne", "Lower Normandy": "Normandie",
    "Haute-Normandie": "Normandie", "Rhone-Alpes": "Rhône-Alpes", "Ile-de-France": "Île-de-France",
    "Provence-Alpes-Cote d'Azur": "Provence-Côte d'Azur", "Midi-Pyrenees": "Midi-Pyrénées",
    "Franche-Comte": "Franche-Comté", "Andalusia": "Andalousie", "Catalonia": "Catalogne", "Valencia": "Valence",
    "Basque Country": "Pays basque", "Canary Islands": "Canaries", "Balearic Islands": "Baléares",
    "Navarre": "Navarre", "Aragon": "Aragon", "Galicia": "Galice", "Asturias": "Asturies", "Cantabria": "Cantabrie",
    "Lombardy": "Lombardie", "Piedmont": "Piémont", "Veneto": "Vénétie", "Campania": "Campanie",
    "Calabria": "Calabre", "Latium": "Latium", "Sicily": "Sicile", "Tuscany": "Toscane", "Sardinia": "Sardaigne",
    "Apulia": "Pouilles", "Liguria": "Ligurie", "Umbria": "Ombrie", "The Marches": "Marches",
    "Aosta Valley": "Vallée d'Aoste", "Lisbon": "Lisbonne", "Madeira": "Madère", "Azores": "Açores",
    "Faro": "Algarve", "Flanders": "Flandre", "Wallonia": "Wallonie", "Brussels Capital": "Bruxelles",
    "Geneva": "Genève", "Neuchatel": "Neuchâtel", "Bavaria": "Bavière", "England": "Angleterre",
    "Scotland": "Écosse", "Wales": "Pays de Galles", "California": "Californie", "Florida": "Floride",
    "Quebec": "Québec",
}


def distance_km(lat1, lon1, lat2, lon2):
    a, b, c, d = (np.radians(v) for v in (lat1, lon1, lat2, lon2))
    h = np.sin((c - a) / 2) ** 2 + np.cos(a) * np.cos(c) * np.sin((d - b) / 2) ** 2
    return 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


@lru_cache(1)
def _load():
    z = np.load(DATA / "geo.npz")
    names = z["names"].tobytes().decode().split("\n")
    regions = [line.split("\t") for line in z["regions"].tobytes().decode().split("\n")]
    return z["lat"], z["lon"], z["region"], names, regions


def places(lat, lon) -> list[str]:
    """[région, ville, pays] du point, sans répétition ; liste vide en pleine mer."""
    lats, lons, region, names, regions = _load()
    dist = distance_km(lat, lon, lats, lons)
    i = int(dist.argmin())
    if dist[i] > 150:
        return []
    admin, country = regions[region[i]]
    return list(dict.fromkeys(p for p in (FRENCH.get(admin, admin), names[i], country) if p))
