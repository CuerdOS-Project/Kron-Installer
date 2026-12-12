"""Tipografía de la aplicación: la del sistema; si falta, Fira Sans; y luego
cualquier otra disponible (fontconfig completa los glifos que falten)."""
from PySide6.QtGui import QFontDatabase, QFontInfo

FALLBACK_FAMILY = "Fira Sans"


def configure(app):
    base = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    installed = set(QFontDatabase.families())
    families = []
    for family in (base.family(), QFontInfo(base).family(), FALLBACK_FAMILY):
        if family in installed and family not in families:
            families.append(family)
    if families:
        base.setFamilies(families)
    app.setFont(base)
    return families
