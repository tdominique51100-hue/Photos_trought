"""Regroupement des visages par personne, noms et corrections."""
import numpy as np

SAME = 0.45      # ressemblance suffisante pour ranger un visage avec une personne
MERGE = 0.60     # ressemblance entre deux groupes entiers pour les réunir
SUGGEST = 0.33   # ressemblance à proposer à l'utilisateur


def _vec(blob):
    return np.frombuffer(blob, np.float32)


class _Clusters:
    """Sommes d'empreintes et moyennes normées, dans des tableaux agrandis au besoin."""

    def __init__(self):
        self.n = 0
        self.sums = np.zeros((1024, 128), np.float32)
        self.means = np.zeros((1024, 128), np.float32)
        self.pids, self.photos, self.fixed = [], [], []

    def add(self, pid, fixed):
        if self.n == len(self.sums):
            self.sums = np.vstack([self.sums, np.zeros_like(self.sums)])
            self.means = np.vstack([self.means, np.zeros_like(self.means)])
        self.pids.append(pid)
        self.photos.append(set())
        self.fixed.append(fixed)
        self.n += 1
        return self.n - 1

    def put(self, i, emb, photo):
        self.sums[i] += emb
        self.means[i] = self.sums[i] / (np.linalg.norm(self.sums[i]) or 1)
        self.photos[i].add(photo)


def assign(lib, progress=lambda done, total, text: None, cancelled=lambda: False) -> int:
    """Range chaque visage sans personne. Ne touche jamais à un visage déjà rangé, sauf fusion de groupes sans nom."""
    c, where = _Clusters(), {}
    for r in lib.q("""SELECT f.emb, f.photo_id, f.person_id, p.name, p.ignored FROM faces f
                      JOIN people p ON p.id=f.person_id"""):
        i = where.get(r["person_id"])
        if i is None:
            i = where[r["person_id"]] = c.add(r["person_id"], bool(r["name"] or r["ignored"]))
        c.put(i, _vec(r["emb"]), r["photo_id"])
    # Les visages les plus nets d'abord : ils servent de référence aux suivants.
    todo = lib.q("""SELECT f.id, f.emb, f.photo_id FROM faces f JOIN photos p ON p.id=f.photo_id
                    WHERE f.person_id IS NULL AND p.missing=0 AND p.dup_of IS NULL ORDER BY f.score DESC, f.id""")
    if not todo:
        return 0
    placed = {}
    for k, r in enumerate(todo):
        if k % 200 == 0:
            if cancelled():
                return 0
            progress(k, len(todo), "Regroupement des visages…")
        emb, target = _vec(r["emb"]), None
        if c.n:
            sims = c.means[:c.n] @ emb
            candidates = np.flatnonzero(sims >= SAME)
            for i in candidates[np.argsort(-sims[candidates])]:
                if r["photo_id"] not in c.photos[i]:  # une personne n'est pas deux fois sur la même photo
                    target = int(i)
                    break
        if target is None:
            target = c.add(None, False)
        c.put(target, emb, r["photo_id"])
        placed[r["id"]] = target

    parent = list(range(c.n))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    pairs = []
    for s in range(0, c.n, 2000):
        sims = c.means[s:s + 2000] @ c.means[:c.n].T
        for a, b in zip(*np.nonzero(sims >= MERGE)):
            if a + s < b:
                pairs.append((float(sims[a, b]), int(a + s), int(b)))
    for _, a, b in sorted(pairs, reverse=True):
        a, b = find(a), find(b)
        if a == b or (c.fixed[a] and c.fixed[b]) or c.photos[a] & c.photos[b]:
            continue
        if c.fixed[b] or (c.pids[b] is not None and c.pids[a] is None):
            a, b = b, a
        parent[b] = a
        c.photos[a] |= c.photos[b]

    with lib.db:
        for i in range(c.n):
            root = find(i)
            if i != root and c.pids[i] is not None:
                lib.db.execute("UPDATE faces SET person_id=? WHERE person_id=?", (c.pids[root], c.pids[i]))
        for face, i in placed.items():
            root = find(i)
            if c.pids[root] is None:
                c.pids[root] = lib.db.execute("INSERT INTO people(name) VALUES(NULL)").lastrowid
            lib.db.execute("UPDATE faces SET person_id=? WHERE id=?", (c.pids[root], face))
        _purge(lib)
    return len(todo)


