"""Les écrans, dans l'ordre du parcours. Chaque page a un refresh() appelé à l'affichage."""
import os
from collections import Counter, defaultdict
from datetime import datetime

from PySide6.QtCore import QDate, QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QCompleter, QDateEdit, QFileDialog, QFrame, QHBoxLayout,
                               QLineEdit, QListWidget, QListWidgetItem, QRadioButton, QScrollArea,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..core import dedupe, events, geo, organizer, people, planner, scanner
from ..core.library import THUMB
from .common import Grid, button, label, pixmap, plural, size_text

ROLE = Qt.ItemDataRole.UserRole


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class Page(QWidget):
    def __init__(self, win, title, hint):
        super().__init__()
        self.win, self.lib = win, win.lib
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(32, 26, 32, 26)
        self.body.setSpacing(14)
        self.body.addWidget(label(title, "title"))
        self.hint = label(hint, "hint")
        self.body.addWidget(self.hint)

    def row(self, *widgets, parent=None):
        """Ligne de composants ; None ajoute un espace extensible."""
        line = QHBoxLayout()
        line.setSpacing(10)
        for w in widgets:
            line.addStretch() if w is None else line.addWidget(w)
        (self.body if parent is None else parent).addLayout(line)
        return line

    def refresh(self):
        pass


class HomePage(Page):
    def __init__(self, win):
        super().__init__(win, "Choisir les photos", "Tes photos d'origine ne sont jamais modifiées : "
                         "le classement est fait avec des copies, dans un nouveau dossier.")
        self.source, self.dest = QLineEdit(win.root), QLineEdit(self.lib.get("dest"))
        for title, field, choose in (("Dossier à trier", self.source, self.pick_source),
                                     ("Dossier où créer le classement", self.dest, self.pick_dest)):
            card = QFrame(objectName="card")
            box = QVBoxLayout(card)
            box.setContentsMargins(18, 14, 18, 16)
            box.addWidget(label(title))
            field.setReadOnly(True)
            field.setPlaceholderText("Aucun dossier choisi")
            field.setAccessibleName(title)
            self.row(field, button("Parcourir…", choose), parent=box)
            self.body.addWidget(card)
        self.state = label("", "good")
        self.body.addWidget(self.state)
        self.start = button("Analyser les photos", self.analyse, True)
        self.row(self.start, None)
        self.body.addStretch()
        self.body.addWidget(label("Tout se passe sur cet ordinateur : aucune photo n'est envoyée sur Internet. "
                                  "Lieux : GeoNames (CC BY 4.0).", "hint"))

    def pick_source(self):
        path = QFileDialog.getExistingDirectory(self, "Dossier à trier", self.source.text())
        if path:
            path = os.path.abspath(path)
            self.source.setText(path)
            if not self.dest.text():
                self.dest.setText(path.rstrip("\\/") + " - classées" if os.path.dirname(path) != path else "")
            self.save()

    def pick_dest(self):
        path = QFileDialog.getExistingDirectory(self, "Dossier où créer le classement", self.dest.text())
        if path:
            self.dest.setText(os.path.abspath(path))
            self.save()

    def save(self):
        self.lib.set("source", self.source.text())
        self.lib.set("dest", self.dest.text())
        self.win.update_steps()
        self.refresh()

    def refresh(self):
        self.start.setEnabled(bool(self.source.text() and self.dest.text()))
        n = self.win.count_photos()
        done = plural(n, "photo déjà analysée", "photos déjà analysées")
        if not n:
            self.start.setText("Analyser les photos")
            self.state.setText("")
        elif self.lib.analysis_done(self.win.root):
            self.start.setText("Chercher de nouvelles photos")
            self.state.setText(f"{done}. Seules les nouvelles photos seront traitées.")
        else:
            self.start.setText("Reprendre l'analyse")
            self.state.setText(f"L'analyse n'était pas terminée : {done}. Elles ne seront pas refaites.")

    def analyse(self):
        root, dest = self.win.root, self.dest.text()
        try:
            organizer.check_destination(root, dest)
        except ValueError as e:
            return self.win.warn(str(e))

        def work(lib, progress, cancelled):
            lib.set("analyse:" + root, "0")
            result = scanner.scan(lib, root, dest, progress, cancelled)
            if not result.cancelled:
                progress(0, 0, "Recherche des doublons…")
                result.exact = dedupe.mark_exact(lib, root)
                dedupe.find_near(lib, root, cancelled)
                people.assign(lib, progress, cancelled)
                progress(0, 0, "Recherche des périodes…")
                events.rebuild(lib, root)
                result.cancelled = cancelled()
                if not result.cancelled:
                    lib.set("analyse:" + root, "1")
            return result
        self.win.run_task("Analyse des photos", work, self.analysed)

    def analysed(self, r):
        self.win.update_steps()
        if r.cancelled:
            self.win.show_page(0)
            self.win.info("Analyse interrompue. Relance-la quand tu veux : elle reprendra où elle s'est arrêtée.")
            return
        lines = [plural(r.total, "photo trouvée", "photos trouvées") + "."]
        if r.exact:
            lines.append(plural(r.exact, "doublon identique écarté", "doublons identiques écartés") + ".")
        if r.errors:
            lines.append(plural(r.errors, "photo illisible, à retrouver", "photos illisibles, à retrouver") + " dans « À vérifier ».")
        if r.unsupported:
            lines.append(plural(r.unsupported, "vidéo ou fichier RAW laissé", "vidéos ou fichiers RAW laissés") + " de côté.")
        if r.unreadable_dirs:
            lines.append("Dossiers inaccessibles : " + ", ".join(r.unreadable_dirs[:5]))
        self.win.show_page(self.win.next_todo(1))
        self.win.info("\n".join(lines))


