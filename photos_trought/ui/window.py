"""Fenêtre principale : étapes à gauche, écran courant à droite."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..core import people
from .common import Task, button, label
from .pages import DuplicatesPage, EventsPage, HomePage, PeoplePage, PreviewPage

STEPS = ("1. Choisir", "2. Doublons", "3. Qui est-ce ?", "4. Où était-ce ?", "5. Aperçu et rangement")


class Window(QMainWindow):
    def __init__(self, lib):
        super().__init__()
        self.lib, self.task = lib, None
        self.setWindowTitle("Photos Trought")
        self.resize(1200, 780)
        self.setMinimumSize(980, 640)
        self.stack = QStackedWidget()
        self.pages = [cls(self) for cls in (HomePage, DuplicatesPage, PeoplePage, EventsPage, PreviewPage)]
        for p in self.pages:
            self.stack.addWidget(p)
        self.busy = self._busy_page()
        self.stack.addWidget(self.busy)

        side = QFrame(objectName="sidebar")
        side.setFixedWidth(226)
        box = QVBoxLayout(side)
        box.setContentsMargins(12, 24, 12, 18)
        box.setSpacing(6)
        brand = label("Photos Trought")
        brand.setStyleSheet("font-size: 19px; font-weight: 600; padding: 0 8px 14px 8px;")
        box.addWidget(brand)
        self.steps = []
        for i, text in enumerate(STEPS):
            b = QPushButton(text, checkable=True)
            b.clicked.connect(lambda *_, i=i: self.show_page(i))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.steps.append(b)
            box.addWidget(b)
        box.addStretch()
        center = QWidget()
        line = QHBoxLayout(center)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        line.addWidget(side)
        line.addWidget(self.stack, 1)
        self.setCentralWidget(center)
        self.show_page(0)

    @property
    def root(self):
        return self.lib.get("source")

    @property
    def dest(self):
        return self.lib.get("dest")

    def _busy_page(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(90, 0, 90, 0)
        box.setSpacing(16)
        self.busy_title, self.busy_text = label("", "title"), label("", "hint")
        self.bar = QProgressBar(textVisible=False)
        self.stop = button("Interrompre", self.cancel)
        box.addStretch()
        for w in (self.busy_title, self.bar, self.busy_text):
            box.addWidget(w)
        box.addWidget(self.stop, 0, Qt.AlignmentFlag.AlignLeft)
        box.addStretch()
        return page

    def count_photos(self):
        return self.lib.one("SELECT COUNT(*) FROM photos WHERE root=? AND missing=0", self.root)[0]

    def todo(self):
        """Nombre d'éléments en attente pour chaque étape."""
        root = self.root
        return [0, self.lib.one("SELECT COUNT(*) FROM near_groups WHERE root=? AND resolved=0", root)[0],
                sum(not r["name"] and not r["ignored"] for r in people.listing(self.lib, root)),
                self.lib.one("""SELECT COUNT(*) FROM events e WHERE root=? AND locked=0
                                AND EXISTS(SELECT 1 FROM photos WHERE event_id=e.id)""", root)[0], 0]

    def next_todo(self, start):
        todo = self.todo()
        return next((i for i in range(start, 4) if todo[i]), 4)

    def update_steps(self):
        ready, todo = bool(self.count_photos()), self.todo()
        for i, b in enumerate(self.steps):
            b.setText(STEPS[i] + (f"  ({todo[i]})" if todo[i] else ""))
            b.setEnabled(self.task is None and (i == 0 or ready))

    def show_page(self, i):
        self.stack.setCurrentIndex(i)
        for k, b in enumerate(self.steps):
            b.setChecked(k == i)
        self.update_steps()
        self.pages[i].refresh()

    def run_task(self, title, fn, on_done):
        self.busy_title.setText(title)
        self.busy_text.setText("Préparation…")
        self.bar.setRange(0, 0)
        self.stop.setEnabled(True)
        self.stop.setText("Interrompre")
        origin = self.stack.currentIndex()
        self.stack.setCurrentWidget(self.busy)
        self.task = Task(self.lib.path, fn, self)
        self.update_steps()
        self.task.progress.connect(self.on_progress)
        outcome = {}
        self.task.succeeded.connect(lambda r: outcome.update(result=r))
        self.task.failed.connect(lambda message: outcome.update(error=message))

        def finished():
            self.task = None
            if "error" in outcome or "result" not in outcome:
                self.show_page(origin)
                self.warn(outcome.get("error", "Le traitement s'est arrêté."))
            else:
                on_done(outcome["result"])
        self.task.finished.connect(finished)
        self.task.start()

    def on_progress(self, done, total, text):
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        self.busy_text.setText(f"{done} sur {total} · {text}" if total else text)

    def cancel(self):
        if self.task:
            self.task.stop.set()
            self.stop.setEnabled(False)
            self.stop.setText("Arrêt en cours…")

    def closeEvent(self, event):
        if self.task:
            self.task.stop.set()
            self.task.wait()
        event.accept()

    def _box(self, icon, text, buttons=QMessageBox.StandardButton.Ok):
        box = QMessageBox(icon, "Photos Trought", text, buttons, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        return box

    def info(self, text):
        self._box(QMessageBox.Icon.Information, text).exec()

    def warn(self, text):
        self._box(QMessageBox.Icon.Warning, text).exec()

    def confirm(self, text):
        box = self._box(QMessageBox.Icon.Question, text, QMessageBox.StandardButton.NoButton)
        yes = box.addButton("Oui", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Non", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes
