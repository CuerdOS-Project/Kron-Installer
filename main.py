import sys
import os
import argparse

from ui import hidpi
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon

from ui.install_win import InstallWin
from ui import fonts, styles
from ui.styles import global_stylesheet

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_IMAGES_DIR = os.path.join(_BASE_DIR, "images")
_ASSETS_DIR = os.path.join(_BASE_DIR, "ui", "assets")

os.chdir(_BASE_DIR)


def parse_args():
    parser = argparse.ArgumentParser(description="Kron Installer")
    parser.add_argument(
        "--demo",
        dest="demo",
        action="store_true",
        help="ejecuta en modo demo: simula la instalación completa sin "
             "realizar ningún cambio real en el sistema",
    )
    parser.add_argument(
        "--no-intro",
        dest="intro",
        action="store_false",
        help="omite la animacion de entrada",
    )
    parser.add_argument(
        "--density",
        dest="density",
        default="auto",
        help="densidad de la interfaz: auto (segun la pantalla), normal, "
             "compact, o un numero entre 0.7 y 1.0",
    )
    parser.add_argument(
        "--scale",
        dest="scale",
        default="auto",
        help="factor de escala HiDPI. Por defecto (auto) no se fuerza ninguno y "
             "manda Qt/el sistema; con un numero (p. ej. 1.25, 1.5, 2) se fuerza. "
             "Tambien se respeta QT_SCALE_FACTOR",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # HiDPI: debe configurarse antes de crear QApplication
    hidpi.setup(args.scale)

    app = QApplication(sys.argv)

    app.setApplicationName("kron-installer")
    app.setDesktopFileName("kron-installer")

    icon_path = os.path.join(_IMAGES_DIR, "kron.svg")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Fusion garantiza que QComboBox y otros selectores respeten el QSS
    app.setStyle("Fusion")
    fonts.configure(app)

    # Densidad: en pantallas pequenas se reducen tipografias y espacios
    density = (args.density or "auto").lower()
    if density == "normal":
        factor = 1.0
    elif density == "compact":
        factor = 0.85
    else:
        try:
            factor = float(density)
        except ValueError:
            screen = app.primaryScreen()
            factor = styles.auto_density(screen.availableGeometry().height()) if screen else 1.0
    styles.set_density(factor)
    app.setStyleSheet(global_stylesheet(assets_dir=_ASSETS_DIR))

    win = InstallWin(images_dir=_IMAGES_DIR, demo=args.demo, intro=args.intro)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
