"""Style, petits composants et traitement en arrière-plan."""
import threading

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QLabel, QListView, QListWidget, QListWidgetItem, QPushButton

from ..core.library import Library

STYLE = """
* { font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 14px; color: #1f2933; }
QMainWindow, QStackedWidget, QDialog, QMessageBox { background: #f5f6f8; }
#sidebar { background: #22303c; }
#sidebar QLabel { color: #ffffff; }
#sidebar QPushButton { color: #d5dde5; background: transparent; border: none; border-radius: 8px;
  text-align: left; padding: 11px 14px; }
#sidebar QPushButton:hover { background: #2f404f; }
#sidebar QPushButton:checked { background: #0f766e; color: #ffffff; font-weight: 600; }
#sidebar QPushButton:disabled { color: #71808e; }
#title { font-size: 25px; font-weight: 600; }
#hint { color: #52606d; }
#good { color: #0b5f58; font-weight: 600; }
#card { background: #ffffff; border: 1px solid #dde2e7; border-radius: 12px; }
QPushButton { background: #ffffff; border: 1px solid #b8c2cc; border-radius: 8px; padding: 9px 16px; }
QPushButton:hover { background: #eef2f5; }
QPushButton:focus { border: 2px solid #0f766e; padding: 8px 15px; }
QPushButton:disabled { color: #8a97a3; background: #eceff2; }
QPushButton#primary { background: #0f766e; border-color: #0f766e; color: #ffffff; font-weight: 600; }
QPushButton#primary:hover { background: #0b5f58; }
QPushButton#primary:disabled { background: #a9bfbd; border-color: #a9bfbd; color: #ffffff; }
QLineEdit, QDateEdit { background: #ffffff; border: 1px solid #b8c2cc; border-radius: 8px; padding: 9px 11px; }
QLineEdit:focus, QDateEdit:focus { border: 2px solid #0f766e; padding: 8px 10px; }
QListWidget, QTreeWidget { background: #ffffff; border: 1px solid #dde2e7; border-radius: 12px; padding: 6px; outline: none; }
QListWidget::item { border-radius: 8px; padding: 5px; }
QListWidget::item:selected, QTreeWidget::item:selected { background: #cfe9e6; color: #1f2933; }
QTreeWidget::item { padding: 5px 2px; }
QProgressBar { background: #dde2e7; border: none; border-radius: 7px; height: 14px; }
QProgressBar::chunk { background: #0f766e; border-radius: 7px; }
"""


def plural(n, one, many=None):
    number = f"{n:,}".replace(",", "\u202f")
    return f"{number} {one if n < 2 else many or one + 's'}"


def size_text(n):
    for unit in ("octets", "Ko", "Mo", "Go"):
        if n < 1024 or unit == "Go":
            return (f"{n:.0f}" if unit == "octets" else f"{n:.1f}".replace(".", ",")) + f" {unit}"
        n /= 1024


def label(text="", name=None, wrap=True):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


def button(text, slot, primary=False):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    if primary:
        b.setObjectName("primary")
    b.clicked.connect(lambda *_: slot())
    return b


def pixmap(blob):
    pm = QPixmap()
    if blob:
        pm.loadFromData(bytes(blob))
    if pm.isNull():
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.lightGray)
    return pm


class Grid(QListWidget):
    """Grille de vignettes à sélection multiple."""

    def __init__(self, side):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(side, side))
        self.setGridSize(QSize(side + 18, side + 18))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QListWidget.SelectionMode.MultiSelection)

    def add(self, blob, key, tip=""):
        item = QListWidgetItem(QIcon(pixmap(blob)), "")
        item.setData(Qt.ItemDataRole.UserRole, key)
        item.setToolTip(tip)
        self.addItem(item)

    def chosen(self):
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.selectedItems()]


class Task(QThread):
    """Exécute fn(lib, progress, cancelled) avec sa propre connexion à la base."""
    progress = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, db_path, fn, parent=None):
        super().__init__(parent)
        self.db_path, self.fn, self.stop = db_path, fn, threading.Event()

    def run(self):
        lib = None
        try:
            lib = Library(self.db_path)
            result = self.fn(lib, self.progress.emit, self.stop.is_set)
        except Exception as e:
            self.failed.emit(getattr(e, "strerror", None) or str(e) or type(e).__name__)
        else:
            self.succeeded.emit(result)
        finally:
            if lib:
                lib.close()
