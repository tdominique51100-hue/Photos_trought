import shutil
import time

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from conftest import ASTRO
from photos_trought.core.library import Library
from photos_trought.ui.common import STYLE
from photos_trought.ui.window import Window


@pytest.fixture
def win(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(STYLE)
    root = tmp_path / "Photos en vrac"
    root.mkdir()
    im = Image.open(ASTRO)
    shutil.copy(ASTRO, root / "IMG_20230815_142530.jpg")
    shutil.copy(ASTRO, root / "copie.jpg")
    im.resize((300, 300)).save(root / "petite.jpg")
    other = Image.new("RGB", (1024, 512), "gray")
    other.paste(im, (0, 0))
    other.paste(im.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (512, 0))
    other.save(root / "IMG_20230816_100000.jpg")
    lib = Library(tmp_path / "b.db")
    lib.set("source", str(root))
    lib.set("dest", str(tmp_path / "Classées"))
    w = Window(lib)
    w.messages = []
    monkeypatch.setattr(w, "info", w.messages.append)
    monkeypatch.setattr(w, "warn", lambda t: w.messages.append("!" + t))
    monkeypatch.setattr(w, "confirm", lambda t: True)
    w.show()
    yield w
    w.close()
    lib.close()


def wait(w):
    end = time.time() + 60
    while w.task and time.time() < end:
        QApplication.processEvents()
        time.sleep(.01)
    assert w.task is None


def test_whole_journey(win, tmp_path):
    win.pages[0].analyse()
    wait(win)
    assert "4 photos trouvées" in win.messages[-1] and "1 doublon" in win.messages[-1]
    dup, who, where, preview = win.pages[1:]
    assert win.stack.currentWidget() is dup and len(dup.checks) == 2
    dup.validate()
    win.show_page(2)
    assert who.list.count() == 2
    who.save()
    assert win.messages[-1].startswith("!")      # pas de nom vide
    who.name.setText("Eileen")
    who.save()
    assert "Qui est-ce" in who.list.currentItem().text()
    who.name.setText("Jumelle")
    who.save()
    win.show_page(3)
    where.trip.setChecked(True)
    where.place.setText("Crète")
    assert where.result.text().endswith("2023 - Vacances été Crète")
    where.save()
    win.show_page(4)
    preview.organize()
    wait(win)
    assert "2 photos copiées" in win.messages[-1]
    dest = tmp_path / "Classées"
    files = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    assert files[-1] == "Vacances/2023 - Vacances été Crète/IMG_20230816_100000.jpg"
    assert files[0].startswith("Personnes/Eileen/2023/")
    preview.undo()
    wait(win)
    assert not list(dest.iterdir())


def test_missing_source_shows_message(win, tmp_path):
    win.lib.set("source", str(tmp_path / "débranché"))
    win.pages[0].analyse()
    wait(win)
    assert "introuvable" in win.messages[-1]


def test_reopens_where_the_user_stopped(win):
    win.pages[0].analyse()
    wait(win)
    win.show_page(3)
    win.close()
    lib = Library(win.lib.path)
    again = Window(lib)
    assert again.stack.currentWidget() is again.pages[3]
    lib.set("analyse:" + again.root, "0")          # analyse interrompue
    third = Window(lib)
    assert third.stack.currentWidget() is third.pages[0]
    assert third.pages[0].start.text() == "Reprendre l'analyse"
    lib.close()
