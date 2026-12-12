import json
import os
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icons.json")
TITLE_COLOR = "#7bcf93"
FIELD_COLOR = "#ffffff"


@lru_cache(maxsize=1)
def _load():
    try:
        with open(_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"defaults": {}, "icons": {}}


def _svg(name, color):
    data = _load()
    body = data["icons"].get(name)
    if body is None:
        return None
    attrs = " ".join(f'{k}="{v}"' for k, v in data["defaults"].items())
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>{body}</svg>'
    return svg.replace("currentColor", color)


@lru_cache(maxsize=128)
def _pixmap(name, size, color, dpr):
    svg = _svg(name, color)
    if svg is None:
        return QPixmap()
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def pixmap(name, size, color=TITLE_COLOR, dpr=1.0):
    return _pixmap(name, size, color, dpr)


def icon(name, color=FIELD_COLOR, size=32):
    pm = _pixmap(name, size, color, 1.0)
    return QIcon(pm) if not pm.isNull() else QIcon()
