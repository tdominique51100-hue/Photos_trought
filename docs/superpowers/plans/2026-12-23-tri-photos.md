# Photos Trought Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Exécution native.

**Goal:** Logiciel Windows installable qui classe un grand dossier de photos par personne et par événement.
**Architecture:** `core/` sans interface (SQLite partagée, une fonction par étape), `ui/` PySide6 par-dessus, traitements longs dans un QThread.
**Tech Stack:** Python 3.13, PySide6, OpenCV, Pillow, pillow-heif, PyInstaller, Inno Setup.
**Spec:** ../specs/2026-12-23-tri-photos-design.md

## Global Constraints
- Un original n'est jamais ouvert en écriture. Aucun accès réseau dans l'application.
- Aucun fichier existant de la destination n'est écrasé.
- Textes de l'interface en français.

## Review Focus (chacun a son test)
1. Original disparu avant une annulation → la copie est conservée.
2. Copie retouchée par l'utilisateur → jamais déplacée ni supprimée.
3. Noms interdits par Windows (`CON`, `a/b`, `Zoé.`) → dossier valide.
4. Image corrompue ou vide → « À vérifier », l'analyse continue.
5. Destination placée dans la source → non analysée.

## Tasks
- [x] 1. `core/library.py`, `core/metadata.py`, `core/geo.py`, `tools/build_geo.py` — base, dates, lieux (`test_metadata.py`)
- [x] 2. `core/faces.py`, `core/scanner.py`, `tools/fetch_models.py` — `scan(lib, root, exclude, progress, cancelled)` (`test_scanner.py`)
- [x] 3. `core/dedupe.py` — `mark_exact(lib, root)`, `find_near(lib, root)` (`test_dedupe.py`)
- [x] 4. `core/people.py` — `assign(lib)`, `rename`, `detach`, `suggest` (`test_people.py`)
- [x] 5. `core/events.py` — `rebuild(lib, root)`, `merge`, `split`, `folder_name` (`test_events.py`)
- [x] 6. `core/planner.py`, `core/organizer.py` — `build_plan`, `execute`, `undo` (`test_organize.py`)
- [x] 7. `ui/` — six écrans (`test_ui.py`, captures vérifiées à l'œil)
- [x] 8. `packaging/`, `.github/workflows/windows.yml` — installation silencieuse, essai complet du `.exe` installé, désinstallation
