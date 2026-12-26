"""Parcours du dossier et analyse des photos. Interruptible : ce qui est analysé n'est pas refait."""
import hashlib
import io
import multiprocessing
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, BrokenExecutor, ProcessPoolExecutor, wait
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from .faces import ANALYSIS_SIDE, FaceEngine
from .metadata import date_from_name, read_exif

register_heif_opener()
Image.MAX_IMAGE_PIXELS = 400_000_000

PHOTO_EXT = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".heic", ".heif", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
OTHER_EXT = {".mp4", ".mov", ".avi", ".mkv", ".mts", ".m2ts", ".3gp", ".wmv", ".mpg", ".mpeg",
             ".cr2", ".cr3", ".nef", ".arw", ".dng", ".orf", ".rw2", ".raf"}
MAX_WORKERS = 8     # environ 250 Mo de mémoire chacun
SKIP_DIRS = {"$recycle.bin", "system volume information", "@eadir", ".thumbnails"}


@dataclass
class ScanResult:
    total: int = 0
    analysed: int = 0
    errors: int = 0
    unsupported: int = 0          # vidéos et RAW laissés de côté
    unreadable_dirs: list = field(default_factory=list)
    cancelled: bool = False


def long_path(path: str) -> str:
    """Lève la limite Windows de 260 caractères."""
    if os.name != "nt" or path.startswith("\\\\?\\"):
        return path
    path = os.path.abspath(path)
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def same_or_inside(path, parent) -> bool:
    p, q = (os.path.normcase(os.path.realpath(v)) for v in (path, parent))
    return p == q or p.startswith(q.rstrip(os.sep) + os.sep)


def list_files(root, exclude, result):
    """Produit (chemin, taille, date). Sous Windows, scandir les donne sans rouvrir chaque fichier."""
    exclude = os.path.normcase(os.path.abspath(exclude)) if exclude else None
    stack = [root]
    while stack:
        folder, dirs = stack.pop(), []
        try:
            with os.scandir(long_path(folder)) as entries:
                entries = sorted(entries, key=lambda e: e.name)
        except OSError:
            result.unreadable_dirs.append(folder)
            continue
        for e in entries:
            path = os.path.join(folder, e.name)
            try:
                if e.is_dir():
                    if not (e.is_symlink() or e.is_junction() or e.name.lower() in SKIP_DIRS
                            or os.path.normcase(path) == exclude):
                        dirs.append(path)
                    continue
                ext = os.path.splitext(e.name)[1].lower()
                if e.name.startswith("._"):
                    continue
                if ext in PHOTO_EXT:
                    stat = e.stat()
                    yield path, stat.st_size, stat.st_mtime
                elif ext in OTHER_EXT:
                    result.unsupported += 1
            except OSError:
                continue
        stack += reversed(dirs)


def _jpeg(image, side, quality):
    image = image.copy()
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


_engine = None    # un par processus d'analyse


def analyse(path) -> dict:
    """Lit une photo ; ne lève jamais d'exception, une photo illisible a le statut « error »."""
    global _engine
    info = dict(status="error", sha=None, taken=None, date_src=None, lat=None, lon=None, w=None, h=None,
                dhash=None, tiny=None, thumb=None, faces=[])
    named = date_from_name(path)
    if named:
        info.update(taken=named.isoformat(), date_src="nom")
    try:
        with open(long_path(path), "rb") as f:
            data = f.read()
        info["sha"] = hashlib.sha256(data).hexdigest()
        with Image.open(io.BytesIO(data)) as image:
            taken, info["lat"], info["lon"] = read_exif(image)
            if taken:
                info.update(taken=taken.isoformat(), date_src="exif")
            w, h = image.size
            if image.format in ("JPEG", "MPO"):
                image.draft("RGB", (ANALYSIS_SIDE, ANALYSIS_SIDE))
            image.thumbnail((ANALYSIS_SIDE, ANALYSIS_SIDE))
            turned = image.getexif().get(274) in (5, 6, 7, 8)
            image = ImageOps.exif_transpose(image)
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
                image = image.convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
            image = image.convert("RGB")
        info["w"], info["h"] = (h, w) if turned else (w, h)
        gray = image.convert("L")
        d = np.asarray(gray.resize((9, 8), Image.Resampling.BOX), np.int16)
        info["dhash"] = np.packbits(d[:, 1:] > d[:, :-1]).tobytes()
        info["tiny"] = np.asarray(gray.resize((16, 16), Image.Resampling.BOX)).tobytes()
        info["thumb"] = _jpeg(image, 240, 72)
        if _engine is None:
            _engine = FaceEngine()
        info["faces"] = [(e.tobytes(), _jpeg(Image.fromarray(c), 112, 80), s)
                         for e, c, s in _engine.find(np.asarray(image))]
        info["status"] = "ok"
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
        info["faces"] = []
    return info


_COLUMNS = ("status", "sha", "taken", "date_src", "lat", "lon", "w", "h", "dhash", "tiny")


