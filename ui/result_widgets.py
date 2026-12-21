import math

from PySide6.QtCore import (
    QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt,
    QSequentialAnimationGroup, QVariantAnimation,
)
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QLabel, QVBoxLayout, QWidget

from ui import icons

OK_COLOR = QColor("#8fe3a8")
FAIL_COLOR = QColor("#ff6b6b")

_CHECK = ((-0.46, 0.02), (-0.12, 0.36), (0.50, -0.30))
_CROSS = (((-0.34, -0.34), (0.34, 0.34)), ((0.34, -0.34), (-0.34, 0.34)))


def _seg(p, a, b):
    return min(1.0, max(0.0, (p - a) / (b - a)))


def _ease(x):
    return x * x * (3.0 - 2.0 * x)


def _draw_partial(p, pts, t):
    pairs = list(zip(pts, pts[1:]))
    remaining = t * sum(math.dist(a, b) for a, b in pairs)
    for a, b in pairs:
        if remaining <= 0.0:
            break
        n = math.dist(a, b)
        f = min(1.0, remaining / n)
        p.drawLine(QPointF(*a), QPointF(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        remaining -= n


def reveal(widgets, delay=120, step=90, duration=420):
    for i, w in enumerate(widgets):
        fx = QGraphicsOpacityEffect(w)
        fx.setOpacity(0.0)
        w.setGraphicsEffect(fx)
        fade = QPropertyAnimation(fx, b"opacity", w)
        fade.setDuration(duration)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        group = QSequentialAnimationGroup(w)
        group.addPause(delay + i * step)
        group.addAnimation(fade)
        group.finished.connect(lambda w=w: w.setGraphicsEffect(None))
        group.start()


class StatusBadge(QWidget):
    def __init__(self, ok, size=120, parent=None):
        super().__init__(parent)
        self._ok = ok
        self._color = OK_COLOR if ok else FAIL_COLOR
        self._progress = 0.0
        self._idle = 0.0
        self.setFixedSize(size, size)

        self._intro = QVariantAnimation(self)
        self._intro.setDuration(1300)
        self._intro.setStartValue(0.0)
        self._intro.setEndValue(1.0)
        self._intro.valueChanged.connect(self._on_progress)

        self._pulse = QVariantAnimation(self)
        self._pulse.setDuration(2800)
        self._pulse.setStartValue(0.0)
        self._pulse.setEndValue(1.0)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._on_idle)
        self._intro.finished.connect(self._pulse.start)

    def play(self):
        # Sin animacion: se muestra el icono de resultado ya completo.
        self._pulse.stop()
        self._intro.stop()
        self._progress = 1.0
        self._static = True
        self.update()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.play()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._intro.stop()
        self._pulse.stop()

    def _on_progress(self, v):
        self._progress = v
        self.update()

    def _on_idle(self, v):
        self._idle = v
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = min(self.width(), self.height()) * 0.30
        ring = _ease(_seg(self._progress, 0.0, 0.55))
        disc = _ease(_seg(self._progress, 0.25, 0.65))
        glyph = _ease(_seg(self._progress, 0.55, 0.95))
        p.translate(self.width() / 2.0, self.height() / 2.0)

        if self._progress >= 1.0 and not getattr(self, "_static", False):
            p.setBrush(Qt.BrushStyle.NoBrush)
            for k in (0.0, 0.5):
                f = (self._idle + k) % 1.0
                c = QColor(self._color)
                c.setAlpha(int(110 * (1.0 - f) ** 2))
                p.setPen(QPen(c, 1.6))
                p.drawEllipse(QPointF(0, 0), r * (1.0 + 0.75 * f), r * (1.0 + 0.75 * f))

        halo_r = min(r * 2.0, self.width() / 2.0)
        halo = QRadialGradient(QPointF(0, 0), halo_r)
        c = QColor(self._color)
        c.setAlpha(int(85 * disc))
        halo.setColorAt(0.0, c)
        c = QColor(self._color)
        c.setAlpha(0)
        halo.setColorAt(1.0, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(0, 0), halo_r, halo_r)

        c = QColor(self._color)
        c.setAlpha(int(40 * disc))
        p.setBrush(c)
        p.drawEllipse(QPointF(0, 0), r, r)

        p.setBrush(Qt.BrushStyle.NoBrush)
        track = QColor(self._color)
        track.setAlpha(45)
        p.setPen(QPen(track, r * 0.09))
        p.drawEllipse(QPointF(0, 0), r, r)
        p.setPen(QPen(self._color, r * 0.09, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 90 * 16, -int(360 * 16 * ring))

        if glyph > 0.0:
            if not self._ok:
                p.translate(math.sin(glyph * 38.0) * (1.0 - glyph) * r * 0.10, 0)
            p.setPen(QPen(self._color, r * 0.13, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if self._ok:
                _draw_partial(p, [(x * r, y * r) for x, y in _CHECK], glyph)
            else:
                half = _seg(glyph, 0.0, 0.5), _seg(glyph, 0.5, 1.0)
                for (a, b), t in zip(_CROSS, half):
                    if t > 0.0:
                        _draw_partial(p, [(a[0] * r, a[1] * r), (b[0] * r, b[1] * r)], t)
        p.end()


class InfoTile(QFrame):
    def __init__(self, icon_name, parent=None):
        super().__init__(parent)
        self.setObjectName("infoTile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        badge = QLabel()
        badge.setObjectName("tileIcon")
        badge.setFixedSize(40, 40)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setPixmap(icons.pixmap(icon_name, 22, OK_COLOR.name(), self.devicePixelRatioF()))
        layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft)

        self._title = QLabel()
        self._title.setObjectName("tileTitle")
        self._title.setWordWrap(True)
        layout.addWidget(self._title)

        self._text = QLabel()
        self._text.setObjectName("tileText")
        self._text.setWordWrap(True)
        self._text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self._text, 1)

    def set_texts(self, title, text):
        self._title.setText(title)
        self._text.setText(text)