def _purge(lib):
    lib.db.execute("DELETE FROM people WHERE NOT EXISTS(SELECT 1 FROM faces WHERE person_id=people.id)")


def centroid(lib, person_id):
    """Empreinte moyenne, calculée sur les visages les plus nets."""
    rows = lib.q("SELECT emb FROM faces WHERE person_id=? ORDER BY score DESC LIMIT 200", person_id)
    if not rows:
        return None
    total = np.sum([_vec(r[0]) for r in rows], axis=0)
    return total / (np.linalg.norm(total) or 1)


def named_centroids(lib):
    return {r["id"]: (r["name"], centroid(lib, r["id"]))
            for r in lib.q("SELECT id, name FROM people WHERE name IS NOT NULL")}


def suggest(lib, person_id, named=None):
    """Nom de la personne connue la plus ressemblante, ou None."""
    me = centroid(lib, person_id)
    named = named_centroids(lib) if named is None else named
    scores = [(float(v @ me), name) for pid, (name, v) in named.items()
              if pid != person_id and v is not None] if me is not None else []
    best = max(scores, default=(0, None))
    return best[1] if best[0] >= SUGGEST else None


def rename(lib, person_id, name) -> int:
    """Nomme la personne ; si le nom existe déjà, les deux sont réunies. Retourne l'identifiant final."""
    name = " ".join(name.split()) or None
    with lib.db:
        if name:
            for r in lib.q("SELECT id, name FROM people WHERE name IS NOT NULL AND id<>?", person_id):
                if r["name"].casefold() == name.casefold():
                    lib.db.execute("UPDATE faces SET person_id=? WHERE person_id=?", (r["id"], person_id))
                    _purge(lib)
                    return r["id"]
        lib.db.execute("UPDATE people SET name=?, ignored=0 WHERE id=?", (name, person_id))
    return person_id


def ignore(lib, person_id):
    lib.run("UPDATE people SET name=NULL, ignored=1 WHERE id=?", person_id)


def detach(lib, face_ids) -> int:
    """Sort des visages mal rangés vers une nouvelle personne sans nom."""
    with lib.db:
        pid = lib.db.execute("INSERT INTO people(name) VALUES(NULL)").lastrowid
        lib.db.executemany("UPDATE faces SET person_id=? WHERE id=?", [(pid, f) for f in face_ids])
        _purge(lib)
    return pid


def portrait(lib, person_id):
    row = lib.one("SELECT crop FROM faces WHERE person_id=? ORDER BY score DESC LIMIT 1", person_id)
    return row and row[0]


def unnamed_count(lib, root) -> int:
    return lib.one("""SELECT COUNT(*) FROM people pe WHERE pe.name IS NULL AND pe.ignored=0 AND EXISTS(
        SELECT 1 FROM faces f JOIN photos p ON p.id=f.photo_id
        WHERE f.person_id=pe.id AND p.root=? AND p.missing=0 AND p.dup_of IS NULL)""", root)[0]


def listing(lib, root):
    """Personnes présentes dans ce dossier : sans nom d'abord, puis nommées, puis ignorées."""
    return lib.q("""SELECT pe.id, pe.name, pe.ignored, COUNT(DISTINCT f.photo_id) n
        FROM people pe JOIN faces f ON f.person_id=pe.id JOIN photos p ON p.id=f.photo_id
        WHERE p.root=? AND p.missing=0 AND p.dup_of IS NULL GROUP BY pe.id
        ORDER BY pe.ignored, pe.name IS NOT NULL, n DESC, pe.id""", root)
