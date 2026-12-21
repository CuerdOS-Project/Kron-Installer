"""QComboBox con desplegable dibujado DENTRO de la ventana.

El popup nativo de QComboBox es una ventana aparte (xdg_popup en Wayland,
ventana override-redirect en X11). Con escalas fraccionarias (QT_SCALE_FACTOR
1.25, 1.5...) Qt la coloca mal, sobre todo en Wayland: la posicion local no se
escala y el desplegable sale desplazado. Aqui el desplegable es un widget hijo
de la ventana principal, posicionado con coordenadas logicas, asi que su
posicion no depende de la plataforma ni de la escala.
"""
from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication, QComboBox, QListView


class _PopupView(QListView):
    def __init__(self, owner, parent):
        super().__init__(parent)
        self._owner = owner

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            idx = self.currentIndex()
            if idx.isValid():
                self._owner._choose(idx.row())
            return
        if ev.key() in (Qt.Key_Escape, Qt.Key_Tab, Qt.Key_Backtab):
            self._owner.hidePopup()
            return
        super().keyPressEvent(ev)


class SafeComboBox(QComboBox):
    MAX_VISIBLE = 10

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pop = None
        self._top = None

    # ---- API de QComboBox ----
    def showPopup(self):
        if self._pop is not None and self._pop.isVisible():
            self.hidePopup()
            return
        if self.count() == 0 or not self.isEnabled():
            return
        top = self.window()
        if self._pop is None or self._pop.parent() is not top:
            if self._pop is not None:
                self._pop.deleteLater()
            self._pop = _PopupView(self, top)
            self._pop.setObjectName("comboPopup")
            self._pop.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self._pop.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
            self._pop.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self._pop.setMouseTracking(True)
            self._pop.setFrameShape(QListView.NoFrame)
            self._pop.clicked.connect(lambda i: self._choose(i.row()))
            self._pop.entered.connect(self._pop.setCurrentIndex)
            self._pop.hide()
        pop = self._pop
        self._top = top
        pop.setModel(self.model())
        pop.setRootIndex(self.rootModelIndex())
        pop.setModelColumn(self.modelColumn())
        pop.setFont(self.font())
        pop.setCurrentIndex(self.model().index(max(0, self.currentIndex()), self.modelColumn(), self.rootModelIndex()))

        rows = self.count()
        row_h = max(pop.sizeHintForRow(0), 1)
        visible = min(rows, self.MAX_VISIBLE)
        h = visible * row_h + 2 * pop.frameWidth() + 2
        w = max(self.width(), pop.sizeHintForColumn(0) + 24)

        # Coordenadas LOGICAS relativas a la ventana: no hay conversion nativa.
        below = self.mapTo(top, QPoint(0, self.height()))
        above = self.mapTo(top, QPoint(0, 0))
        x = min(max(0, below.x()), max(0, top.width() - w))
        space_below = top.height() - below.y()
        space_above = above.y()
        if h > space_below and space_above > space_below:
            h = min(h, space_above)
            y = above.y() - h
        else:
            h = min(h, space_below)
            y = below.y()
        pop.setGeometry(x, y, min(w, top.width()), h)
        pop.raise_()
        pop.show()
        pop.setFocus()
        pop.scrollTo(pop.currentIndex(), QAbstractItemView.PositionAtCenter)
        QApplication.instance().installEventFilter(self)

    def hidePopup(self):
        if self._pop is not None and self._pop.isVisible():
            self._pop.hide()
            QApplication.instance().removeEventFilter(self)
            self.setFocus()
            super().hidePopup()

    # ---- interno ----
    def _choose(self, row):
        if row < 0:
            return
        changed = row != self.currentIndex()
        self.hidePopup()
        self.setCurrentIndex(row)
        self.activated.emit(row)
        self.textActivated.emit(self.itemText(row))

    def eventFilter(self, obj, ev):
        t = ev.type()
        pop = self._pop
        if pop is None or not pop.isVisible():
            return False
        if t == QEvent.MouseButtonPress:
            try:
                gp = ev.globalPosition().toPoint()
            except AttributeError:
                gp = ev.globalPos()
            inside_pop = QRect(pop.mapToGlobal(QPoint(0, 0)), pop.size()).contains(gp)
            if not inside_pop:
                over_combo = QRect(self.mapToGlobal(QPoint(0, 0)), self.size()).contains(gp)
                self.hidePopup()
                return over_combo   # el clic sobre el combo solo cierra
        elif t in (QEvent.Resize, QEvent.Move, QEvent.WindowDeactivate) and obj is self._top:
            self.hidePopup()
        elif t == QEvent.Hide and obj is self:
            self.hidePopup()
        return False