class DuplicatesPage(Page):
    def __init__(self, win):
        super().__init__(win, "Copies presque identiques", "Même photo en plusieurs tailles ou qualités. Coche celles à garder ; "
                         "la meilleure l'est déjà. Les doublons strictement identiques sont écartés tout seuls.")
        self.status = label("", "good")
        self.body.addWidget(self.status)
        self.area = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        self.area.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.body.addWidget(self.area, 1)
        self.valid = button("Valider et passer au suivant", self.validate, True)
        self.both = button("Tout garder", lambda: self.validate(True))
        self.every = button("Valider tous les groupes restants", self.validate_all)
        self.next = button("Continuer", lambda: self.win.show_page(self.win.next_todo(2)), True)
        self.row(self.valid, self.both, None, self.every, self.next)
        self.group, self.checks = None, {}

    def refresh(self):
        groups = self.lib.q("SELECT id FROM near_groups WHERE root=? AND resolved=0 ORDER BY id", self.win.root)
        self.group, self.checks = (groups[0][0] if groups else None), {}
        for w in (self.valid, self.both, self.every):
            w.setVisible(bool(groups))
        self.next.setVisible(not groups)
        self.status.setText(plural(len(groups), "groupe à vérifier", "groupes à vérifier") if groups else "Rien à vérifier ici.")
        inside = QWidget()
        line = QHBoxLayout(inside)
        line.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        for p in self.lib.q(f"""SELECT p.*, {THUMB} preview, m.keep FROM near_members m JOIN photos p ON p.id=m.photo_id
                               WHERE m.group_id=? ORDER BY m.keep DESC, p.w*p.h DESC""", self.group or 0):
            card = QFrame(objectName="card")
            card.setFixedWidth(276)
            box = QVBoxLayout(card)
            image = label()
            image.setPixmap(pixmap(p["preview"]))
            image.setAlignment(Qt.AlignmentFlag.AlignCenter)
            image.setFixedHeight(244)
            box.addWidget(image)
            check = QCheckBox("Garder cette photo")
            check.setChecked(bool(p["keep"]))
            self.checks[p["id"]] = check
            box.addWidget(check)
            box.addWidget(label(f"{p['w']} × {p['h']} pixels · {size_text(p['size'])}"))
            # Des espaces invisibles permettent de couper les longs chemins.
            box.addWidget(label(os.path.relpath(p["path"], self.win.root).replace(os.sep, os.sep + "\u200b").replace("_", "_\u200b"), "hint"))
            box.addWidget(button("Ouvrir", lambda path=p["path"]: open_path(path)))
            line.addWidget(card)
        self.area.setWidget(inside)

    def validate(self, everything=False):
        keep = [i for i, c in self.checks.items() if everything or c.isChecked()]
        if not keep:
            return self.win.warn("Coche au moins une photo à garder.")
        dedupe.resolve(self.lib, self.group, keep)
        self.done()

    def validate_all(self):
        if self.win.confirm("Garder uniquement la meilleure photo de chaque groupe restant ?\n"
                            "Tes originaux restent de toute façon dans leur dossier."):
            dedupe.resolve_all(self.lib, self.win.root)
            self.done()

    def done(self):
        self.win.update_steps()
        self.refresh()


