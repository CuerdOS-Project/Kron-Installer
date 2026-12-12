"""Mapamundi clicable para elegir la zona horaria.

Dibuja los países desde ``ui/assets/worldmap.json.gz`` (Natural Earth 110m,
dominio público; coordenadas en décimas de grado, anillos delta-codificados)
y usa ``zone.tab`` de tzdata —ya presente en el sistema— para saber qué zonas
tiene cada país y dónde están.
"""
import gzip
import json
import os
import re
from datetime import datetime

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolButton, QWidget

_ZONEINFO = "/usr/share/zoneinfo"
_ASSET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "worldmap.json.gz")
_COORD = re.compile(r"([+-])(\d{2})(\d{2})(\d{2})?([+-])(\d{3})(\d{2})(\d{2})?$")

_LAND, _HOVER, _PICK = QColor("#7d9a88"), QColor("#a5d9b4"), QColor("#d4f7dc")
_EDGE, _DOT, _TEXT = QColor("#161c19"), QColor("#ffffff"), QColor("#d3e4da")
_POINT, _POINT_EDGE = QColor(22, 28, 25, 215), QColor(212, 247, 220, 190)
_POINT_R, _POINT_HIT = 2.4, 7.0


def _utc_label(key):
    """Desfase actual de una zona como 'UTC+1' o 'UTC+5:30'; '' si no se puede."""
    try:
        from zoneinfo import ZoneInfo
        off = datetime.now(ZoneInfo(key)).utcoffset()
    except Exception:
        return ""
    if off is None:
        return ""
    mins = int(off.total_seconds() // 60)
    sign, mins = ("-" if mins < 0 else "+"), abs(mins)
    h, m = divmod(mins, 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


def _tab_rows(name):
    try:
        with open(os.path.join(_ZONEINFO, name), encoding="utf-8") as f:
            return [l.rstrip("\n").split("\t") for l in f if l.strip() and l[0] != "#"]
    except OSError:
        return []


def _deg(sign, d, m, s):
    v = int(d) + int(m) / 60 + int(s or 0) / 3600
    return -v if sign == "-" else v


def load_zone_tab():
    """Devuelve ({zona: (ISO2, lon, lat)}, {ISO2: nombre del país})."""
    zones = {}
    for row in _tab_rows("zone.tab"):
        m = _COORD.match(row[1]) if len(row) > 2 else None
        if m:
            g = m.groups()
            zones[row[2]] = (row[0], _deg(g[4], *g[5:]), _deg(g[0], *g[1:4]))
    names = {r[0]: r[1] for r in _tab_rows("iso3166.tab") if len(r) > 1}
    return zones, names


def _load_shapes():
    try:
        with gzip.open(_ASSET, "rt") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return 3600, 1420, {}
    shapes = {}
    for iso, rings in data["c"].items():
        for d in rings:
            x, y, pts = d[0], d[1], [(d[0], d[1])]
            for i in range(2, len(d), 2):
                x, y = x + d[i], y + d[i + 1]
                pts.append((x, y))
            shapes.setdefault(iso, []).append(pts)
    return data["w"], data["h"], shapes


class WorldMap(QWidget):
    picked = Signal(str, float, float)      # ISO2, lon, lat del clic
    zone_picked = Signal(str)               # "Region/Ciudad" de un punto pulsado
    _MAX_ZOOM = 12.0

    def __init__(self, names=None, parent=None):
        super().__init__(parent)
        self._w, self._h, shapes = _load_shapes()
        self._names = names or {}
        # Países como trazados en unidades del mapa; se pintan con transformación
        # (zoom/desplazamiento sin reconstruirlos).
        self._paths = {}
        for iso, rings in shapes.items():
            path = QPainterPath()
            for pts in rings:
                path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
                path.closeSubpath()
            self._paths[iso] = path
        self._hover = ""
        self._points = []                   # (zona, x, y, texto) en unidades del mapa
        self._hover_pt = -1
        self._sel = ("", 0.0, 0.0, "")      # ISO2, lon, lat, texto
        self._zoom = 1.0
        self._c = QPointF(self._w / 2, self._h / 2)    # centro de la vista (unidades)
        self._drag = None                   # (pos pulsada, centro al pulsar, ¿arrastrando?)
        self.setMouseTracking(True)
        self.setMinimumHeight(140)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self._btns = []
        for text, tip, fn in (("+", "Zoom +", lambda: self._zoom_by(1.6)),
                              ("−", "Zoom −", lambda: self._zoom_by(1 / 1.6)),
                              ("⟲", "1:1", self.reset_view)):
            b = QToolButton(self)
            b.setText(text)
            b.setToolTip(tip)
            b.setFixedSize(26, 26)
            b.setAutoRaise(True)
            b.clicked.connect(fn)
            self._btns.append(b)

    def sizeHint(self):
        return QSize(640, 250)

    def set_points(self, zones):
        """Puntos de zona horaria: iterable de (zona, lon, lat, texto)."""
        self._points = [(z, (lon + 180) * 10, (84 - lat) * 10, text) for z, lon, lat, text in zones]
        self._hover_pt = -1
        self.update()

    def set_selection(self, iso="", lon=0.0, lat=0.0, label=""):
        self._sel = (iso, lon, lat, label)
        self.update()

    # ── vista (zoom / desplazamiento) ────────────────────────────────────────
    def _scale(self):
        return min(self.width() / self._w, self.height() / self._h) * self._zoom or 1.0

    def _clamp(self):
        s = self._scale()
        for axis, size, total in ((0, self.width(), self._w), (1, self.height(), self._h)):
            half = size / s / 2
            v = self._c.x() if axis == 0 else self._c.y()
            v = total / 2 if half * 2 >= total else min(max(v, half), total - half)
            self._c.setX(v) if axis == 0 else self._c.setY(v)

    def _to_px(self, x, y):
        s = self._scale()
        return QPointF(self.width() / 2 + (x - self._c.x()) * s,
                       self.height() / 2 + (y - self._c.y()) * s)

    def _to_units(self, pos):
        s = self._scale()
        return QPointF(self._c.x() + (pos.x() - self.width() / 2) / s,
                       self._c.y() + (pos.y() - self.height() / 2) / s)

    def _zoom_by(self, factor, anchor=None):
        """Zoom manteniendo fijo el punto `anchor` (px; por defecto el centro)."""
        anchor = anchor or QPointF(self.width() / 2, self.height() / 2)
        before = self._to_units(anchor)
        self._zoom = min(max(self._zoom * factor, 1.0), self._MAX_ZOOM)
        after = self._to_units(anchor)
        self._c += before - after
        self._clamp()
        self.update()

    def reset_view(self):
        self._zoom = 1.0
        self._c = QPointF(self._w / 2, self._h / 2)
        self.update()

    def resizeEvent(self, e):
        for i, b in enumerate(self._btns):
            b.move(self.width() - 30, 4 + i * 28)
        self._clamp()
        super().resizeEvent(e)

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy:
            self._zoom_by(1.25 ** (dy / 120), e.position())
        e.accept()

    # ── ratón ────────────────────────────────────────────────────────────────
    def _country_at(self, pos):
        pt = self._to_units(pos)
        return next((i for i, p in self._paths.items() if p.contains(pt)), "")

    def _point_at(self, pos):
        """Índice del punto de zona más cercano al cursor (dentro del radio), o -1."""
        best, best_d = -1, _POINT_HIT ** 2
        for i, (_z, x, y, _t) in enumerate(self._points):
            q = self._to_px(x, y)
            d = (q.x() - pos.x()) ** 2 + (q.y() - pos.y()) ** 2
            if d <= best_d:
                best, best_d = i, d
        return best

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = (e.position(), QPointF(self._c), False)

    def mouseMoveEvent(self, e):
        if self._drag and e.buttons() & Qt.LeftButton:
            start, c0, moving = self._drag
            d = e.position() - start
            if moving or abs(d.x()) + abs(d.y()) > 4:
                self._drag = (start, c0, True)
                self._c = c0 - d / self._scale()
                self._clamp()
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
            return
        pt = self._point_at(e.position())
        iso = "" if pt >= 0 else self._country_at(e.position())
        if iso != self._hover or pt != self._hover_pt:
            self._hover, self._hover_pt = iso, pt
            self.setCursor(Qt.PointingHandCursor if (iso or pt >= 0) else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, e):
        drag, self._drag = self._drag, None
        if e.button() != Qt.LeftButton or not drag:
            return
        if drag[2]:                          # fue un arrastre, no un clic
            self.setCursor(Qt.ArrowCursor)
            return
        pt = self._point_at(e.position())
        if pt >= 0:
            self.zone_picked.emit(self._points[pt][0])
            return
        iso = self._country_at(e.position())
        if iso:
            u = self._to_units(e.position())
            self.picked.emit(iso, u.x() / 10 - 180, 84 - u.y() / 10)

    def leaveEvent(self, _e):
        self._hover, self._hover_pt = "", -1
        self.update()

    # ── dibujo ───────────────────────────────────────────────────────────────
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.save()
        s, o = self._scale(), self._to_px(0, 0)
        p.translate(o)
        p.scale(s, s)
        edge = QPen(_EDGE, 0.8)
        edge.setCosmetic(True)               # grosor constante con cualquier zoom
        p.setPen(edge)
        for iso, path in self._paths.items():
            p.setBrush(_PICK if iso == self._sel[0] else _HOVER if iso == self._hover else _LAND)
            p.drawPath(path)
        p.restore()
        p.setPen(QPen(_POINT_EDGE, 1))
        p.setBrush(_POINT)
        w, h = self.width(), self.height()
        for i, (_z, x, y, _t) in enumerate(self._points):
            q = self._to_px(x, y)
            if -4 <= q.x() <= w + 4 and -4 <= q.y() <= h + 4 and i != self._hover_pt:
                p.drawEllipse(q, _POINT_R, _POINT_R)
        if self._hover_pt >= 0:
            p.setPen(QPen(_PICK, 1.5))
            p.setBrush(_HOVER)
            p.drawEllipse(self._to_px(*self._points[self._hover_pt][1:3]), 5, 5)
        iso, lon, lat, label = self._sel
        if iso:
            p.setBrush(_DOT)
            p.setPen(QPen(_PICK, 2))
            p.drawEllipse(self._to_px((lon + 180) * 10, (84 - lat) * 10), 4.5, 4.5)
        if self._hover_pt >= 0:
            zone, _x, _y, name = self._points[self._hover_pt]
            text = f"{name}  ·  {_utc_label(zone)}".rstrip(" ·")
        else:
            text = self._names.get(self._hover, "") or label
        if text:
            f = QFont(self.font())
            f.setPointSizeF(max(8.0, f.pointSizeF()))
            p.setFont(f)
            p.setPen(_TEXT)
            p.drawText(4, self.height() - 6, text)
        p.end()
