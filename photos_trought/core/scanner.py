"""Parcours du dossier et analyse des photos. Interruptible : ce qui est analysé n'est pas refait."""
import hashlib
import io
import os
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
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
    exclude = os.path.normcase(os.path.realpath(exclude)) if exclude else None
    for folder, dirs, files in os.walk(root, onerror=lambda e: result.unreadable_dirs.append(e.filename)):
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP_DIRS and (
            exclude is None or os.path.normcase(os.path.realpath(os.path.join(folder, d))) != exclude))
        for name in sorted(files):
            ext = os.path.splitext(name)[1].lower()
            if name.startswith("._"):
                continue
            if ext in PHOTO_EXT:
                yield os.path.join(folder, name)
            elif ext in OTHER_EXT:
                result.unsupported += 1


def _jpeg(image, side, quality):
    image = image.copy()
    image.thumbnail((side, side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


_local = threading.local()


def analyse(path) -> dict:
    """Lit une photo ; ne lève jamais d'exception, une photo illisible a le statut « error »."""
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
        if not hasattr(_local, "engine"):
            _local.engine = FaceEngine()
        info["faces"] = [(e.tobytes(), _jpeg(Image.fromarray(c), 112, 80), s)
                         for e, c, s in _local.engine.find(np.asarray(image))]
        info["status"] = "ok"
    except Exception as e:
        info["error"] = f"{type(e).__name__}: {e}"
        info["faces"] = []
    return info


_COLUMNS = ("status", "sha", "taken", "date_src", "lat", "lon", "w", "h", "dhash", "tiny", "thumb")


def _store(db, root, path, stat, info):
    row = db.execute("SELECT id FROM photos WHERE root=? AND path=?", (root, path)).fetchone()
    values = [info[c] for c in _COLUMNS]
    if row:
        pid = row[0]
        db.execute("DELETE FROM faces WHERE photo_id=?", (pid,))
        db.execute("DELETE FROM near_members WHERE photo_id=?", (pid,))
        db.execute(f"UPDATE photos SET size=?, mtime=?, missing=0, dup_of=NULL, event_id=NULL, "
                   f"{', '.join(c + '=?' for c in _COLUMNS)} WHERE id=?",
                   (stat.st_size, stat.st_mtime, *values, pid))
    else:
        pid = db.execute(f"INSERT INTO photos(root, path, size, mtime, {', '.join(_COLUMNS)}) "
                         f"VALUES({', '.join('?' * (4 + len(_COLUMNS)))})",
                         (root, path, stat.st_size, stat.st_mtime, *values)).lastrowid
    db.executemany("INSERT INTO faces(photo_id, emb, crop, score) VALUES(?,?,?,?)",
                   [(pid, *f) for f in info["faces"]])


def scan(lib, root, exclude=None, progress=lambda done, total, text: None, cancelled=lambda: False) -> ScanResult:
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise FileNotFoundError(f"Le dossier « {root} » est introuvable.")
    result = ScanResult()
    known = {r["path"]: r for r in lib.q("SELECT id, path, size, mtime, status, missing FROM photos WHERE root=?", root)}
    todo, seen, back = [], set(), []
    for path in list_files(root, exclude, result):
        if cancelled():
            result.cancelled = True
            return result
        result.total += 1
        seen.add(path)
        if result.total % 500 == 0:
            progress(0, 0, f"{result.total} photos trouvées…")
        try:
            stat = os.stat(long_path(path))
        except OSError:
            continue
        old = known.get(path)
        if old and old["status"] == "ok" and old["size"] == stat.st_size and old["mtime"] == stat.st_mtime:
            if old["missing"]:
                back.append((old["id"],))
        else:
            todo.append((path, stat))
    # Un dossier momentanément illisible ne doit pas faire croire que ses photos ont disparu.
    if not result.unreadable_dirs:
        with lib.db:
            lib.db.executemany("UPDATE photos SET missing=1 WHERE id=?",
                               [(r["id"],) for p, r in known.items() if p not in seen])
    with lib.db:
        lib.db.executemany("UPDATE photos SET missing=0 WHERE id=?", back)

    workers = max(1, min(6, (os.cpu_count() or 2) - 1))
    queue, pending, since_commit = iter(todo), {}, 0
    with ThreadPoolExecutor(workers) as pool:
        def refill():
            while len(pending) < workers * 3 and not cancelled():
                item = next(queue, None)
                if item is None:
                    return
                pending[pool.submit(analyse, item[0])] = item
        refill()
        try:
            while pending:
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    path, stat = pending.pop(future)
                    info = future.result()
                    _store(lib.db, root, path, stat, info)
                    result.analysed += 1
                    result.errors += info["status"] == "error"
                    since_commit += 1
                    progress(result.analysed, len(todo), os.path.basename(path))
                if since_commit >= 50:
                    lib.db.commit()
                    since_commit = 0
                refill()
        finally:
            lib.db.commit()
    result.cancelled = result.analysed < len(todo)
    return result
