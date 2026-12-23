"""Copie les photos selon le plan. Les originaux ne sont jamais modifiés ; rien d'existant n'est écrasé."""
import errno
import hashlib
import os
import shutil
from dataclasses import dataclass, field

from .scanner import long_path, same_or_inside

TMP = ".photostrought-partiel"


@dataclass
class Report:
    copied: int = 0
    moved: int = 0
    unchanged: int = 0
    removed: int = 0
    kept_modified: int = 0     # copies retouchées par l'utilisateur, laissées en place
    kept_no_original: int = 0  # copies dont l'original a disparu, laissées en place
    errors: list = field(default_factory=list)
    cancelled: bool = False


def check_destination(root, dest):
    if not dest:
        raise ValueError("Choisis un dossier de destination.")
    if same_or_inside(root, dest):
        raise ValueError("La destination ne peut pas être le dossier à trier, ni un dossier qui le contient.")


def space_needed(lib, plan, dest) -> int:
    have = {r[0] for r in lib.q("SELECT photo_id FROM copies WHERE dest=?", os.path.abspath(dest))}
    sizes = dict(lib.db.execute("SELECT id, size FROM photos").fetchall())
    return sum(sizes[p] or 0 for p in plan if p not in have)


def free_space(dest) -> int:
    path = os.path.abspath(dest)
    while not os.path.isdir(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return shutil.disk_usage(path).free


def _full(dest, rel):
    return long_path(os.path.join(dest, *rel.split("/")))


def _intact(path, op):
    stat = os.stat(path)
    return stat.st_size == op["size"] and stat.st_mtime_ns == op["mtime_ns"]


def _free_rel(dest, folder, name):
    base, ext = os.path.splitext(name)
    rel, n = f"{folder}/{name}", 1
    while os.path.lexists(_full(dest, rel)):
        n += 1
        rel = f"{folder}/{base} ({n}){ext}"
    return rel


def _copy(src, target, sha):
    """Copie vérifiée : le fichier n'apparaît sous son nom qu'une fois complet."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = os.path.join(os.path.dirname(target), TMP)
    try:
        digest = hashlib.sha256()
        with open(src, "rb") as a, open(tmp, "wb") as b:
            while block := a.read(1 << 20):
                digest.update(block)
                b.write(block)
        if sha and digest.hexdigest() != sha:
            raise OSError("la photo a changé depuis l'analyse ; relance l'analyse")
        shutil.copystat(src, tmp)
        os.chmod(tmp, 0o644)
        os.rename(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return os.stat(target)


def _remove_empty(dest, rel):
    folder = os.path.dirname(rel)
    while folder:
        try:
            os.rmdir(_full(dest, folder))
        except OSError:
            return
        folder = os.path.dirname(folder)


def _discard(lib, dest, op, report):
    """Retire une copie devenue inutile, seulement si elle est intacte et que l'original existe encore."""
    path = _full(dest, op["rel"])
    if os.path.lexists(path):
        if not _intact(path, op):
            report.kept_modified += 1
            return False
        original = long_path(op["src"])
        if not os.path.isfile(original) or os.path.getsize(original) != op["size"]:
            report.kept_no_original += 1
            return False
        os.remove(path)
        _remove_empty(dest, op["rel"])
        report.removed += 1
    lib.run("DELETE FROM copies WHERE dest=? AND photo_id=?", dest, op["photo_id"])
    return True


def execute(lib, root, dest, plan, progress=lambda done, total, text: None, cancelled=lambda: False) -> Report:
    check_destination(root, dest)
    root, dest = os.path.abspath(root), os.path.abspath(dest)
    if space_needed(lib, plan, dest) + 200_000_000 > free_space(dest):
        raise OSError(errno.ENOSPC, "Il n'y a pas assez de place sur le disque de destination.")
    os.makedirs(long_path(dest), exist_ok=True)
    report = Report()
    ops = {r["photo_id"]: r for r in lib.q(
        "SELECT c.* FROM copies c JOIN photos p ON p.id=c.photo_id WHERE c.dest=? AND p.root=?", dest, root)}
    photos = {r["id"]: r for r in lib.q("SELECT id, path, sha FROM photos WHERE root=?", root)}
    for pid in ops.keys() - plan.keys():   # doublon écarté depuis le dernier rangement
        try:
            _discard(lib, dest, ops[pid], report)
        except OSError as e:
            report.errors.append((ops[pid]["src"], str(e)))
    for i, (pid, folder) in enumerate(sorted(plan.items(), key=lambda kv: (kv[1], photos[kv[0]]["path"]))):
        if cancelled():
            report.cancelled = True
            break
        photo, op = photos[pid], ops.get(pid)
        name = os.path.basename(photo["path"])
        progress(i, len(plan), name)
        try:
            if op and os.path.lexists(_full(dest, op["rel"])):
                current = _full(dest, op["rel"])
                if op["sha"] == photo["sha"]:
                    if os.path.dirname(op["rel"]) == folder:
                        report.unchanged += 1
                        continue
                    if not _intact(current, op):
                        report.kept_modified += 1
                        continue
                    rel = _free_rel(dest, folder, name)
                    os.makedirs(os.path.dirname(_full(dest, rel)), exist_ok=True)
                    os.rename(current, _full(dest, rel))
                    lib.run("UPDATE copies SET rel=? WHERE dest=? AND photo_id=?", rel, dest, pid)
                    _remove_empty(dest, op["rel"])
                    report.moved += 1
                    continue
                if not _intact(current, op):
                    report.kept_modified += 1
                    continue
                # L'original a changé : la nouvelle copie d'abord, l'ancienne ensuite.
                rel = _free_rel(dest, folder, name)
                stat = _copy(long_path(photo["path"]), _full(dest, rel), photo["sha"])
                os.remove(current)
                _remove_empty(dest, op["rel"])
            else:
                rel = _free_rel(dest, folder, name)
                stat = _copy(long_path(photo["path"]), _full(dest, rel), photo["sha"])
            lib.run("INSERT OR REPLACE INTO copies VALUES(?,?,?,?,?,?,?)", dest, pid, photo["path"], rel,
                    photo["sha"], stat.st_size, stat.st_mtime_ns)
            report.copied += 1
        except OSError as e:
            report.errors.append((photo["path"], e.strerror or str(e)))
            if e.errno == errno.ENOSPC:
                break
    return report


def has_copies(lib, root, dest) -> int:
    return lib.one("""SELECT COUNT(*) FROM copies c JOIN photos p ON p.id=c.photo_id
                      WHERE c.dest=? AND p.root=?""", os.path.abspath(dest), os.path.abspath(root))[0] if dest else 0


def undo(lib, root, dest, progress=lambda done, total, text: None, cancelled=lambda: False) -> Report:
    """Retire les copies faites par le logiciel, sauf celles qui sont retouchées ou devenues uniques."""
    dest, report = os.path.abspath(dest), Report()
    ops = lib.q("SELECT c.* FROM copies c JOIN photos p ON p.id=c.photo_id WHERE c.dest=? AND p.root=?",
                dest, os.path.abspath(root))
    for i, op in enumerate(ops):
        if cancelled():
            report.cancelled = True
            break
        progress(i, len(ops), os.path.basename(op["rel"]))
        try:
            _discard(lib, dest, op, report)
        except OSError as e:
            report.errors.append((op["rel"], e.strerror or str(e)))
    return report