def _store(db, root, path, size, mtime, info):
    row = db.execute("SELECT id FROM photos WHERE root=? AND path=?", (root, path)).fetchone()
    values = [info[c] for c in _COLUMNS]
    if row:
        pid = row[0]
        db.execute("DELETE FROM faces WHERE photo_id=?", (pid,))
        db.execute("DELETE FROM near_members WHERE photo_id=?", (pid,))
        db.execute(f"UPDATE photos SET size=?, mtime=?, missing=0, dup_of=NULL, event_id=NULL, "
                   f"{', '.join(c + '=?' for c in _COLUMNS)} WHERE id=?",
                   (size, mtime, *values, pid))
    else:
        pid = db.execute(f"INSERT INTO photos(root, path, size, mtime, {', '.join(_COLUMNS)}) "
                         f"VALUES({', '.join('?' * (4 + len(_COLUMNS)))})",
                         (root, path, size, mtime, *values)).lastrowid
    db.execute("INSERT OR REPLACE INTO thumbs VALUES(?,?)", (pid, info["thumb"]))
    db.executemany("INSERT INTO faces(photo_id, emb, crop, score) VALUES(?,?,?,?)",
                   [(pid, *f) for f in info["faces"]])


def _start_worker():
    """Priorité basse, pour que l'ordinateur reste utilisable, et arrêt si le logiciel est fermé de force."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL_PRIORITY_CLASS
    else:
        os.nice(5)
    parent = multiprocessing.parent_process()
    threading.Thread(target=lambda: (parent.join(), os._exit(0)), daemon=True).start()


def _pool(workers):
    return ProcessPoolExecutor(workers, multiprocessing.get_context("spawn"), _start_worker)


def _alone(analyse, path):
    """Rejoue une photo dans son propre processus : si elle le fait planter, elle seule est mise de côté."""
    with _pool(1) as pool:
        try:
            return pool.submit(analyse, path).result()
        except BrokenExecutor:
            info = dict.fromkeys(_COLUMNS) | {"status": "error", "thumb": None, "faces": []}
    try:   # avec son empreinte, elle est copiée dans « À vérifier » sans être retentée à chaque analyse
        with open(long_path(path), "rb") as f:
            info["sha"] = hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        pass
    return info


def _analyse_all(todo, analyse, cancelled):
    """Produit (élément, résultat) au fil de l'eau, dans plusieurs processus."""
    if not todo:
        return
    workers = min(MAX_WORKERS, len(todo), os.cpu_count() or 2)   # en priorité basse : l'interface passe avant
    queue, pending, pool = iter(todo), {}, _pool(workers)
    try:
        while True:
            suspects = []
            try:
                while len(pending) < workers * 2 and not cancelled() and (item := next(queue, None)):
                    try:
                        pending[pool.submit(analyse, item[0])] = item
                    except BrokenExecutor:
                        suspects.append(item)
                        raise
                if cancelled():
                    for future in [f for f in pending if f.cancel()]:
                        del pending[future]
                if not pending:
                    return
                for future in wait(pending, return_when=FIRST_COMPLETED).done:
                    info = future.result()
                    yield pending.pop(future), info
            except BrokenExecutor:
                suspects += pending.values()
                pending.clear()
                pool.shutdown(wait=False)
                for item in suspects:
                    yield item, _alone(analyse, item[0])
                pool = _pool(workers)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def scan(lib, root, exclude=None, progress=lambda done, total, text: None, cancelled=lambda: False,
         analyse=analyse) -> ScanResult:
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"Le dossier « {root} » est introuvable.")
    result = ScanResult()
    known = {r["path"]: r for r in lib.q("SELECT id, path, size, mtime, sha, status, missing FROM photos WHERE root=?", root)}
    todo, seen, back = [], set(), []
    for path, size, mtime in list_files(root, exclude, result):
        if cancelled():
            result.cancelled = True
            return result
        result.total += 1
        seen.add(path)
        if result.total % 500 == 0:
            progress(0, 0, f"{result.total} photos trouvées…")
        old = known.get(path)
        if old and (old["size"], old["mtime"]) != (size, mtime):
            # La date donnée par le dossier peut être approchée : on vérifie avant de refaire le travail.
            try:
                stat = os.stat(long_path(path))
            except OSError:
                continue
            size, mtime = stat.st_size, stat.st_mtime
        # Une photo lue mais indéchiffrable (sha connu) n'est pas retentée ; un échec de lecture, si.
        if old and (old["size"], old["mtime"]) == (size, mtime) and (old["status"] == "ok" or old["sha"]):
            result.errors += old["status"] != "ok"
            if old["missing"]:
                back.append((old["id"],))
        else:
            todo.append((path, size, mtime))
    # Un dossier momentanément illisible ne doit pas faire croire que ses photos ont disparu.
    with lib.db:
        if not result.unreadable_dirs:
            lib.db.executemany("UPDATE photos SET missing=1 WHERE id=?",
                               [(r["id"],) for p, r in known.items() if p not in seen and not r["missing"]])
        lib.db.executemany("UPDATE photos SET missing=0 WHERE id=?", back)

    skipped, saved = result.total - len(todo), time.monotonic()
    if todo:
        progress(skipped, result.total, "Préparation de l'analyse…")
    try:
        for (path, size, mtime), info in _analyse_all(todo, analyse, cancelled):
            _store(lib.db, root, path, size, mtime, info)
            result.analysed += 1
            result.errors += info["status"] == "error"
            progress(skipped + result.analysed, result.total, os.path.basename(path))
            if time.monotonic() - saved > 2:   # au pire, une coupure de courant perd deux secondes de travail
                lib.db.commit()
                saved = time.monotonic()
    finally:
        lib.db.commit()
    result.cancelled = result.analysed < len(todo)
    return result
