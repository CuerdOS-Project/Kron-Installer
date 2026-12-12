"""Intro de entrada del instalador.

El logo de CuerdOS aparece sobre halos de color de marca. Se disuelve para
revelar la bienvenida. Se puede saltar con clic, Esc, Enter o Espacio.

Todo se dibuja en paintEvent con un unico reloj, sin widgets hijos.

ResultOverlay reutiliza el mismo fondo para el final del proceso: el avion se
ilumina en verde y despega (exito) o se ilumina en rojo y ofrece el registro
(fallo).
"""
import math
import os

from PySide6.QtCore import (
    Qt, Signal, QTimer, QElapsedTimer, QEasingCurve, QPointF, QRectF,
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter, QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QWidget

from ui import ux

_OUT_CUBIC = QEasingCurve(QEasingCurve.Type.OutCubic)


def _smooth(x):
    return x * x * (3.0 - 2.0 * x)


def paint_background(p, rect, w, h, t):
    g = QLinearGradient(0, 0, w * 0.3, h)
    g.setColorAt(0.0, ux.BG_START)
    g.setColorAt(1.0, ux.BG_END)
    p.fillRect(rect, g)
    p.setPen(Qt.PenStyle.NoPen)
    r = max(w, h) * ux.HALO_RADIUS_FRAC
    dx, dy = ux.HALO_DRIFT
    for color, bx, by, ph, sx, sy in ux.HALOS:
        cx = w * bx + math.sin(t * sx * ux.HALO_SPEED + ph) * w * dx
        cy = h * by + math.cos(t * sy * ux.HALO_SPEED + ph) * h * dy
        rg = QRadialGradient(cx, cy, r)
        for pos, a in ux.HALO_STOPS:
            c = QColor(color)
            c.setAlpha(a)
            rg.setColorAt(pos, c)
        p.setBrush(rg)
        p.drawEllipse(QPointF(cx, cy), r, r)


class EntryIntro(QWidget):
    finished = Signal()
    revealing = Signal()    # empieza el desvanecido final: la pagina puede entrar

    _LOGO_IN = ux.INTRO_LOGO_IN
    _END_FADE = ux.INTRO_END_FADE

    def __init__(self, parent, logo_path=None, logo_rect_fn=None):
        super().__init__(parent)
        # Devuelve el QRectF (coords. de la ventana) donde quedara el logo
        # de la bienvenida, para que el relevo no 'salte'.
        self._logo_rect_fn = logo_rect_fn
        self._total = ux.INTRO_SECONDS
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(ux.INTRO_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._done = False
        self._end_t = None
        self._reveal_sent = False
        self._logo = self._svg(logo_path)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

    @staticmethod
    def _svg(path):
        if path and os.path.isfile(path):
            r = QSvgRenderer(path)
            if r.isValid():
                return r
        return None

    def start(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._clock.start()
        self._timer.start()

    def eventFilter(self, obj, ev):
        if obj is self.parentWidget() and ev.type() == ev.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(obj, ev)

    def _t(self):
        return self._clock.elapsed() / 1000.0 if self._clock.isValid() else 0.0

    def _tick(self):
        t = self._t()
        if self._end_t is None and t >= self._total:
            self._end_t = t
        if self._end_t is not None:
            if not self._reveal_sent:
                self._reveal_sent = True
                self.revealing.emit()
            if t - self._end_t >= self._END_FADE:
                self._finish()
                return
        self.update()

    def _finish(self):
        if self._done:
            return
        self._done = True
        self._timer.stop()
        self.hide()
        self.finished.emit()

    def mousePressEvent(self, _ev):
        self._skip()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return,
                        Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._skip()
        else:
            super().keyPressEvent(ev)

    def _skip(self):
        if self._end_t is None and self._clock.isValid():
            self._end_t = self._t()

    # ---- dibujo ----
    def paintEvent(self, _ev):
        t = self._t()
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        if self._end_t is not None:
            end = min(1.0, max(0.0, (t - self._end_t) / self._END_FADE))
            p.setOpacity(1.0 - _smooth(end))
        self._paint_background(p, w, h, t)
        if self._clock.isValid():
            self._paint_logo(p, w, h, min(t, self._total))
        p.end()

    def _paint_background(self, p, w, h, t):
        paint_background(p, self.rect(), w, h, t)

    def _paint_logo(self, p, w, h, lt):
        if self._logo is None:
            return
        k = _OUT_CUBIC.valueForProgress(min(1.0, lt / self._LOGO_IN))
        rect = self._logo_rect_fn() if self._logo_rect_fn else None
        if rect is None or rect.isEmpty():
            lw = ux.logo_width(w, h)
            lh = lw / ux.LOGO_ASPECT
            rect = QRectF((w - lw) / 2.0, (h - lh) / 2.0, lw, lh)
        lh = rect.height() * (0.94 + 0.06 * k)
        lw = rect.width() * (0.94 + 0.06 * k)
        rect = QRectF(rect.center().x() - lw / 2.0, rect.center().y() - lh / 2.0 + (1 - k) * h * 0.03, lw, lh)
        p.save()
        p.setOpacity(p.opacity() * k)
        self._logo.render(p, rect)
        p.restore()


class ResultOverlay(QWidget):
    """Cierre animado de la instalacion, con el mismo fondo que la intro.

    Exito: el avion se ilumina y despega. Fallo: el avion se ilumina en rojo,
    se avisa de que algo fallo y se ofrecen las opciones para ver el registro.
    """
    finished = Signal()
    revealing = Signal()          # empieza el desvanecido: la pagina final puede entrar
    view_log = Signal()           # fallo: el usuario quiere ver el registro
    open_log = Signal()
    export_log = Signal()

    _FADE_IN = 0.45
    _GLOW_AT, _GLOW_FULL = 0.35, 1.15     # el avion se ilumina
    _TAKEOFF_AT = 1.5                     # solo exito
    _TAKEOFF_LEN = 1.5
    _END_FADE = ux.INTRO_END_FADE
    _OK = QColor("#8fe3a8")
    _FAIL = QColor("#ff5a5a")

    def __init__(self, parent, ok, plane_path=None, message="", title="", subtitle=""):
        super().__init__(parent)
        self._ok = ok
        self._message = message
        self._title = title
        self._subtitle = subtitle
        self._plane = EntryIntro._svg(plane_path)
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(ux.INTRO_TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._end_t = None
        self._reveal_sent = False
        self._done = False
        self._tint = (None, None)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._buttons = []
        if not ok:
            for text, name, sig in (
                (self.tr("Ver registro"), "warnButton", self.view_log),
                (self.tr("Abrir log"), "actionButton", self.open_log),
                (self.tr("Exportar log"), "actionButton", self.export_log),
            ):
                b = QPushButton(text, self)
                b.setObjectName(name)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.hide()
                self._buttons.append(b)
                b.clicked.connect(self._begin_end if sig is self.view_log else sig.emit)
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())

    def start(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._clock.start()
        self._timer.start()
        self._layout_buttons()

    def eventFilter(self, obj, ev):
        if obj is self.parentWidget() and ev.type() == ev.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return super().eventFilter(obj, ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._layout_buttons()

    def _layout_buttons(self):
        if not self._buttons:
            return
        gap = 12
        sizes = [b.sizeHint() for b in self._buttons]
        total = sum(s.width() for s in sizes) + gap * (len(sizes) - 1)
        x = (self.width() - total) / 2
        y = self.height() * 0.5 + self._plane_h() / 2 + 120
        y = min(y, self.height() - sizes[0].height() - 24)
        for b, s in zip(self._buttons, sizes):
            b.setGeometry(int(x), int(y), s.width(), s.height())
            x += s.width() + gap

    def _t(self):
        return self._clock.elapsed() / 1000.0 if self._clock.isValid() else 0.0

    def _plane_w(self):
        return min(self.width() * 0.4, self.height() * 0.5 * 1.85, 420)

    def _plane_h(self):
        ar = self._plane.defaultSize() if self._plane else None
        ratio = ar.height() / ar.width() if ar and ar.width() else 0.54
        return self._plane_w() * ratio

    # ---- flujo ----
    def _begin_end(self):
        # fallo: 'Ver registro' (view_log) tambien desvanece el overlay
        if self._end_t is None and not self._ok:
            self.view_log.emit()
        if self._end_t is None and self._clock.isValid():
            self._end_t = self._t()
            for b in self._buttons:
                b.hide()

    def _tick(self):
        t = self._t()
        if self._ok and self._end_t is None and t >= self._TAKEOFF_AT + self._TAKEOFF_LEN:
            self._end_t = t
        if self._end_t is not None:
            if not self._reveal_sent:
                self._reveal_sent = True
                self.revealing.emit()
            if t - self._end_t >= self._END_FADE:
                self._done = True
                self._timer.stop()
                self.hide()
                self.finished.emit()
                return
        elif not self._ok and t > self._GLOW_FULL:
            for b in self._buttons:
                b.show()
        self.update()

    def mousePressEvent(self, _ev):
        if self._ok:
            self._begin_end()

    def keyPressEvent(self, ev):
        if self._ok and ev.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return,
                                     Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._begin_end()
        else:
            super().keyPressEvent(ev)

    # ---- dibujo ----
    def _tinted(self, w, h, color):
        key = (w, h, color.rgb())
        if self._tint[0] == key:
            return self._tint[1]
        dpr = self.devicePixelRatioF()
        img = QImage(int(w * dpr), int(h * dpr), QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.GlobalColor.transparent)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._plane.render(q, QRectF(0, 0, w, h))
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(QRectF(0, 0, w, h), color)
        q.end()
        self._tint = (key, img)
        return img

    def paintEvent(self, _ev):
        t = self._t()
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        fade_in = _smooth(min(1.0, t / self._FADE_IN))
        op = fade_in
        if self._end_t is not None:
            end = min(1.0, max(0.0, (t - self._end_t) / self._END_FADE))
            op *= 1.0 - _smooth(end)
        p.setOpacity(op)
        paint_background(p, self.rect(), w, h, t)
        if self._plane is not None:
            self._paint_plane(p, w, h, t, op)
        self._paint_text(p, w, h, t, op)
        p.end()

    def _paint_plane(self, p, w, h, t, op):
        color = self._OK if self._ok else self._FAIL
        pw, ph = self._plane_w(), self._plane_h()
        cx, cy = w / 2.0, h * 0.5 - (0 if self._ok else h * 0.06)
        appear = _OUT_CUBIC.valueForProgress(min(1.0, t / 0.6))
        glow = _smooth(min(1.0, max(0.0, (t - self._GLOW_AT) / (self._GLOW_FULL - self._GLOW_AT))))
        pulse = 0.5 + 0.5 * math.sin(t * (3.2 if self._ok else 5.0))
        scale, alpha, rot = 0.92 + 0.08 * appear, 1.0, 0.0

        if self._ok and t > self._TAKEOFF_AT:
            s = (t - self._TAKEOFF_AT) / self._TAKEOFF_LEN
            e = s * s * (1.4 + 1.6 * s)           # acelera
            cx -= e * w * 0.55
            cy -= e * h * 0.42
            rot = math.radians(20 * min(1.0, s * 3))   # morro hacia arriba
            scale *= 1.0 + 0.35 * s
            alpha = 1.0 - _smooth(min(1.0, max(0.0, (s - 0.55) / 0.45)))
            # estela luminosa
            for i in range(1, 7):
                k = max(0.0, e - i * 0.035)
                tx, ty = w / 2.0 - k * w * 0.55, h * 0.5 - k * h * 0.42
                p.save()
                p.setOpacity(op * alpha * (0.16 - i * 0.02) * glow)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                r = ph * (0.22 - i * 0.02)
                p.drawEllipse(QPointF(tx + pw * 0.2, ty), max(r, 1), max(r, 1))
                p.restore()
        elif not self._ok and glow > 0.0:
            cx += math.sin(t * 38) * 2.2 * (1.0 - glow) * 4       # sacudida breve al fallar
        if alpha <= 0.0:
            return

        # halo
        gr = max(pw, ph) * (0.75 + 0.25 * pulse * glow)
        g = QRadialGradient(cx, cy, gr)
        c = QColor(color)
        c.setAlpha(int(150 * glow * (0.75 + 0.25 * pulse)))
        g.setColorAt(0.0, c)
        c2 = QColor(color)
        c2.setAlpha(0)
        g.setColorAt(1.0, c2)
        p.save()
        p.setOpacity(op * alpha)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), gr, gr)

        # avion: apagado -> iluminado
        p.translate(cx, cy)
        p.rotate(math.degrees(rot))
        p.scale(scale, scale)
        rect = QRectF(-pw / 2, -ph / 2, pw, ph)
        p.setOpacity(op * alpha * (0.45 + 0.55 * glow))
        self._plane.render(p, rect)
        if glow > 0.0:
            p.setOpacity(op * alpha * glow * (0.25 + 0.2 * pulse))
            p.drawImage(rect.topLeft(), self._tinted(int(pw), int(ph), color))
        p.restore()

    def _paint_text(self, p, w, h, t, op):
        if self._ok or not (self._title or self._subtitle):
            return
        k = _smooth(min(1.0, max(0.0, (t - self._GLOW_FULL + 0.3) / 0.5)))
        if k <= 0.0:
            return
        p.save()
        p.setOpacity(op * k)
        top = h * 0.44 + self._plane_h() / 2 + 20
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(max(16.0, f.pointSizeF() * 1.9))
        p.setFont(f)
        p.setPen(QColor("#ffb4b4"))
        p.drawText(QRectF(0, top, w, 40), Qt.AlignmentFlag.AlignCenter, self._title)
        f2 = QFont(self.font())
        f2.setPointSizeF(max(10.0, f2.pointSizeF() * 1.15))
        p.setFont(f2)
        p.setPen(QColor("#d3e4da"))
        fm = QFontMetrics(f2)
        msg = fm.elidedText(self._subtitle, Qt.TextElideMode.ElideRight, int(w * 0.8))
        p.drawText(QRectF(0, top + 42, w, 28), Qt.AlignmentFlag.AlignCenter, msg)
        p.restore()

