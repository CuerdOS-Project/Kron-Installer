"""Página del modo «Equilibrado», con un divisor que se arrastra."""
import os
import subprocess
import sys

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QVBoxLayout, QWidget

from utils import alongside
from ui.combo import SafeComboBox as QComboBox  # popup dentro de la ventana (ver ui/combo.py)

_APPLY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "install", "apply_layout.py")


def _gb(mib):
    return f"{mib / 1024:.1f} GiB"


class Divider(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(150)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.SplitHCursor)
        self.total = self.keep = self.low = self.high = 1
        self.other = ""

    def configure(self, other, total, low, high):
        self.other, self.total, self.low, self.high = other, total, low, high
        self.set_keep((low + high) // 2)

    def set_keep(self, mib):
        self.keep = max(self.low, min(self.high, int(mib)))
        self.update()
        self.changed.emit()

    def mousePressEvent(self, e):
        if self.isEnabled():
            self.set_keep(e.position().x() / max(self.width(), 1) * self.total)

    mouseMoveEvent = mousePressEvent

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: -1024, Qt.Key_Right: 1024}.get(e.key())
        if step:
            self.set_keep(self.keep + step)
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # Cada caja guarda un ancho mínimo para que su texto se lea
        x = max(130, min(self.width() - 130, self.width() * self.keep / self.total))
        for rect, color, name, size in (
                (QRectF(0, 0, x - 4, self.height()), "#323b36", self.other, self.keep),
                (QRectF(x + 4, 0, self.width() - x - 4, self.height()), "#2f5a41",
                 "CuerdOS", self.total - self.keep)):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(rect, 8, 8)
            p.setPen(QColor("#e6f1ea"))
            p.drawText(rect, Qt.AlignCenter, f"{name}\n{_gb(size)}")


class AlongsidePage(QWidget):
    def __init__(self, model, demo=False):
        super().__init__()
        self.model, self.demo = model, demo
        self.ready = False
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.combo = QComboBox()
        self.btn_probe = QPushButton()
        self.btn_probe.setObjectName("actionButton")
        self.divider = Divider()
        self.msg = QLabel()
        self.msg.setObjectName("warnLabel")
        self.msg.setWordWrap(True)
        for w in (self.combo, self.btn_probe, self.divider, self.msg):
            lay.addWidget(w)
        lay.addStretch()
        self.combo.currentIndexChanged.connect(self._reset)
        self.btn_probe.clicked.connect(self._probe)

    def reload(self):
        """Vuelve a listar candidatas. Devuelve True si hay alguna."""
        self.combo.blockSignals(True)
        self.combo.clear()
        for d, p in alongside.candidates(self.model):
            dev = self.model.dev(d, p)
            self.combo.addItem(f"{alongside.SYSTEMS[p.orig_fs]}  ({dev}, {p.orig_fs}, {_gb(p.size_mib)})", dev)
        self.combo.blockSignals(False)
        self._reset()
        return self.combo.count() > 0

    def retranslate(self):
        self.btn_probe.setText(self.tr("Analizar espacio disponible"))
        self._reset()

    def selection(self):
        return self.model.find(self.combo.currentData())

    def _reset(self, *_):
        self.ready = False
        self.divider.setEnabled(False)
        self.divider.hide()
        self.msg.setText(self.tr(
            "Haz una copia de seguridad antes de continuar. En Windows, desactiva el "
            "inicio rápido y BitLocker y apaga el equipo por completo."))

    def _probe(self):
        d, p = self.selection()
        if p is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if self.demo:
                used = p.size_mib // 3
            else:
                r = subprocess.run(
                    ["pkexec", sys.executable, _APPLY, "--probe", self.combo.currentData(), p.orig_fs],
                    capture_output=True, text=True, timeout=600)
                if r.returncode != 0:
                    raise RuntimeError(r.stderr.strip()[-400:])
                used = int(r.stdout.strip().splitlines()[-1])
        except (OSError, ValueError, IndexError, RuntimeError, subprocess.TimeoutExpired) as e:
            self.msg.setText(self.tr("No se pudo analizar la partición: {error}").format(error=e))
            return
        finally:
            QApplication.restoreOverrideCursor()
        low = alongside.minimum_with_margin(used)
        high = p.size_mib - alongside.ESP_MIB - alongside.ROOT_MIN_MIB - 2
        if low > high:
            self.msg.setText(self.tr("No queda espacio suficiente para instalar CuerdOS aquí."))
            return
        self.divider.configure(alongside.SYSTEMS[p.orig_fs], p.size_mib, low, high)
        self.divider.setEnabled(True)
        self.divider.show()
        self.ready = True
        self.msg.setText(self.tr("Arrastra el divisor para repartir el espacio."))
