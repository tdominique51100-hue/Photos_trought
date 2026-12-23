"""Doublons identiques (octet pour octet) et copies presque identiques."""
import numpy as np

HAMMING = 6        # bits différents sur 64
TINY_DIFF = 5.0    # écart moyen de gris (0-255) sur une miniature 16x16


def mark_exact(lib, root) -> int:
    """Désigne un exemplaire par contenu, les autres pointent vers lui. Retourne le nombre de doublons."""
    with lib.db:
        lib.db.execute("UPDATE photos SET dup_of=NULL WHERE root=?", (root,))
        previous = keeper = None
        dups = []
        for r in lib.q("""SELECT id, sha FROM photos WHERE root=? AND missing=0 AND sha IS NOT NULL AND size>0
                          ORDER BY sha, taken IS NULL, length(path), path""", root):
            if r["sha"] == previous:
                dups.append((keeper, r["id"]))
            else:
                previous, keeper = r["sha"], r["id"]
        lib.db.executemany("UPDATE photos SET dup_of=? WHERE id=?", dups)
    return len(dups)


def _pairs(rows, cancelled):
    hashes = np.array([np.frombuffer(r["dhash"], np.uint64)[0] for r in rows], np.uint64)
    tiny = np.stack([np.frombuffer(r["tiny"], np.uint8) for r in rows]).astype(np.int16)
    ratio = np.array([r["w"] / r["h"] for r in rows])
    textured = tiny.std(axis=1) > 6   # une image unie ressemble à toutes les autres
    for i in range(len(rows) - 1):
        if i % 1000 == 0 and cancelled():
            return
        if not textured[i]:
            continue
        near = np.flatnonzero(np.bitwise_count(hashes[i + 1:] ^ hashes[i]) <= HAMMING) + i + 1
        if not len(near):
            continue
        near = near[textured[near] & (np.abs(ratio[near] / ratio[i] - 1) < 0.03)]
        near = near[np.abs(tiny[near] - tiny[i]).mean(axis=1) < TINY_DIFF]
        for j in near:
            a, b = rows[i], rows[j]
            # Deux heures de prise de vue différentes : une rafale, pas une copie.
            if a["date_src"] == b["date_src"] == "exif" and a["taken"] != b["taken"]:
                continue
            yield i, int(j)


def find_near(lib, root, cancelled=lambda: False) -> int:
    """(Re)crée les groupes de copies à valider ; les groupes déjà validés et inchangés restent."""
    rows = lib.q("""SELECT id, dhash, tiny, w, h, size, taken, date_src FROM photos
                    WHERE root=? AND missing=0 AND dup_of IS NULL AND status='ok'""", root)
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    if len(rows) > 1:
        for i, j in _pairs(rows, cancelled):
            parent[find(j)] = find(i)
    if cancelled():
        return 0
    groups = {}
    for i, r in enumerate(rows):
        groups.setdefault(find(i), []).append(r)
    groups = [g for g in groups.values() if len(g) > 1]

    old = {}
    for m in lib.q("""SELECT g.id, g.resolved, m.photo_id FROM near_groups g JOIN near_members m ON m.group_id=g.id
                      WHERE g.root=?""", root):
        if m["resolved"]:
            old.setdefault(m["id"], set()).add(m["photo_id"])
    kept = {frozenset(ids): gid for gid, ids in old.items()}
    wanted = {frozenset(r["id"] for r in g): g for g in groups}
    with lib.db:
        for g in lib.q("SELECT id FROM near_groups WHERE root=?", root):
            if g["id"] not in {gid for ids, gid in kept.items() if ids in wanted}:
                lib.db.execute("DELETE FROM near_members WHERE group_id=?", (g["id"],))
                lib.db.execute("DELETE FROM near_groups WHERE id=?", (g["id"],))
        for ids, g in wanted.items():
            if ids in kept:
                continue
            best = max(g, key=lambda r: (r["w"] * r["h"], r["date_src"] == "exif", r["size"]))
            gid = lib.db.execute("INSERT INTO near_groups(root) VALUES(?)", (root,)).lastrowid
            lib.db.executemany("INSERT INTO near_members VALUES(?,?,?)",
                               [(gid, r["id"], int(r["id"] == best["id"])) for r in g])
    return len(groups)


def resolve(lib, group_id, keep_ids):
    """Valide le choix de l'utilisateur ; au moins une photo est toujours gardée."""
    keep_ids = set(keep_ids)
    if not keep_ids:
        raise ValueError("Il faut garder au moins une photo.")
    with lib.db:
        for m in lib.q("SELECT photo_id FROM near_members WHERE group_id=?", group_id):
            lib.db.execute("UPDATE near_members SET keep=? WHERE group_id=? AND photo_id=?",
                           (int(m[0] in keep_ids), group_id, m[0]))
        lib.db.execute("UPDATE near_groups SET resolved=1 WHERE id=?", (group_id,))


def resolve_all(lib, root):
    lib.run("UPDATE near_groups SET resolved=1 WHERE root=?", root)
