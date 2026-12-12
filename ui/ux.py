"""Parametros de UX de la intro y la bienvenida, en un solo lugar."""
from PySide6.QtGui import QColor

INTRO_SECONDS = 1.5
INTRO_LOGO_IN = 0.5
INTRO_END_FADE = 0.45
INTRO_TICK_MS = 4   # ~250 Hz máx.; el repintado real lo limita el vsync, sin tope de 30 fps
ENTRANCE_MS = int(INTRO_END_FADE * 1000)

LOGO_ASPECT = 372.51 / 118.16
LOGO_WIDTH_FRAC = 0.62
LOGO_HEIGHT_FRAC = 0.40
LOGO_MAX_WIDTH = 620

BG_START = QColor("#12201a")
BG_END = QColor("#1b2a22")
HALO_STOPS = ((0.0, 90), (0.55, 28), (1.0, 0))
HALO_RADIUS_FRAC = 0.55
HALO_DRIFT = (0.20, 0.18)
HALO_SPEED = 0.9
HALOS = (
    (QColor("#2f8f6a"), 0.28, 0.62, 0.0, 0.50, 0.42),
    (QColor("#d6e87a"), 0.74, 0.34, 2.1, 0.40, 0.55),
    (QColor("#6fa67a"), 0.52, 0.85, 4.2, 0.60, 0.35),
)



def logo_width(w, h):
    return min(w * LOGO_WIDTH_FRAC, h * LOGO_HEIGHT_FRAC * LOGO_ASPECT, LOGO_MAX_WIDTH)
