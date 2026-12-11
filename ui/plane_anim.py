import copy
import math
import xml.etree.ElementTree as ET

from PySide6.QtCore import Qt, QSize, QPointF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QImage, QPixmap, QBitmap, QRegion
from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtSvg import QSvgRenderer

_SVG_NS = "http://www.w3.org/2000/svg"
_DRAWABLE = {"path", "circle"}
ET.register_namespace("", _SVG_NS)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _split_svg(path):
    root = ET.parse(path).getroot()
    count = sum(1 for e in root.iter() if _local(e.tag) in _DRAWABLE)
    parts = []
    for i in range(count):
        clone = copy.deepcopy(root)
        parents = {c: p for p in clone.iter() for c in p}
        drawables = [e for e in clone.iter() if _local(e.tag) in _DRAWABLE]
        for j, el in enumerate(drawables):
            if j != i:
                parents[el].remove(el)
        parts.append(ET.tostring(clone))
    return root, parts


class PlaneAssembly(QWidget):
    DURATION = 2600
    FLIGHT = 0.42
    MAX_WIDTH = 480

    def __init__(self, svg_path, parent=None):
        super().__init__(parent)
        self._valid = False
        self._renderers = []
        self._cache = {}
        self._progress = 1.0
        self.setMinimumSize(1, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        try:
            root, parts = _split_svg(svg_path)
            self._renderers = [QSvgRenderer(data) for data in parts]
            vb = [float(v) for v in root.get("viewBox").split()]
            self._ratio = vb[2] / vb[3]
            self._valid = all(r.isValid() for r in self._renderers) and bool(parts)
        except Exception:
            self._valid = False

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(self.DURATION)
        self._anim.valueChanged.connect(self._on_progress)

        n = len(self._renderers)
        self._params = []
        for k in range(n):
            if k < 2:
                angle, dist, rot, delay = math.radians(200), 0.5, -22.0, 0.0
            else:
                step = 360.0 / max(n - 2, 1)
                angle = math.radians(-90 + (k - 2) * step)
                dist = 0.55
                rot = (-1) ** k * (70 + 22 * k)
                delay = 0.12 + 0.07 * (k - 2)
            self._params.append((angle, dist, rot, delay))

    def isValid(self):
        return self._valid

    def sizeHint(self):
        return QSize(self.MAX_WIDTH, int(self.MAX_WIDTH / self._ratio) if self._valid else 260)

    def start(self):
        self._anim.stop()
        self._progress = 0.0
        self._anim.start()

    def showEvent(self, event):
        super().showEvent(event)
        if self._valid:
            self.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._anim.stop()
        self._progress = 1.0

    def _on_progress(self, value):
        self._progress = float(value)
        self.update()

    def _plane_size(self):
        w = min(self.width() * 0.8, self.MAX_WIDTH)
        h = w / self._ratio
        limit = self.height() * 0.9
        if h > limit:
            h = limit
            w = h * self._ratio
        return max(int(w), 1), max(int(h), 1)

    def _parts_for(self, w, h, dpr):
        key = (w, h, dpr)
        if key in self._cache:
            return self._cache[key]
        pw, ph = int(w * dpr), int(h * dpr)
        built = []
        for renderer in self._renderers:
            img = QImage(pw, ph, QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            renderer.render(p)
            p.end()
            rect = QRegion(QBitmap.fromImage(img.createAlphaMask())).boundingRect()
            pix = QPixmap.fromImage(img)
            pix.setDevicePixelRatio(dpr)
            pivot = QPointF(rect.center().x() / dpr, rect.center().y() / dpr)
            built.append((pix, pivot))
        self._cache = {key: built}
        return built

    def paintEvent(self, event):
        if not self._valid:
            return
        w, h = self._plane_size()
        dpr = self.devicePixelRatioF()
        parts = self._parts_for(w, h, dpr)
        ox = (self.width() - w) / 2
        oy = (self.height() - h) / 2
        curve = QEasingCurve(QEasingCurve.OutCubic)

        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        for (pix, pivot), (angle, dist, rot, delay) in zip(parts, self._params):
            raw = (self._progress - delay) / self.FLIGHT
            t = min(max(raw, 0.0), 1.0)
            if t <= 0.0:
                continue
            e = curve.valueForProgress(t)
            remain = 1.0 - e
            dx = math.cos(angle) * dist * w * remain
            dy = math.sin(angle) * dist * w * remain
            painter.save()
            painter.setOpacity(min(1.0, t * 3.0))
            painter.translate(ox + pivot.x() + dx, oy + pivot.y() + dy)
            painter.rotate(rot * remain)
            scale = 0.6 + 0.4 * e
            painter.scale(scale, scale)
            painter.translate(-pivot.x(), -pivot.y())
            painter.drawPixmap(0, 0, pix)
            painter.restore()
        painter.end()