class PeoplePage(Page):
    MAX_FACES = 80

    def __init__(self, win):
        super().__init__(win, "Qui est-ce ?", "Écris le nom une seule fois : toutes les photos de cette personne suivront. "
                         "Double-clique sur un visage pour voir la photo entière.")
        line = QHBoxLayout()
        line.setSpacing(18)
        self.body.addLayout(line, 1)
        self.list = QListWidget()
        self.list.setIconSize(QSize(52, 52))
        self.list.setFixedWidth(280)
        self.list.setUniformItemSizes(True)
        self.list.currentItemChanged.connect(lambda *_: self.show_person())
        # Des milliers de personnes possibles : seuls les portraits visibles sont chargés.
        self.portraits = QTimer(self, singleShot=True, interval=30)
        self.portraits.timeout.connect(self.load_portraits)
        self.list.verticalScrollBar().valueChanged.connect(lambda *_: self.portraits.start())
        self.list.verticalScrollBar().rangeChanged.connect(lambda *_: self.portraits.start())
        line.addWidget(self.list)
        right = QVBoxLayout()
        right.setSpacing(12)
        line.addLayout(right, 1)
        self.name = QLineEdit(placeholderText="Nom de cette personne", maxLength=60)
        self.name.setAccessibleName("Nom de cette personne")
        self.name.returnPressed.connect(self.save)
        self.save_button = button("Enregistrer", self.save, True)
        self.row(self.name, self.save_button, parent=right)
        self.guess = button("", self.accept_guess)
        self.skip = button("Inconnu, à ignorer", self.ignore)
        self.row(self.guess, self.skip, None, parent=right)
        self.count = label("", "hint")
        right.addWidget(self.count)
        self.faces = Grid(96)
        self.faces.itemDoubleClicked.connect(self.open_face)
        self.faces.itemSelectionChanged.connect(self.selection)
        right.addWidget(self.faces, 1)
        self.separate = button("Ce n'est pas la même personne : séparer les visages choisis", self.detach)
        self.row(self.separate, None, button("Continuer", lambda: self.win.show_page(3), True), parent=right)
        blank = pixmap(None).scaled(52, 52)
        blank.fill(Qt.GlobalColor.transparent)
        self.blank = QIcon(blank)
        self.icons, self.named, self.guessed = {}, None, None

    def load_portraits(self):
        i = self.list.indexAt(self.list.viewport().rect().topLeft() + QPoint(8, 8)).row()
        for row in range(max(i, 0), min(max(i, 0) + 30, self.list.count())):
            item = self.list.item(row)
            pid = item.data(ROLE)
            if pid not in self.icons:
                self.icons[pid] = QIcon(pixmap(people.portrait(self.lib, pid)))
            item.setIcon(self.icons[pid])

    def refresh(self, select=None, row=None):
        if row is None:   # arrivée sur l'écran : les visages ont pu changer depuis
            self.named, self.icons, row = None, {}, 0
        rows = people.listing(self.lib, self.win.root)
        self.list.blockSignals(True)
        self.list.clear()
        target = min(row, len(rows) - 1)
        for i, r in enumerate(rows):
            text = r["name"] or ("Ignoré" if r["ignored"] else "Qui est-ce ?")
            item = QListWidgetItem(self.icons.get(r["id"], self.blank), f"{text}\n{plural(r['n'], 'photo')}")
            item.setData(ROLE, r["id"])
            self.list.addItem(item)
            if r["id"] == select:
                target = i
        self.list.setCurrentRow(target)
        self.list.blockSignals(False)
        names = [r["name"] for r in rows if r["name"]]
        completer = QCompleter(names, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.name.setCompleter(completer)
        self.portraits.start()
        self.show_person()

    def current(self):
        item = self.list.currentItem()
        return item.data(ROLE) if item else None

    def show_person(self):
        pid = self.current()
        person = self.lib.one("SELECT * FROM people WHERE id=?", pid) if pid else None
        self.faces.clear()
        self.guess.hide()
        for w in (self.name, self.save_button, self.skip):
            w.setEnabled(bool(person))
        self.selection()
        if not person:
            self.name.clear()
            self.count.setText("Aucun visage trouvé dans ces photos.")
            return
        self.name.setText(person["name"] or "")
        self.skip.setVisible(not person["name"] and not person["ignored"])
        rows = self.lib.q("""SELECT f.id, p.path FROM faces f JOIN photos p ON p.id=f.photo_id
            WHERE f.person_id=? AND p.root=? AND p.missing=0 AND p.dup_of IS NULL ORDER BY f.score DESC""", pid, self.win.root)
        for r in rows[:self.MAX_FACES]:
            self.faces.add(self.lib.one("SELECT crop FROM faces WHERE id=?", r["id"])[0], r["id"], r["path"])
        self.count.setText(plural(len(rows), "visage regroupé", "visages regroupés") +
                           (f", les {self.MAX_FACES} plus nets sont affichés." if len(rows) > self.MAX_FACES else "."))
        if not person["name"] and not person["ignored"]:
            if self.named is None:
                self.named = people.named_centroids(self.lib)
            self.guessed = people.suggest(self.lib, pid, self.named)
            if self.guessed:
                self.guess.setText(f"C'est {self.guessed} ?  Oui".replace("&", "&&"))
                self.guess.show()
        self.name.setFocus()

    def selection(self):
        n = len(self.faces.selectedItems())
        self.separate.setEnabled(0 < n < self.faces.count())

    def _after(self, was_unknown, pid, *changed):
        """Après un nom donné, passe à l'inconnu suivant ; après une correction, reste sur la personne."""
        for i in changed:   # seules les personnes touchées sont recalculées
            self.icons.pop(i, None)
            person = self.lib.one("SELECT name FROM people WHERE id=?", i)
            if self.named is not None:
                self.named.pop(i, None)
                if person and person["name"]:
                    self.named[i] = person["name"], people.centroid(self.lib, i)
        self.win.update_steps()
        self.refresh(None if was_unknown else pid, max(0, self.list.currentRow()) if was_unknown else 0)

    def save(self, name=None):
        pid = self.current()
        if not pid:
            return
        name = self.name.text() if name is None else name
        old = self.lib.one("SELECT name FROM people WHERE id=?", pid)["name"]
        if not name.strip() and not old:
            return self.win.warn("Écris un nom, ou choisis « Inconnu, à ignorer ».")
        final = people.rename(self.lib, pid, name)
        self._after(not old, final, pid, final)

    def accept_guess(self):
        self.save(self.guessed)

    def ignore(self):
        pid = self.current()
        people.ignore(self.lib, pid)
        self._after(True, None, pid)

    def detach(self):
        pid = self.current()
        new = people.detach(self.lib, self.faces.chosen())
        self._after(False, new, pid, new)

    def open_face(self, item):
        open_path(item.toolTip())


class EventsPage(Page):
    MAX_PHOTOS = 120

    def __init__(self, win):
        super().__init__(win, "Où était-ce ?", "Les photos à plusieurs sont réunies par période. Indique le lieu, puis valide. "
                         "Les photos seules prises pendant des vacances les rejoignent.")
        line = QHBoxLayout()
        line.setSpacing(18)
        self.body.addLayout(line, 1)
        left = QVBoxLayout()
        line.addLayout(left)
        self.list = QListWidget()
        self.list.setFixedWidth(310)
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.currentItemChanged.connect(lambda *_: self.show_event())
        self.list.itemSelectionChanged.connect(self.selection)
        left.addWidget(self.list, 1)
        self.merge_button = button("Réunir les périodes choisies", self.merge)
        self.merge_button.setToolTip("Garde Ctrl enfoncé pour choisir plusieurs périodes.")
        left.addWidget(self.merge_button)
        right = QVBoxLayout()
        right.setSpacing(12)
        line.addLayout(right, 1)
        self.when = label("")
        right.addWidget(self.when)
        self.trip, self.family = QRadioButton("Vacances"), QRadioButton("Famille")
        self.kinds = QButtonGroup(self)
        for b in (self.trip, self.family):
            self.kinds.addButton(b)
            b.toggled.connect(self.preview)
        self.row(self.trip, self.family, None, parent=right)
        self.place = QLineEdit(maxLength=60)
        self.place.setAccessibleName("Lieu ou nom de l'événement")
        self.place.textChanged.connect(self.preview)
        self.place.returnPressed.connect(self.save)
        self.save_button = button("Valider", self.save, True)
        self.row(self.place, self.save_button, parent=right)
        self.chips = QHBoxLayout()
        right.addLayout(self.chips)
        self.know = QCheckBox("Je connais la date, même approximative :")
        self.date = QDateEdit(QDate(2000, 7, 1), displayFormat="dd/MM/yyyy", calendarPopup=True)
        self.know.toggled.connect(self.date.setEnabled)
        self.know.toggled.connect(self.preview)
        self.date.dateChanged.connect(self.preview)
        self.row(self.know, self.date, None, parent=right)
        self.result = label("", "good")
        right.addWidget(self.result)
        self.photos = Grid(120)
        self.photos.itemDoubleClicked.connect(lambda i: open_path(i.toolTip()))
        self.photos.itemSelectionChanged.connect(self.selection)
        right.addWidget(self.photos, 1)
        self.split_button = button("Mettre les photos choisies dans une autre période", self.split)
        self.row(self.split_button, None, button("Continuer", lambda: self.win.show_page(4), True), parent=right)
        self.event = None

    def refresh(self, select=None, row=None):
        if row is None:   # arrivée sur l'écran ; ensuite, chaque clic ne touche que sa période
            events.rebuild(self.lib, self.win.root)
            row = 0
        rows = events.listing(self.lib, self.win.root)
        self.list.blockSignals(True)
        self.list.clear()
        target = min(row, len(rows) - 1)
        for i, e in enumerate(rows):
            item = QListWidgetItem(f"{'✓ ' if e['locked'] else ''}{events.folder_name(e)}\n{plural(e['n'], 'photo')}"
                                   + ("" if e["locked"] else " · à valider"))
            item.setData(ROLE, e["id"])
            self.list.addItem(item)
            if e["id"] == select:
                target = i
        self.list.setCurrentRow(target)
        self.list.blockSignals(False)
        labels = sorted({e["label"] for e in rows if e["label"]})
        completer = QCompleter(labels, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.place.setCompleter(completer)
        self.win.update_steps()
        self.show_event()

    def show_event(self):
        item = self.list.currentItem()
        self.event = e = self.lib.one("SELECT * FROM events WHERE id=?", item.data(ROLE)) if item else None
        self.photos.clear()
        while self.chips.count():
            old = self.chips.takeAt(0).widget()
            if old:
                old.deleteLater()
        undated = bool(e and (not e["start"] or e["folder"]))
        self.know.setVisible(undated)
        self.date.setVisible(undated)
        for w in (self.place, self.save_button, self.trip, self.family):
            w.setEnabled(bool(e))
        self.selection()
        if not e:
            self.when.setText("Aucune photo de groupe dans ce dossier.")
            self.place.clear()
            self.result.clear()
            return
        if e["start"] and not e["folder"]:
            a, b = (datetime.fromisoformat(e[k]).strftime("%d/%m/%Y") for k in ("start", "end"))
            self.when.setText(f"Le {a}" if a == b else f"Du {a} au {b}")
        else:
            self.when.setText(f"Photos sans date, dans « {os.path.basename(e['folder'] or '')} »")
            self.know.setChecked(bool(e["start"]))
            self.date.setEnabled(bool(e["start"]))
            if e["start"]:
                self.date.setDate(QDate.fromString(e["start"][:10], "yyyy-MM-dd"))
        (self.trip if e["kind"] == events.VACANCES else self.family).setChecked(True)
        self.place.setText(e["label"])
        for name in geo.places(e["lat"], e["lon"]) if e["lat"] is not None else []:
            self.chips.addWidget(button(name.replace("&", "&&"), lambda n=name: self.place.setText(n)))
        self.chips.addStretch()
        rows = events.members(self.lib, e["id"])
        for p in rows[:self.MAX_PHOTOS]:
            self.photos.add(p["thumb"], p["id"], p["path"])
        self.preview()
        self.place.setFocus()

    def form(self):
        kind = events.VACANCES if self.trip.isChecked() else events.FAMILLE
        # isHidden et non isVisible : la page peut ne pas être affichée.
        start = self.date.date().toString("yyyy-MM-dd") if not self.know.isHidden() and self.know.isChecked() else None
        return kind, self.place.text(), start

    def preview(self, *_):
        if not self.event:
            return
        kind, text, start = self.form()
        trip = kind == events.VACANCES
        self.place.setPlaceholderText("Lieu : Crète, Bretagne…" if trip else "Lieu ou occasion : Noël chez Mamie…")
        e = dict(self.event) | {"kind": kind, "label": " ".join(text.split())}
        if start:
            e |= {"start": start, "end": start}
        elif e["folder"]:
            e |= {"start": None, "end": None}
        self.result.setText(f"Dossier : {kind} \u203a {planner.safe_name(events.folder_name(e))}")

    def selection(self):
        n = len(self.photos.selectedItems())
        self.split_button.setEnabled(0 < n < self.photos.count())
        self.merge_button.setEnabled(len(self.list.selectedItems()) > 1)

    def save(self):
        if not self.event:
            return
        kind, text, start = self.form()
        was_locked, row = self.event["locked"], self.list.currentRow()
        if self.event["folder"] and not start:
            self.lib.run("UPDATE events SET start=NULL, end=NULL WHERE id=?", self.event["id"])
        events.save(self.lib, self.event["id"], kind, text, start)
        self.refresh(self.event["id"] if was_locked else None, row)

    def merge(self):
        self.refresh(events.merge(self.lib, [i.data(ROLE) for i in self.list.selectedItems()]), 0)

    def split(self):
        try:
            self.refresh(events.split(self.lib, self.event["id"], self.photos.chosen()), 0)
        except ValueError as e:
            self.win.warn(str(e))


class PreviewPage(Page):
    def __init__(self, win):
        super().__init__(win, "Aperçu et rangement", "Voici les dossiers qui seront créés. Rien n'est écrit avant de cliquer sur « Ranger ».")
        self.summary = label("", "good")
        self.body.addWidget(self.summary)
        line = QHBoxLayout()
        line.setSpacing(18)
        self.body.addLayout(line, 1)
        self.tree = QTreeWidget(columnCount=2)
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumWidth(380)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, self.tree.header().ResizeMode.ResizeToContents)
        self.tree.currentItemChanged.connect(lambda *_: self.show_folder())
        line.addWidget(self.tree, 1)
        self.photos = Grid(120)
        self.photos.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.photos.itemDoubleClicked.connect(lambda i: open_path(i.toolTip()))
        line.addWidget(self.photos, 1)
        self.go = button("Ranger", self.organize, True)
        self.back = button("Annuler le rangement", self.undo)
        self.open = button("Ouvrir le dossier", lambda: open_path(self.win.dest))
        self.row(self.go, self.open, None, self.back)
        self.plan, self.folders = {}, {}

    def refresh(self):
        root, dest = self.win.root, self.win.dest
        events.rebuild(self.lib, root)
        self.win.update_steps()
        self.plan = planner.build_plan(self.lib, root)
        self.folders = defaultdict(list)
        for pid, folder in self.plan.items():
            self.folders[folder].append(pid)
        totals = Counter()
        for folder, ids in self.folders.items():
            parts = folder.split("/")
            for i in range(len(parts)):
                totals["/".join(parts[:i + 1])] += len(ids)
        self.tree.clear()
        nodes = {}
        for path in sorted(totals, key=str.casefold):
            parent, _, name = path.rpartition("/")
            node = QTreeWidgetItem([name, f"{totals[path]:,}".replace(",", "\u202f")])
            node.setData(0, ROLE, path)
            nodes[path] = node
            nodes[parent].addChild(node) if parent else self.tree.addTopLevelItem(node)
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setExpanded(True)
        need = organizer.space_needed(self.lib, self.plan, dest)
        text = f"{plural(len(self.plan), 'photo à ranger', 'photos à ranger')} dans {plural(len(self.folders), 'dossier')}."
        if need:
            text += f" Place nécessaire : {size_text(need)}, disponible : {size_text(organizer.free_space(dest))}."
        self.summary.setText(text)
        self.go.setEnabled(bool(self.plan))
        self.back.setVisible(bool(organizer.has_copies(self.lib, root, dest)))
        self.open.setVisible(os.path.isdir(dest))
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))

    def show_folder(self):
        self.photos.clear()
        item = self.tree.currentItem()
        if not item:
            return
        path = item.data(0, ROLE)
        ids = [p for f, group in self.folders.items() if f == path or f.startswith(path + "/") for p in group][:60]
        for r in self.lib.q(f"SELECT {THUMB} thumb, p.id, p.path FROM photos p WHERE p.id IN ({','.join('?' * len(ids))}) ORDER BY taken", *ids):
            self.photos.add(r["thumb"], r["id"], r["path"])

    def organize(self):
        root, dest, plan = self.win.root, self.win.dest, self.plan
        self.win.run_task("Rangement des photos",
                          lambda lib, progress, cancelled: organizer.execute(lib, root, dest, plan, progress, cancelled),
                          lambda r: self.finished(r, "Rangement interrompu. Clique sur « Ranger » pour continuer."
                                                  if r.cancelled else "Rangement terminé."))

    def undo(self):
        if not self.win.confirm("Supprimer les copies créées dans le dossier de classement ?\n"
                                "Tes photos d'origine ne sont pas touchées."):
            return
        root, dest = self.win.root, self.win.dest
        self.win.run_task("Annulation du rangement",
                          lambda lib, progress, cancelled: organizer.undo(lib, root, dest, progress, cancelled),
                          lambda r: self.finished(r, "Annulation interrompue." if r.cancelled else "Rangement annulé."))

    def finished(self, r, title):
        lines = [title]
        for n, one, many in ((r.copied, "photo copiée", "photos copiées"), (r.moved, "photo reclassée", "photos reclassées"),
                             (r.unchanged, "photo déjà en place", "photos déjà en place"),
                             (r.removed, "copie retirée", "copies retirées"),
                             (r.kept_modified, "copie que tu as modifiée, laissée en place", "copies que tu as modifiées, laissées en place"),
                             (r.kept_no_original, "copie conservée, car l'original a disparu", "copies conservées, car l'original a disparu")):
            if n:
                lines.append("• " + plural(n, one, many))
        if r.errors:
            lines.append("\n" + plural(len(r.errors), "problème") + " :")
            lines += [f"• {os.path.basename(p)} : {e}" for p, e in r.errors[:8]]
        self.win.show_page(4)
        (self.win.warn if r.errors else self.win.info)("\n".join(lines))
