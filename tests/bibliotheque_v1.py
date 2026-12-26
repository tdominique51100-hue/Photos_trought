"""Essai de mise à jour sur la machine Windows : « creer » pose une base 1.0, « verifier » contrôle que tout y est."""
import os
import sqlite3
import sys
from pathlib import Path

path = Path(os.environ["LOCALAPPDATA"]) / "PhotosTrought" / "bibliotheque.db"
if sys.argv[1] == "creer":
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript((Path(__file__).parent / "data" / "schema_v1.sql").read_text(encoding="utf-8"))
    db.execute("INSERT INTO settings VALUES('source', 'C:\\photos')")
    db.execute("INSERT INTO people VALUES(1, 'Marie', 0)")
    db.executemany("INSERT INTO photos(id, root, path, status, thumb) VALUES(?, 'C:\\photos', ?, 'ok', ?)",
                   [(i, f"C:\\photos\\{i}.jpg", b"v") for i in range(1, 2001)])
    db.executemany("INSERT INTO faces(photo_id, emb, crop, score, person_id) VALUES(?, ?, ?, .9, 1)",
                   [(i, b"\0\0\x80\x3f" * 128, b"c") for i in range(1, 2001)])
    db.commit()
else:
    db = sqlite3.connect(path)
    found = (db.execute("PRAGMA user_version").fetchone()[0], db.execute("SELECT name FROM people").fetchall(),
             db.execute("SELECT COUNT(*) FROM thumbs").fetchone()[0],
             db.execute("SELECT COUNT(*) FROM faces WHERE person_id=1").fetchone()[0])
    print(found)
    assert found == (2, [("Marie",)], 2000, 2000)
