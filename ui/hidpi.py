"""Soporte HiDPI.

Sin escalado automatico propio: por defecto el instalador NO fuerza ningun
factor y deja que Qt use el que le da el sistema (compositor Wayland,
Xft.dpi, QT_SCALE_FACTOR / QT_SCREEN_SCALE_FACTORS / QT_FONT_DPI del entorno).

Se mantiene la compatibilidad con pantallas de alta resolucion:
  * el escalado HiDPI de Qt queda activado;
  * las escalas fraccionarias (1.25, 1.5...) no se redondean;
  * se puede forzar un factor a mano con --scale N (p. ej. --scale 1.5).

Debe ejecutarse ANTES de crear QApplication.
"""
import os


def setup(requested="auto"):
    """Configura el entorno HiDPI antes de QApplication.

    Devuelve el factor forzado con --scale, o None si se deja a Qt/sistema.
    """
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    # Escalas fraccionarias (1.25, 1.5...) sin redondear
    os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")

    req = (requested or "auto").strip().lower()
    if req == "auto":
        return None  # sin escalado propio: manda Qt / el sistema

    try:
        factor = max(0.5, min(4.0, float(req)))
    except ValueError:
        return None
    os.environ["QT_SCALE_FACTOR"] = f"{factor:g}"
    return factor
