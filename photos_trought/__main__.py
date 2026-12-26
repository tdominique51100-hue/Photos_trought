"""Démarrage. « --auto-test source destination rapport.json » déroule tout le parcours sans l'utilisateur."""
import faulthandler
import json
import multiprocessing
import sys
import tempfile
import traceback
from pathlib import Path


def auto_test(source, dest, report):
    from PySide6.QtWidgets import QApplication

    from photos_trought.core import dedupe, events, organizer, people, planner, scanner
    from photos_trought.core.library import Library
    from photos_trought.ui.window import Window
    out = {}
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            lib = Library(Path(tmp) / "Zoé" / "test.db")
            scan = scanner.scan(lib, source, dest)
            root = str(Path(source).absolute())
            out.update(photos=scan.total, erreurs=scan.errors, doublons=dedupe.mark_exact(lib, root),
                       copies=dedupe.find_near(lib, root))
            dedupe.resolve_all(lib, root)
            people.assign(lib)
            for i, r in enumerate(people.listing(lib, root), 1):
                people.rename(lib, r["id"], f"Personne {i}")
            events.rebuild(lib, root)
            r = organizer.execute(lib, root, dest, planner.build_plan(lib, root))
            out.update(rangees=r.copied, problemes=r.errors)
            lib.set("source", root)
            lib.set("dest", dest)
            app = QApplication([])
            window = Window(lib)
            window.show()
            for i in range(5):
                window.show_page(i)
                app.processEvents()
            window.close()
            lib.close()
            out["ok"] = True
    except Exception:
        out.update(ok=False, trace=traceback.format_exc())
    Path(report).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if out["ok"] else 1


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--auto-test":
        return auto_test(*sys.argv[2:])
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from photos_trought.core.library import Library, default_path
    from photos_trought.ui.common import STYLE
    from photos_trought.ui.window import Window
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    QLocale.setDefault(QLocale(QLocale.Language.French))
    translator = QTranslator(app)
    if translator.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "data" / "icone.ico")))

    library = Library(default_path())

    def crash(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        log = default_path().with_name("erreurs.log")
        with open(log, "a", encoding="utf-8") as f:
            f.write(text + "\n")
        QMessageBox.critical(None, "Photos Trought", f"Une erreur inattendue s'est produite.\n{value}\n\nDétails : {log}")
    sys.excepthook = crash
    faulthandler_log = open(default_path().with_name("erreurs.log"), "a", encoding="utf-8")
    faulthandler.enable(faulthandler_log)
    window = Window(library)
    window.show()
    return app.exec()


if __name__ == "__main__":
    multiprocessing.freeze_support()   # les processus d'analyse relancent ce même programme
    sys.exit(main())
