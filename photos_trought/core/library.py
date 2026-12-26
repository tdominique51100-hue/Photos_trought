"""Base SQLite : tout ce que le logiciel sait des photos. Une instance par fil d'exécution."""
import os
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, name TEXT, ignored INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, root TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '',
  start TEXT, end TEXT, folder TEXT, lat REAL, lon REAL,
  locked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS photos(
  id INTEGER PRIMARY KEY, root TEXT NOT NULL, path TEXT NOT NULL, size INTEGER, mtime REAL, sha TEXT,
  status TEXT NOT NULL, taken TEXT, date_src TEXT, lat REAL, lon REAL, w INTEGER, h INTEGER,
  dhash BLOB, tiny BLOB, thumb BLOB, dup_of INTEGER, event_id INTEGER,
  missing INTEGER NOT NULL DEFAULT 0, UNIQUE(root, path));
CREATE INDEX IF NOT EXISTS photos_sha ON photos(root, sha);
CREATE TABLE IF NOT EXISTS faces(
  id INTEGER PRIMARY KEY, photo_id INTEGER NOT NULL, emb BLOB NOT NULL, crop BLOB, score REAL, person_id INTEGER);
CREATE TABLE IF NOT EXISTS near_groups(id INTEGER PRIMARY KEY, root TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS near_members(group_id INTEGER, photo_id INTEGER, keep INTEGER NOT NULL, PRIMARY KEY(group_id, photo_id));
CREATE TABLE IF NOT EXISTS copies(
  dest TEXT NOT NULL, photo_id INTEGER NOT NULL, src TEXT NOT NULL, rel TEXT NOT NULL,
  sha TEXT, size INTEGER, mtime_ns INTEGER, PRIMARY KEY(dest, photo_id));
CREATE TABLE IF NOT EXISTS thumbs(photo_id INTEGER PRIMARY KEY, jpeg BLOB);
"""
VERSION = 2
# Ces index contiennent tout ce que lisent les écrans : les images des visages ne sont plus parcourues pour compter.
INDEXES = ("CREATE INDEX IF NOT EXISTS faces_photo2 ON faces(photo_id, person_id)",
           "CREATE INDEX IF NOT EXISTS faces_person2 ON faces(person_id, score, photo_id)",
           "CREATE INDEX IF NOT EXISTS photos_event ON photos(event_id)",
           "DROP INDEX IF EXISTS faces_photo", "DROP INDEX IF EXISTS faces_person")
# photos.thumb ne sert plus que dans une base 1.0 pas encore convertie.
THUMB = "COALESCE((SELECT jpeg FROM thumbs WHERE photo_id=p.id), p.thumb)"


def default_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.local/share")
    return Path(base) / "PhotosTrought" / "bibliotheque.db"


class Library:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        if self.needs_upgrade() and not self.one("SELECT 1 FROM photos LIMIT 1"):
            self.upgrade()

    def needs_upgrade(self) -> bool:
        return self.one("PRAGMA user_version")[0] < VERSION

    def upgrade(self, progress=lambda done, total, text: None, cancelled=lambda: False):
        """Convertit une base 1.0 : sort les vignettes de la table des photos, que chaque clic réécrivait.

        Procède par petits lots validés un par un : une interruption ne perd rien et la suite reprend au même endroit.
        """
        text = "Tes noms, tes lieux et tes photos déjà analysées sont conservés."
        total, last = self.one("SELECT COALESCE(MAX(id), 0) FROM photos")[0], 0
        while last < total:
            if cancelled():
                return
            progress(last, total, text)
            with self.db:
                span = (last, last + 500)
                self.db.execute("""INSERT OR REPLACE INTO thumbs SELECT id, thumb FROM photos
                                   WHERE id>? AND id<=? AND thumb IS NOT NULL""", span)
                self.db.execute("UPDATE photos SET thumb=NULL WHERE id>? AND id<=? AND thumb IS NOT NULL", span)
            last += 500
        progress(0, 0, text)
        with self.db:
            for sql in INDEXES:
                self.db.execute(sql)
            self.db.execute(f"PRAGMA user_version={VERSION}")

    def analysis_done(self, root) -> bool:
        """Faux si l'analyse de ce dossier a été interrompue."""
        state = self.get("analyse:" + root)
        if state:
            return state == "1"
        # Base 1.0 : une analyse interrompue laisse des visages sans personne.
        return bool(self.one("SELECT 1 FROM photos WHERE root=?", root)) and not self.one(
            """SELECT 1 FROM faces f JOIN photos p ON p.id=f.photo_id
               WHERE f.person_id IS NULL AND p.root=? AND p.missing=0 AND p.dup_of IS NULL""", root)

    def q(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def run(self, sql, *args):
        """Écrit et valide aussitôt ; à éviter dans une boucle."""
        with self.db:
            return self.db.execute(sql, args)

    def get(self, key, default=""):
        row = self.one("SELECT value FROM settings WHERE key=?", key)
        return row[0] if row else default

    def set(self, key, value):
        self.run("INSERT OR REPLACE INTO settings VALUES(?,?)", key, value)

    def close(self):
        self.db.close()


# Photos réellement à classer : présentes, sans les doublons identiques ni les copies écartées.
ACTIVE = """p.missing=0 AND p.dup_of IS NULL AND NOT EXISTS(
  SELECT 1 FROM near_members m JOIN near_groups g ON g.id=m.group_id
  WHERE m.photo_id=p.id AND g.resolved=1 AND m.keep=0)"""
