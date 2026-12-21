"""Tipografía de la aplicación: siempre Fira Sans (incluida en images/fonts/FiraSans,
licencia SIL OFL 1.1). La fuente del sistema solo se usa como respaldo para
los glifos que Fira Sans no cubre (CJK, árabe, etc.); fontconfig completa el resto."""
import glob
import os

from PySide6.QtGui import QFont, QFontDatabase, QFontInfo

FAMILY = "Fira Sans"
_FONTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "images", "fonts", "FiraSans",
)
MIN_POINT_SIZE = 10.0


def load_bundled():
    """Registra los TTF incluidos. Devuelve True si Fira Sans quedó disponible."""
    ok = False
    for path in sorted(glob.glob(os.path.join(_FONTS_DIR, "*.ttf"))):
        if QFontDatabase.addApplicationFont(path) >= 0:
            ok = True
    return ok and FAMILY in QFontDatabase.families()


def configure(app):
    bundled = load_bundled()
    system = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    installed = set(QFontDatabase.families())

    families = []
    for family in (FAMILY, system.family(), QFontInfo(system).family()):
        if family in installed and family not in families:
            families.append(family)

    font = QFont(system)
    if families:
        font.setFamilies(families)
    if font.pointSizeF() < MIN_POINT_SIZE:
        font.setPointSizeF(MIN_POINT_SIZE)
    # Sin hinting: el texto escala bien en pantallas HiDPI y con escala fraccionaria
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    return families if bundled else families
